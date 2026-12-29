# goshazam in Blood

Recognize audio from a local file, generate a Shazam signature offline, or find related tracks by ID. This port uses the standalone Blood Shazam client and shared CLI libraries pinned in its dependency lock.

Build with Blood 0.0.25 and just. Recognition and signatures require FFmpeg on PATH or in the goshazam managed bin directory. Recognition and related tracks use curl. The parity tests also need Go and Python 3.

```sh
just blood setup
just blood check
just blood build
bin/goshazam-blood recognize ./example.wav
bin/goshazam-blood signature ./example.wav --json
bin/goshazam-blood related 42 --country GB
```

`--json` keeps the Shazam response fields and numeric spellings. The default country and language are GB and en-US. Use `--proxy` for a curl-supported proxy and `AGENT=1` for machine-readable help and diagnostic prefixes.

The branch build reports that self-update requires a published Blood build. Existing Go release assets target the Go binary.
