"""Exercise both installed CLI entrypoints using generated audio and loopback HTTP."""

from contextlib import suppress
from http.client import parse_headers
import json
import math
import os
from pathlib import Path
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import wave
from http.server import BaseHTTPRequestHandler
from socketserver import TCPServer
from urllib.parse import parse_qs, urlsplit


class Handler(BaseHTTPRequestHandler):
    requests = []

    def log_message(self, *_):
        pass

    def respond(self, body):
        data = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        Handler.requests.append((self.path, self.headers["Accept-Language"], payload))
        self.respond(
            {
                "matches": [{}],
                "track": {"key": "42", "title": "Generated", "subtitle": "Fixture"},
                "opaque": 9007199254740993,
            }
        )

    def do_GET(self):
        Handler.requests.append((self.path, self.headers["Accept-Language"], None))
        self.respond({"tracks": [{"key": "42", "title": "Generated", "subtitle": "Fixture"}]})


def fixture_wav(path, count):
    with wave.open(str(path), "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        samples = (int(8000 * math.sin(2 * math.pi * 440 * i / 16000)) for i in range(count))
        wav.writeframes(b"".join(struct.pack("<h", sample) for sample in samples))


def run(binary, *args, env):
    return subprocess.run([binary, *args], env=env, text=True, capture_output=True, timeout=20)


def ok(binary, *args, env):
    reply = run(binary, *args, env=env)
    assert reply.returncode == 0, reply.stderr
    assert not reply.stderr, reply.stderr
    return reply.stdout


def check_network(blood, audio, base, path, env):
    # Keep the executable's actual curl arguments, redirecting only the expected service
    # domains to the local fixture. The wrapper rejects every other origin.
    real_curl = shutil.which("curl")
    assert real_curl
    shim = path / "curl"
    shim.write_text(
        f"#!{sys.executable}\n"
        "import os, sys\n"
        "from urllib.parse import urlsplit\n"
        "args = sys.argv[1:]\n"
        "i = args.index('--url') + 1\n"
        "url = urlsplit(args[i])\n"
        "assert url.scheme == 'https' and url.netloc in ('amp.shazam.com', 'cdn.shazam.com')\n"
        f"args[i] = {base!r} + url.path + ('?' + url.query if url.query else '')\n"
        f"os.execv({real_curl!r}, [{real_curl!r}, '--disable', '--noproxy', '*', *args])\n"
    )
    shim.chmod(0o700)
    local = dict(env, PATH=f"{path}{os.pathsep}{env['PATH']}")
    recognition = json.loads(ok(blood, "--country", "US", "recognize", str(audio),
                                "--language", "en-GB", "--json", env=local))
    assert recognition["opaque"] == 9007199254740993
    assert recognition["track"]["title"] == "Generated"
    request_path, language, payload = Handler.requests[-1]
    assert urlsplit(request_path).path.startswith("/discovery/v5/en-GB/US/"), request_path
    assert language == "en-GB"
    assert payload["signature"]["samplems"] == 1000
    assert payload["signature"]["uri"].startswith("data:audio/vnd.shazam.sig;base64,")
    assert "Matches:     1" in ok(blood, "recognize", str(audio), env=local)
    assert "1. Generated - Fixture (Key: 42)" in ok(blood, "related", "42", env=local)
    related = json.loads(ok(blood, "related", "42", "--json", env=local))
    assert related["tracks"][0]["key"] == "42"
    related_url = urlsplit(Handler.requests[-1][0])
    assert related_url.path.endswith("/track-similarities-id-42"), related_url
    assert parse_qs(related_url.query, keep_blank_values=True) == {
        "startFrom": ["0"], "pageSize": ["10"], "connected": [""], "channel": [""],
    }


def process_exists(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def interrupt(blood, args, env, marker, listener=None, *, host=None,
              interrupt_signal=signal.SIGINT, staged_body=False):
    # Files let us observe the CLI's exit even if a leaked child still holds its
    # output descriptors open. The PID side channel also lets us clean up that leak.
    marker.unlink(missing_ok=True)
    with tempfile.TemporaryFile(mode="w+") as stdout, tempfile.TemporaryFile(mode="w+") as stderr:
        with subprocess.Popen([blood, *args, "--json"], env=env, stdout=stdout, stderr=stderr,
                              start_new_session=True) as child:
            conn = None
            try:
                if listener is not None:
                    conn, _ = listener.accept()
                    conn.settimeout(5)
                    with conn.makefile("rb") as requests:
                        assert requests.readline().startswith(f"CONNECT {host}:443 ".encode())
                        parse_headers(requests)
                    assert len(list(Path(env["TMPDIR"]).glob("shazam-request-*/body.json"))) == int(staged_body)
                deadline = time.monotonic() + 5
                while not marker.exists() or marker.stat().st_size == 0:
                    assert child.poll() is None and time.monotonic() < deadline, args
                    time.sleep(0.01)
                pid = int(marker.read_text())
                child.send_signal(interrupt_signal)
                status = child.wait(timeout=5)
                stdout.seek(0)
                stderr.seek(0)
                output, error = stdout.read(), stderr.read()
                assert (status, output, error) == (130, "", "ERR: cancelled\n"), (
                    args, status, output, error
                )
                assert not process_exists(pid), f"child {pid} survived cancellation: {args}"
                if conn is not None:
                    assert conn.recv(1) == b"", f"proxy connection still open: {args}"
                    assert not list(Path(env["TMPDIR"]).iterdir()), f"left staged files: {args}"
                    if not staged_body:
                        # Observe beyond the client's 500 ms first retry delay.
                        listener.settimeout(0.65)
                        try:
                            retry, _ = listener.accept()
                        except socket.timeout:
                            pass
                        else:
                            retry.close()
                            raise AssertionError(f"unexpected retry after cancellation: {args}")
                        finally:
                            listener.settimeout(5)
            finally:
                if conn is not None:
                    conn.close()
                if marker.exists() and marker.stat().st_size:
                    with suppress(ProcessLookupError):
                        os.kill(int(marker.read_text()), signal.SIGKILL)
                if child.poll() is None:
                    with suppress(ProcessLookupError):
                        os.killpg(child.pid, signal.SIGKILL)


def check_cancellation(blood, audio, path, env):
    tools = path / "cancel-tools"
    tools.mkdir()
    state = path / "cancel-temp"
    state.mkdir()
    marker = path / "cancel-pid"
    local = dict(env, PATH=f"{tools}{os.pathsep}{env['PATH']}", AGENT="1", TMPDIR=str(state))
    ffmpeg = tools / "ffmpeg"
    ffmpeg.write_text(
        f"#!{sys.executable}\n"
        "import os, pathlib, signal, sys\n"
        "if sys.argv[1:] == ['-version'] and os.environ['BLOCK_FFMPEG'] == 'decode':\n"
        "    print('ffmpeg version 9.1.0')\n"
        "else:\n"
        f"    pathlib.Path({str(marker)!r}).write_text(str(os.getpid()))\n"
        "    signal.pause()\n"
    )
    ffmpeg.chmod(0o700)
    for operation in ("probe", "decode"):
        interrupt(blood, ["signature", str(audio)], dict(local, BLOCK_FFMPEG=operation), marker)
    ffmpeg.unlink()

    real_curl = shutil.which("curl", path=env["PATH"])
    assert real_curl
    with socket.socket() as proxy:
        proxy.bind(("127.0.0.1", 0))
        proxy.listen(1)
        proxy.settimeout(5)
        address = f"http://127.0.0.1:{proxy.getsockname()[1]}"
        curl = tools / "curl"
        curl.write_text(
            f"#!{sys.executable}\n"
            "import os, pathlib, sys\n"
            "args = sys.argv[1:]\n"
            f"assert args[args.index('--proxy') + 1] == {address!r}\n"
            f"pathlib.Path({str(marker)!r}).write_text(str(os.getpid()))\n"
            f"os.execv({real_curl!r}, [{real_curl!r}, '--disable', '--noproxy', '', *args])\n"
        )
        curl.chmod(0o700)
        # Stall the HTTPS tunnel on loopback. Neither the proxy fixture nor the
        # wrapper will forward traffic to a hosted service.
        interrupt(blood, ["--proxy", address, "recognize", str(audio)], local, marker, proxy,
                  host="amp.shazam.com", staged_body=True)
        for signum in (signal.SIGINT, signal.SIGTERM):
            interrupt(blood, ["--proxy", address, "related", "42"], local, marker, proxy,
                      host="cdn.shazam.com", interrupt_signal=signum)


def main():
    go, blood = [str(Path(arg).resolve()) for arg in sys.argv[1:]]
    with tempfile.TemporaryDirectory(prefix="goshazam-cli-") as temp:
        env = {"PATH": os.environ["PATH"], "HOME": temp, "AGENT": "0"}
        path = Path(temp)
        audio = path / "generated tone.wav"
        fixture_wav(audio, 16000)
        go_signature = json.loads(ok(go, "signature", "--json", str(audio), env=env))
        blood_signature = json.loads(ok(blood, "signature", "--json", str(audio), env=env))
        assert go_signature == blood_signature
        assert ok(blood, "--json=false", "signature", str(audio), env=env).strip() == go_signature["uri"]
        assert ok(blood, "--version", env=env) == ok(go, "--version", env=env)
        assert ok(blood, "-v", env=env) == ok(go, "-v", env=env)
        assert "signature" in ok(blood, "completion", "bash", env=env)
        agent = dict(env, AGENT="1")
        assert "subcommands:" in ok(blood, "--help", env=agent)
        assert "Global Options:" in ok(blood, "help", "signature", env=env)
        refusal = run(blood, "related", "abc", env=env)
        assert refusal.returncode != 0 and "invalid track ID" in refusal.stderr
        absent = run(blood, "signature", str(path / "missing.wav"), env=env)
        assert absent.returncode != 0 and not absent.stdout and "missing.wav" in absent.stderr
        upgrade = run(blood, "self-update", env=env)
        assert upgrade.returncode != 0 and "requires a published Blood build" in upgrade.stderr
        # A sub-window input must exit before attempting an HTTP call.
        short = path / "short.wav"
        fixture_wav(short, 64)
        assert "No matches found." in ok(blood, "recognize", str(short), env=env)
        with TCPServer(("127.0.0.1", 0), Handler) as server:
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                check_network(blood, audio, f"http://127.0.0.1:{server.server_address[1]}", path, env)
            finally:
                server.shutdown()
                thread.join()
        check_cancellation(blood, audio, path, env)


if __name__ == "__main__":
    main()
