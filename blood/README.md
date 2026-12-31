# goshazam in Blood

A port of the goshazam command line to Blood: recognize audio from a local file, generate a Shazam signature offline, or find related tracks by ID. Commands, flags, help, shell completion, output, diagnostics and exit codes follow the Go binary.

Build with Blood 0.0.26 and just. Audio other than PCM WAV needs FFmpeg on PATH. Recognition and related tracks use curl. The comparison tests also need Go, Python 3 and FFmpeg.

```sh
just blood setup
just blood check
just blood build
bin/goshazam-blood recognize ./example.wav
bin/goshazam-blood signature ./example.wav --json
bin/goshazam-blood related 42 --country GB
```

Interrupting a command stops its FFmpeg or curl process and exits 130 (SIGINT) or 143 (SIGTERM) without a message.

## Differences from the Go binary

- `upgrade` installs the latest release of `alexgorbatchev/goshazam`. No release pipeline publishes Blood builds, so from the default source it installs the Go program.
- A failed connection is worded as Go words lookup, refusal, timeout, proxy refusal, handshake alert, closed connection and untrusted certificate failures. An expired or wrongly named certificate from a trusted issuer, a reply that is not TLS, and other transport failures carry curl's description.

## Tests

`just blood check` runs the unit tests and then compares both compiled binaries: `tests/argv.py` over argument vectors, `tests/parity.py` over generated audio and loopback responses, and `tests/upgrade-parity.py` over self-update and connection failures. No test reaches a hosted service, and self-update only replaces a temporary copy.
