"""Exercise self-update, connection failures and the completion debug log of the Blood CLI.

    upgrade.py <blood-binary>

Releases come from a loopback server reached through a curl wrapper that redirects
github.com there, so nothing leaves the machine. The program only ever replaces a
throwaway copy of itself; connection failures use proxies that cannot be reached.
"""

import io
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PREFIX = "/alexgorbatchev/goshazam/releases"
ARCH = {"arm64": "arm64", "aarch64": "arm64", "x86_64": "amd64"}[platform.machine()]
SUFFIX = f"_{sys.platform}_{ARCH}.tar.gz"
NEW = b"#!/bin/sh\necho replaced\n"
CURRENT = "0.8.0"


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
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def run(args, name="goshazam", locked=False, env=()):
            directory = work / "install"
            shutil.rmtree(directory, ignore_errors=True)
            directory.mkdir()
            program = directory / name
            shutil.copy2(port, program)
            before = program.read_bytes()
            if locked:
                directory.chmod(0o500)
            try:
                reply = subprocess.run(
                    [program, *args], capture_output=True, timeout=180, cwd=work,
                    env={"PATH": f"{tools}{os.pathsep}{os.environ['PATH']}", "HOME": temp, **dict(env)})
            finally:
                directory.chmod(0o700)
            left = sorted(item.name for item in directory.iterdir())
            state = "unchanged" if program.read_bytes() == before else program.read_bytes().decode()
            errors = reply.stderr.decode().replace(base, "https://github.com").replace(str(directory), "<dir>")
            errors = re.sub(r"[0-9A-F]{8}-[0-9A-F]{4}-4[0-9A-F]{3}-[0-9A-F]{4}-[0-9A-F]{12}", "<uuid>", errors)
            return reply.returncode, reply.stdout.decode(), errors, state, left

        def expect(label, ok):
            nonlocal count
            count += 1
            if not ok:
                failures.append(label)

        def release(tag="v9.0.0", latest=302, assets=None):
            Releases.tag, Releases.latest = tag, latest
            version = tag.removeprefix("v")
            Releases.assets = {f"goshazam_{version}{SUFFIX}": archive("goshazam")} if assets is None else assets

        def check_upgrade(install=False, untouched=False, name="goshazam",
                          check=lambda rc, out, err, state, left: True, **run_options):
            rc, out, err, state, left = run(["upgrade"], name=name, **run_options)
            ok = out.startswith(f"Checking for newer goshazam release (current version: {CURRENT})...\n")
            if install:
                ok = ok and state == NEW.decode() and left == [name]
            if untouched:
                ok = ok and state == "unchanged" and left == [name]
            expect(f"upgrade {name}", ok and check(rc, out, err, state, left))

        release()
        check_upgrade(install=True, check=lambda rc, out, err, state, left:
                      rc == 0 and out.endswith("Successfully upgraded goshazam to version 9.0.0!\n"))
        release(tag=f"v{CURRENT}")
        check_upgrade(untouched=True, check=lambda rc, out, err, state, left:
                      rc == 0 and out.endswith(f"goshazam is already up to date (version {CURRENT}).\n"))
        release(assets={f"gs_9.0.0{SUFFIX}": archive("gs")})
        check_upgrade(install=True, name="gs", check=lambda rc, out, err, state, left:
                      rc == 0 and "Successfully upgraded goshazam to version 9.0.0!" in out)
        release(latest=200)
        check_upgrade(untouched=True, check=lambda rc, out, err, state, left:
                      rc == 1 and "(HTTP status 200)" in err)
        release(latest=404)
        check_upgrade(untouched=True, check=lambda rc, out, err, state, left:
                      rc == 1 and "(HTTP status 404)" in err)
        release(assets={})
        check_upgrade(untouched=True, check=lambda rc, out, err, state, left:
                      rc == 1 and "download failed with HTTP 404" in err)
        release(assets={f"goshazam_9.0.0{SUFFIX}": archive("other")})
        check_upgrade(untouched=True, check=lambda rc, out, err, state, left:
                      rc == 1 and 'binary "goshazam" not found in tar archive' in err)
        release(assets={f"goshazam_9.0.0{SUFFIX}": b"not an archive"})
        check_upgrade(untouched=True, check=lambda rc, out, err, state, left:
                      rc == 1 and "gzip: invalid header" in err)
        release()
        check_upgrade(untouched=True, locked=True, check=lambda rc, out, err, state, left:
                      rc == 1 and "permission denied" in err)

        rc, out, err, state, left = run(["upgrade", "--help"])
        expect("help", rc == 0 and out.startswith("Upgrade goshazam CLI binary") and state == "unchanged")

        for proxy, marker in [("http://127.0.0.1:1", "connect: connection refused"),
                              ("http://nothing.invalid:8080", "no such host"),
                              ("socks5://127.0.0.1:1", "connect: connection refused")]:
            rc, out, err, state, left = run(["--proxy", proxy, "related", "42"])
            expect(f"related via {proxy}", rc == 1 and "request failed" in err and marker in err and state == "unchanged")
        rc, out, err, state, left = run(["related", "42"], env={"HTTPS_PROXY": "http://127.0.0.1:1"})
        expect("environment proxy", rc == 1 and "request failed" in err and "connect: connection refused" in err)

        for words in [["__complete", "related", "--nope", ""], ["__complete", "nothing", ""]]:
            log = work / "completion.log"
            log.unlink(missing_ok=True)
            run(words, env={"BASH_COMP_DEBUG_FILE": str(log)})
            written = log.read_text() if log.exists() else None
            count += 1
            if written is None or not written.startswith("[Debug] [Error] "):
                failures.append(f"debug log {words}")

        server.shutdown()
        server.server_close()
    for label in failures:
        print(f"FAIL {label}")
    print(f"{count} cases, {len(failures)} failures")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
