"""Interrupt the port while FFmpeg or curl is stalled; nothing may survive it.

The original leaves signal handling to the Go runtime and dies silently. The port matches
its silence, exits 128 plus the signal number, and also stops its child process.
"""

import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import suppress
from pathlib import Path


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def interrupt(binary, args, tools, state, marker, signum):
    marker.unlink(missing_ok=True)
    env = {"PATH": str(tools), "HOME": str(state), "TMPDIR": str(state)}
    with subprocess.Popen([binary, *args], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          start_new_session=True) as child:
        pid = 0
        try:
            deadline = time.monotonic() + 10
            while not (marker.exists() and marker.stat().st_size):
                assert child.poll() is None and time.monotonic() < deadline, (args, child.communicate())
                time.sleep(0.01)
            pid = int(marker.read_text())
            child.send_signal(signum)
            output, error = child.communicate(timeout=10)
            assert (child.returncode, output, error) == (128 + signum, b"", b""), (args, child.returncode, output, error)
            assert not alive(pid), f"child {pid} survived: {args}"
            assert not list(state.iterdir()), f"left files behind: {args}"
        finally:
            if child.poll() is None:
                child.kill()
            if pid:
                with suppress(ProcessLookupError):
                    os.kill(pid, signal.SIGKILL)


def stall(path, marker, command):
    path.write_text(f"#!{sys.executable} -B\nimport os, pathlib, signal, sys\n"
                    f"pathlib.Path({str(marker)!r}).write_text(str(os.getpid()))\n{command}\n")
    path.chmod(0o700)


def main():
    binary = str(Path(sys.argv[1]).resolve())
    with tempfile.TemporaryDirectory(prefix="goshazam-cancel-") as temp:
        root = Path(temp)
        tools, state, marker = root / "tools", root / "state", root / "pid"
        tools.mkdir()
        state.mkdir()
        audio = root / "tone.mp3"
        audio.write_bytes(b"not a wave file")
        stall(tools / "ffmpeg", marker, "signal.pause()")
        for signum in (signal.SIGINT, signal.SIGTERM):
            for command in ("signature", "recognize"):
                interrupt(binary, [command, str(audio)], tools, state, marker, signum)
        with socket.socket() as proxy:
            # A listener that never answers keeps the real curl waiting on loopback.
            proxy.bind(("127.0.0.1", 0))
            proxy.listen(8)
            address = f"http://127.0.0.1:{proxy.getsockname()[1]}"
            real = shutil.which("curl")
            stall(tools / "curl", marker,
                  f"os.execv({real!r}, [{real!r}, '--disable', '--noproxy', '', *sys.argv[1:]])")
            for signum in (signal.SIGINT, signal.SIGTERM):
                interrupt(binary, ["--proxy", address, "related", "42"], tools, state, marker, signum)
    print("cancellation: 6 interrupts passed")


if __name__ == "__main__":
    main()
