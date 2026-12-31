"""Run both binaries over every argument vector and compare status, stdout and stderr.

Commands that would recognize, decode, fetch or upgrade get no PATH, no network and an
empty working directory, so only parsing and early failures are compared.
"""

import os
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
sys.dont_write_bytecode = True
from argv_spec import vectors

SANDBOX = ["/usr/bin/sandbox-exec", "-p", "(version 1)(allow default)(deny network*)"] if sys.platform == "darwin" else []

# macOS sandbox-exec denies the network; Linux has no equivalent, so route traffic
# to an unreachable proxy. Without it, `upgrade` and `self-update` would download and
# replace the test binaries in place (racing the pool's concurrent execs with ETXTBSY).
NO_NETWORK = {
    "HTTP_PROXY": "http://127.0.0.1:9",
    "HTTPS_PROXY": "http://127.0.0.1:9",
    "http_proxy": "http://127.0.0.1:9",
    "https_proxy": "http://127.0.0.1:9",
    "ALL_PROXY": "http://127.0.0.1:9",
    "all_proxy": "http://127.0.0.1:9",
    "NO_PROXY": "",
    "no_proxy": "",
}


def run(binary, args, cwd, agent):
    env = {"HOME": cwd, **({"AGENT": "1"} if agent else {})}
    if not SANDBOX:
        env.update(NO_NETWORK)
    reply = subprocess.run([*SANDBOX, binary, *args], cwd=cwd, env=env, capture_output=True, timeout=30)
    errors = reply.stderr.decode(errors="replace")
    # The reason a connection failed is worded by each HTTP library.
    errors = re.sub(r'(request failed: (?:Get|Post) "[^"]*": )[^\n]*', r"\1<reason>", errors)
    return reply.returncode, reply.stdout.decode(errors="replace"), errors


def deliberate(go, port):
    # There is no published Blood release to upgrade to, and the original would contact one.
    return go[1].startswith("Checking for newer goshazam release") and port[1] == go[1]


def main():
    go, port = [str(Path(item).resolve()) for item in sys.argv[1:3]]
    with tempfile.TemporaryDirectory(prefix="goshazam-argv-") as cwd:
        def compare(item):
            args, agent = item
            return args, run(go, args, cwd, agent), run(port, args, cwd, agent)

        # Neither binary changes its output for AGENT=1; help is compared both ways.
        items = [(args, False) for args in vectors()]
        items += [(args, True) for args, _ in items if not args or "help" in args or "--help" in args]
        with ThreadPoolExecutor(6) as pool:
            results = list(pool.map(compare, items))
    different = [item for item in results if item[1] != item[2] and not deliberate(item[1], item[2])]
    if "show" in sys.argv[3:]:
        for args, left, right in different[:12]:
            print(f"--- {args}\n  go   {left!r:.600}\n  port {right!r:.600}")
    print(f"{len(items)} vectors, {len(different)} differences")
    sys.exit(1 if different else 0)


if __name__ == "__main__":
    main()
