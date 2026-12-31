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

- `upgrade` fails: no Blood release is published, and the Go release assets are Go binaries.
- Integers above 2^53 in `related --json` and in unmodeled response maps keep their digits. The Go binary rounds them.
- A failed connection is described by curl instead of Go's network library.
- A response larger than 16 MiB is refused.
- Shell completion ignores `BASH_COMP_DEBUG_FILE`.

## Tests

`just blood check` runs the unit tests and then compares both compiled binaries: `tests/argv.py` over argument vectors, and `tests/parity.py` over generated audio and loopback responses. The original is built with a test transport through `go build -overlay` and the port gets a curl wrapper, so neither reaches a hosted service.
