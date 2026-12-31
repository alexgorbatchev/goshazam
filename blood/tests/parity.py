"""Run the original and the port over the same generated audio and loopback responses.

The original is built with a test transport and the port gets a curl wrapper, so neither
can reach a hosted service. Status, stdout, stderr and the requests sent must match.
"""

import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def build_original(work):
    overlay = work / "overlay.json"
    added = ROOT / "cmd" / "goshazam" / "zz_stub_transport.go"
    overlay.write_text(json.dumps({"Replace": {str(added): str(Path(__file__).with_name("stub_transport.go.in"))}}))
    binary = work / "goshazam-stubbed"
    subprocess.run(["go", "build", f"-overlay={overlay}", "-o", str(binary), "./cmd/goshazam"], cwd=ROOT, check=True)
    return binary


class Stub(BaseHTTPRequestHandler):
    script = []
    seen = []

    def log_message(self, *_):
        pass

    def reply(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length).decode()
        headers = {name.lower(): value for name, value in self.headers.items()}
        Stub.seen.append((self.command, self.path, headers, body))
        status, data = Stub.script[min(len(Stub.seen), len(Stub.script)) - 1]
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data.encode())))
        self.end_headers()
        if status != 204:
            self.wfile.write(data.encode())

    do_GET = do_POST = reply


def shim(directory, address):
    real = shutil.which("curl")
    path = directory / "curl"
    path.write_text(
        f"#!{sys.executable}\n"
        "import os, sys\n"
        "from urllib.parse import urlsplit\n"
        "args = sys.argv[1:]\n"
        "i = args.index('--url') + 1\n"
        "url = urlsplit(args[i])\n"
        "assert url.scheme == 'https' and url.netloc in ('amp.shazam.com', 'cdn.shazam.com'), args[i]\n"
        f"args[i] = 'http://' + {address!r} + url.path + ('?' + url.query if url.query else '')\n"
        "args += ['--header', 'Host: ' + url.netloc, '--noproxy', '*']\n"
        f"os.execv({real!r}, [{real!r}, *args])\n"
    )
    path.chmod(0o700)


def chunk(name, data):
    return name + struct.pack("<I", len(data)) + data + (b"\0" if len(data) % 2 else b"")


