"""Compare self-update, connection failures and the completion debug log with the Go CLI.

    upgrade-parity.py <blood-binary>

Both programs only ever replace a throwaway copy of themselves. The original is built to read
releases from a loopback server; the port gets a curl wrapper that redirects github.com there.
Connection failures are produced with proxies that cannot be reached.
"""

import io
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import re

ROOT = Path(__file__).resolve().parents[2]
PREFIX = "/alexgorbatchev/goshazam/releases"
ARCH = {"arm64": "arm64", "aarch64": "arm64", "x86_64": "amd64"}[platform.machine()]
SUFFIX = f"_{sys.platform}_{ARCH}.tar.gz"
NEW = b"#!/bin/sh\necho replaced\n"


def archive(name, data=NEW):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as bundle:
        entry = tarfile.TarInfo(name)
        entry.size, entry.mode = len(data), 0o755
        bundle.addfile(entry, io.BytesIO(data))
    return out.getvalue()


class Releases(BaseHTTPRequestHandler):
    tag = "v9.0.0"
    latest = 302
    assets = {}

    def log_message(self, *_):
        pass

    def answer(self, body=True):
        if self.path == f"{PREFIX}/latest":
            self.send_response(Releases.latest)
            if Releases.latest == 302:
                self.send_header("Location", f"http://{self.headers['Host']}{PREFIX}/tag/{Releases.tag}")
            self.send_header("Content-Length", "0")
            return self.end_headers()
        data = Releases.assets.get(self.path.removeprefix(f"{PREFIX}/download/{Releases.tag}/"))
        self.send_response(200 if data is not None else 404)
        self.send_header("Content-Length", str(len(data or b"")))
        self.end_headers()
        if body and data:
            self.wfile.write(data)

    def do_GET(self):
        self.answer()

    def do_HEAD(self):
        self.answer(body=False)


def main():
    port = Path(sys.argv[1]).resolve()
    failures = []
    count = 0
    with tempfile.TemporaryDirectory(prefix="goshazam-upgrade-") as temp:
        work = Path(temp).resolve()
        server = ThreadingHTTPServer(("127.0.0.1", 0), Releases)
        base = f"http://127.0.0.1:{server.server_address[1]}"
        original = work / "original"
        subprocess.run(["go", "build", f"-ldflags=-X github.com/alexgorbatchev/godeps/v2.githubBaseURL={base}",
                        "-o", str(original), "./cmd/goshazam"], cwd=ROOT, check=True)
        tools = work / "tools"
        tools.mkdir()
        curl = shutil.which("curl")
        shim = tools / "curl"
        shim.write_text(
            f"#!{sys.executable}\n"
            "import os, sys\n"
            "args = sys.argv[1:]\n"
            "i = args.index('--url') + 1\n"
            "if args[i].startswith('https://github.com/'):\n"
            f"    args[i] = {base!r} + args[i][len('https://github.com'):]\n"
            "    for option in ('--proto', '--proto-redir'):\n"
            "        args[args.index(option) + 1] = '=http'\n"
            "    args += ['--noproxy', '*']\n"
            f"os.execv({curl!r}, [{curl!r}, *args])\n")
        shim.chmod(0o755)
        thread = threading.Thread(target=server.serve_forever)
        thread.start()

        def run(source, args, name="goshazam", locked=False, env=()):
            directory = work / "install"
            shutil.rmtree(directory, ignore_errors=True)
            directory.mkdir()
            program = directory / name
            shutil.copy2(source, program)
            before = program.read_bytes()
            if locked:
                directory.chmod(0o500)
            try:
                reply = subprocess.run(
                    [program, *args], capture_output=True, timeout=120, cwd=work,
                    env={"PATH": f"{tools}{os.pathsep}{os.environ['PATH']}", "HOME": temp, **dict(env)})
            finally:
                directory.chmod(0o700)
            left = sorted(item.name for item in directory.iterdir())
            state = "unchanged" if program.read_bytes() == before else program.read_bytes().decode()
            errors = reply.stderr.decode().replace(base, "https://github.com").replace(str(directory), "<dir>")
            errors = re.sub(r"[0-9A-F]{8}-[0-9A-F]{4}-4[0-9A-F]{3}-[0-9A-F]{4}-[0-9A-F]{12}", "<uuid>", errors)
            return reply.returncode, reply.stdout.decode(), errors, state, left

        def compare(label, args, check=None, **options):
            nonlocal count
            count += 1
            left, right = run(original, args, **options), run(port, args, **options)
            expected = check(left, right) if check else left == right
            if not expected:
                failures.append((label, left, right))

        def release(tag="v9.0.0", latest=302, assets=None):
            Releases.tag, Releases.latest = tag, latest
            version = tag.removeprefix("v")
            Releases.assets = {f"goshazam_{version}{SUFFIX}": archive("goshazam")} if assets is None else assets

        try:
            for alias in ["upgrade", "self-update", "update-self"]:
                release()
                compare(alias, [alias])
            for tag in ["v0.8.0", "v0.1.0", "0.8"]:
                release(tag=tag)
                compare(f"current {tag}", ["upgrade"])
            release(assets={f"gs_9.0.0{SUFFIX}": archive("gs")})
            compare("renamed program", ["upgrade"], name="gs")
            release(latest=200)
            compare("no release", ["upgrade"])
            release(latest=404)
            compare("no repository", ["upgrade"])
            release(assets={})
            compare("no asset", ["upgrade"])
            release(assets={f"goshazam_9.0.0{SUFFIX}": archive("other")})
            compare("no program in archive", ["upgrade"])
            release(assets={f"goshazam_9.0.0{SUFFIX}": b"not an archive"})
            compare("damaged archive", ["upgrade"])
            release()
            # The two name the file they could not create differently.
            compare("read-only directory", ["upgrade"], locked=True, check=lambda left, right:
                    left[:2] == right[:2] and left[3:] == right[3:] and "permission denied" in right[2])
            compare("help", ["upgrade", "--help"])

            for proxy in ["http://127.0.0.1:1", "http://nothing.invalid:8080", "socks5://127.0.0.1:1"]:
                compare(f"related via {proxy}", ["--proxy", proxy, "related", "42"])
            compare("environment proxy", ["related", "42"], env={"HTTPS_PROXY": "http://127.0.0.1:1"})

            for words in [["__complete", "related", "--nope", ""], ["__complete", "nothing", ""]]:
                log = work / "completion.log"
                written = []
                for source in (original, port):
                    log.unlink(missing_ok=True)
                    run(source, words, env={"BASH_COMP_DEBUG_FILE": str(log)})
                    written.append(log.read_text() if log.exists() else None)
                count += 1
                if written[0] != written[1]:
                    failures.append((f"debug log {words}", written[0], written[1]))
        finally:
            server.shutdown()
            server.server_close()
            thread.join()
    for label, left, right in failures:
        print(f"--- {label}\n  go   {left!r}\n  port {right!r}")
    print(f"{count} cases, {len(failures)} differences")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
