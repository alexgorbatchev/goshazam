"""Compare how both binaries word TLS and proxy failures.

    tls-parity.py <original-binary> <blood-binary>

A loopback proxy stands in for the service, so nothing leaves the machine.
"""

import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

# mode: what the proxy does once asked to open the tunnel.
MODES = ("untrusted", "handshake-alert", "closed", "proxy-forbidden", "proxy-closed")


def certificate(work):
    subprocess.run(
        ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2",
         "-keyout", str(work / "key"), "-out", str(work / "crt"), "-subj", "/CN=cdn.shazam.com",
         "-addext", "subjectAltName=DNS:cdn.shazam.com"],
        check=True, capture_output=True)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(work / "crt", work / "key")
    return context


def serve(connection, mode, context):
    try:
        request = b""
        while b"\r\n\r\n" not in request:
            chunk = connection.recv(4096)
            if not chunk:
                return
            request += chunk
        if mode == "proxy-forbidden":
            connection.sendall(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n")
        if mode in ("proxy-forbidden", "proxy-closed"):
            return
        connection.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
        if mode == "handshake-alert":
            connection.recv(4096)
            connection.sendall(bytes([21, 3, 3, 0, 2, 2, 40]))
        elif mode == "untrusted":
            context.wrap_socket(connection, server_side=True).recv(4096)
    except OSError:
        pass
    finally:
        connection.close()


def accept(listener, mode, context):
    while True:
        try:
            connection, _ = listener.accept()
        except OSError:
            return
        threading.Thread(target=serve, args=(connection, mode, context), daemon=True).start()


def main():
    binaries = [str(Path(path).resolve()) for path in sys.argv[1:3]]
    path = f"{Path(shutil.which('curl')).parent}:/usr/bin:/bin"
    failures = []
    with tempfile.TemporaryDirectory(prefix="goshazam-tls-") as temp:
        context = certificate(Path(temp))
        for mode in MODES:
            with socket.create_server(("127.0.0.1", 0)) as listener:
                threading.Thread(target=accept, args=(listener, mode, context), daemon=True).start()
                env = {"PATH": path, "HOME": temp, "HTTPS_PROXY": f"http://127.0.0.1:{listener.getsockname()[1]}"}
                seen = []
                for binary in binaries:
                    reply = subprocess.run([binary, "related", "42"], env=env, cwd=temp, capture_output=True,
                                           text=True, timeout=120)
                    seen.append((reply.returncode, reply.stdout, reply.stderr))
                if seen[0] != seen[1]:
                    failures.append((mode, seen[0][2].splitlines()[:1], seen[1][2].splitlines()[:1]))
    for mode, original, port in failures:
        print(f"{mode}:\n  original {original}\n  port     {port}")
    print(f"TLS and proxy failures: {len(MODES)} cases, {len(failures)} differences")
    sys.exit(bool(failures))


if __name__ == "__main__":
    main()