def wave_file(rate, channels, bits, seconds, *, kind=1, extra=b"", cut=0, frames=None):
    count = int(rate * seconds) if frames is None else frames
    samples = bytearray()
    for index in range(count):
        for channel in range(channels):
            value = 0.4 * math.sin(2 * math.pi * (440 + 110 * channel) * index / rate)
            value += 0.3 * math.sin(2 * math.pi * 1900 * index / rate * (1 + index / max(count, 1)))
            if kind == 3:
                samples += struct.pack("<f", value * 2)
            elif bits == 8:
                samples += bytes([int(value * 127) + 128])
            else:
                samples += int(value * (2 ** (bits - 1) - 1)).to_bytes(bits // 8, "little", signed=True)
    width = channels * bits // 8
    fmt = struct.pack("<HHIIHH", kind, channels, rate, rate * width, width, bits)
    body = b"WAVE" + chunk(b"fmt ", fmt) + extra + chunk(b"data", bytes(samples))
    data = b"RIFF" + struct.pack("<I", len(body)) + body
    return data[: len(data) - cut]


def fixtures(work):
    files = {
        "plain": wave_file(16000, 1, 16, 2),
        "cd": wave_file(44100, 2, 16, 3),
        "dat": wave_file(48000, 2, 16, 2),
        "low": wave_file(8000, 1, 8, 2),
        "deep": wave_file(44100, 2, 24, 2),
        "wide": wave_file(22050, 1, 32, 2),
        "float": wave_file(32000, 2, 32, 2, kind=3),
        "six": wave_file(16000, 6, 16, 2),
        "listed": wave_file(16000, 1, 16, 2, extra=chunk(b"LIST", b"odd")),
        "long": wave_file(16000, 1, 16, 41),
        "short": wave_file(16000, 1, 16, 0, frames=64),
        "empty": wave_file(16000, 1, 16, 0),
        "truncated": wave_file(16000, 1, 16, 2, cut=1001),
        "alaw": wave_file(8000, 1, 8, 2, kind=6),
        "header": b"RIFF\0\0\0\0WAVE",
        "garbage": b"not audio at all",
    }
    for name, data in files.items():
        (work / f"{name}.wav").write_bytes(data)
    for name, codec in [("mp3", "libmp3lame"), ("flac", "flac"), ("m4a", "aac"), ("ogg", "libvorbis")]:
        made = subprocess.run(
            ["ffmpeg", "-v", "error", "-i", str(work / "cd.wav"), "-c:a", codec, str(work / f"tone.{name}")],
            capture_output=True,
        )
        if made.returncode:
            print(f"skipping {name}: {made.stderr.decode().strip()}")
    (work / "folder").mkdir()
    (work / "locked.wav").write_bytes(files["plain"])
    (work / "locked.wav").chmod(0)
    return sorted(item.name for item in work.iterdir())


RICH = {
    "matches": [{"id": "1", "offset": 12.5, "timeskew": -0.000001234, "frequencyskew": 0, "channel": None, "extra": 1},
                {"id": "", "offset": 1e22, "channel": ""}],
    "location": {"accuracy": 0.01},
    "timestamp": 1700000000000,
    "timezone": "Europe/Moscow",
    "tagid": "tag <&> \u2028",
    "retryms": 0,
    "unknown": {"dropped": True},
    "track": {
        "KEY": "42", "title": "Generated \"<Title>\" é", "subtitle": "Fixture & Co",
        "images": {"coverart": "https://example.invalid/c.jpg", "coverarthq": "https://example.invalid/hq.jpg", "background": ""},
        "share": {"subject": "s", "html": "<a>"},
        "hub": {
            "type": "APPLEMUSIC", "explicit": False, "image": "i",
            "actions": [{"name": "apple", "type": "applemusicplay", "id": "7"},
                        {"name": "apple", "type": "uri", "uri": "https://example.invalid/preview.m4a"}],
            "options": [{"caption": "OPEN", "beacondata": {"z": 1.50, "a": [None, True, 9007199254740992], "m": {}},
                         "actions": [{"uri": "https://music.apple.com/us/album/x/1?i=99&at=abc&uo=4#frag", "share": {}}]}],
            "providers": [{"type": "SPOTIFY", "caption": "Open", "images": {"b": "2", "a": "1"},
                           "actions": [{"uri": "spotify:search:Fixture%20Track"}, {"uri": "https://open.spotify.com/x"}]}],
        },
        "sections": [{"type": "SONG", "metapages": [{"image": "p", "caption": "c"}, None], "metadata": [{"title": "Album", "text": "A"}]},
                     {"type": "video", "youtubeurl": "https://example.invalid/yt"},
                     {"type": "LYRICS", "text": ["one", "", None], "beacondata": {"lyricsid": "l"}, "verified": True},
                     {"type": "RELATED", "toptracks": {}, "actions": []}],
        "artists": [{"id": "a1", "adamid": "2"}],
        "genres": {"primary": "Electronic"},
        "layout": "5", "type": "MUSIC", "url": "https://example.invalid/t", "isrc": "XX0000000000",
    },
}

RECOGNITIONS = [
    [(200, json.dumps(RICH))],
    [(200, json.dumps({"matches": [{"id": "1"}], "track": {"key": "1", "hub": {"actions": [{}, {"uri": "u"}]}}}))],
    [(200, json.dumps({"matches": [{}], "track": {}}))],
    [(200, json.dumps({"matches": [], "track": {"title": "x"}}))],
    [(200, json.dumps({"matches": [{}], "track": None, "retryms": 3000}))],
    *[[(200, '{"matches": [{}], "track": {"key": "1", "hub": {"options": [{}, {"beacondata": %s}]}}}' % data)]
      for data in ('{"n": 9007199254740993, "deep": [12345678901234567890]}', '{"n": 1e400}',
                   '{"x": {"y": [1e400]}}')],
    [(200, "{}")],
    [(200, "null")],
    [(201, "{\"tagid\": \"created\"}")],
    [(204, "")],
    [(200, "")],
    [(200, "<html>")],
    [(200, "[1]")],
    [(200, "{\"matches\": {}}")],
    [(200, "{\"retryms\": 1.5}")],
    [(200, "{\"track\": {\"title\": 5}}")],
    [(400, "bad request")],
    [(404, "{\"error\": 1}")],
    [(503, "busy"), (200, json.dumps(RICH))],
    [(429, "slow down")],
]

RELATED = [
    [(200, json.dumps({"tracks": [{"key": "1", "title": "T <1>", "subtitle": "S&S"}, None, {"key": 5}, {}],
                       "next": None, "big": 9007199254740992, "f": [1.0, 1e-7, 1e21, -0.5, 100000000000000000000.0]}))],
    [(200, json.dumps({"tracks": []}))],
    [(200, json.dumps({"Tracks": [{}]}))],
    [(200, "{}")],
    [(200, "null")],
    [(204, "")],
    [(200, "[1]")],
    [(200, "nope")],
    *[[(200, bad)] for bad in ["<html>", "{", "[1,", "{\"a\" 1}", "{\"a\":1,}", "{,}", "[1 2]", "\"abc", "\"\\x\"",
                               "\"\\u12g4\"", "01", "1.", "1e", "-", "tru", "{} x", "'", "é", "{\"a\":1 \"b\":2}", "  "]],
    [(500, "boom"), (502, "boom"), (504, "boom"), (200, "{\"tracks\": [{}]}")],
    [(403, "no")],
    # Go reads a response of any size.
    [(200, '{"tracks": [], "pad": "' + "x" * 17_000_000 + '"}')],
    # Go decodes every number in an untyped document as a float64.
    [(200, '{"tracks": [], "ids": [9007199254740993, -9007199254740995, 12345678901234567890,'
           ' 123456789012345678901234567890, 18446744073709551615, -0, 0, 5.0, 2E3]}')],
    *[[(200, body)] for body in ('{"tracks": [], "huge": 1e400}', '{"a": {"b": [1, -1e400]}}',
                                 '{"a": [{"b": 1e400}], "c": 1e500}', '{"a": [[1e400]]}')],
]


def normalize_request(request):
    method, path, headers, body = request
    path = re.sub(r"[0-9A-F]{8}-[0-9A-F]{4}-4[0-9A-F]{3}-[0-9A-F]{4}-[0-9A-F]{12}", "<uuid>", path)
    agent = headers.pop("user-agent", "")
    assert agent.startswith(("Dalvik/", "Mozilla/5.0")), agent
    headers.pop("content-length", None)
    headers.pop("connection", None)
    if body:
        body = re.sub(r'"timestamp":\d{13}', '"timestamp":<now>', body)
    return method, path, headers, body


def main():
    port = str(Path(sys.argv[1]).resolve())
    failures = []
    count = 0
    with tempfile.TemporaryDirectory(prefix="goshazam-parity-") as temp:
        work = Path(temp)
        original = str(build_original(work))
        audio = work / "audio"
        audio.mkdir()
        names = fixtures(audio)
        tools = work / "tools"
        tools.mkdir()
        server = ThreadingHTTPServer(("127.0.0.1", 0), Stub)
        address = f"127.0.0.1:{server.server_address[1]}"
        shim(tools, address)
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        state = work / "state"
        state.mkdir()

        def run(binary, args, path):
            Stub.seen = []
            env = {"PATH": path, "HOME": temp, "GOSHAZAM_STUB": address, "TMPDIR": str(state)}
            reply = subprocess.run([binary, *args], cwd=audio, env=env, capture_output=True, timeout=120)
            errors = reply.stderr.decode(errors="replace")
            # FFmpeg prefixes its messages with the address of a heap object.
            errors = re.sub(r" @ 0x[0-9a-f]+\]", "]", errors)
            return (reply.returncode, reply.stdout.decode(errors="replace"), errors,
                    [normalize_request(item) for item in Stub.seen])

        def compare(args, *, path=None):
            nonlocal count
            count += 1
            path = path or f"{tools}{os.pathsep}{os.environ['PATH']}"
            left = run(original, args, path)
            right = run(port, args, path)
            if left != right:
                failures.append((args, left, right))

        try:
            Stub.script = [(200, "{}")]
            for name in [*names, "absent.wav"]:
                compare(["signature", name])
                compare(["signature", "--json", name])
            for name in ["plain.wav", "tone.mp3", "absent.wav"]:
                compare(["signature", name], path=str(tools))
            for name in ["short.wav", "empty.wav", "garbage.wav", "absent.wav"]:
                compare(["recognize", name])
                compare(["recognize", name, "--json"])
            for name in ["plain.wav", "cd.wav", "long.wav", "tone.mp3"]:
                compare(["recognize", name])
            for script in RECOGNITIONS:
                Stub.script = script
                compare(["recognize", "plain.wav"])
                compare(["recognize", "plain.wav", "--json"])
            for script in RELATED:
                Stub.script = script
                compare(["related", "42"])
                compare(["related", "42", "--json"])
            Stub.script = [(200, "{\"tracks\": []}")]
            for track in ["0", "-7", "+7", "007", "9223372036854775807", "-9223372036854775808",
                          "9223372036854775808", "1_0", "0x1", "", " 1", "abc", "é"]:
                compare(["related", "--", track])
            compare(["--country", "US", "--language", "en GB", "related", "1"])
            compare(["--country=", "--language=fr-FR", "related", "1"])
            compare(["--country", "a/b", "recognize", "plain.wav"])
        finally:
            server.shutdown()
            server.server_close()
            thread.join()
            (audio / "locked.wav").chmod(0o600)
    for args, left, right in failures[:8]:
        label = ("status", "stdout", "stderr", "requests")
        for name, first, second in zip(label, left, right):
            if first != second:
                first, second = str(first), str(second)
                at = next((i for i, (a, b) in enumerate(zip(first, second)) if a != b), min(len(first), len(second)))
                print(f"--- {args} {name} at {at}\n  go   {first[max(at - 150, 0):at + 200]!r}\n  port {second[max(at - 150, 0):at + 200]!r}")
    print(f"{count} runs, {len(failures)} differences")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
