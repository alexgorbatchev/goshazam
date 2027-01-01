# goshazam

A command-line tool for the reverse-engineered [Shazam](https://www.shazam.com) API and audio fingerprinting algorithm, written in [Blood](https://github.com/anomalyco/blood). It ports the original Go implementation, which followed the Python [ShazamIO](https://github.com/dotX12/ShazamIO) framework.

- **Recognize songs** from audio files (`.mp3`, `.ogg`, `.wav`, `.flac`, `.m4a`, and more), or as JSON.
- **Generate Shazam signatures** offline — windowing, FFT, peak spreading, interpolation, and URI serialization with CRC-32.
- **Look up related tracks** by Shazam track ID.
- **Self-update** in place from GitHub releases.

Audio decoding uses FFmpeg; the fingerprint and API clients run entirely in Blood.

## Installation

### Pre-built binaries

Download release archives for macOS (arm64) and Linux (x86_64) from the [releases page](https://github.com/alexgorbatchev/goshazam/releases):

```bash
gh release download -R alexgorbatchev/goshazam --pattern "*darwin_arm64.tar.gz"
```

Once installed, `goshazam` can update itself in place:

```bash
goshazam upgrade
```

### Build from source

Requires Blood 0.0.28 (see [anomalyco/blood](https://github.com/anomalyco/blood) for the installer) and [just](https://github.com/casey/just):

```bash
just setup   # fetch pinned dependencies
just build   # write bin/goshazam
```

## Usage

```bash
# Recognize music from a file
goshazam recognize song.mp3

# Output structured JSON
goshazam recognize --json song.ogg

# Generate a signature data URI
goshazam signature song.mp3

# Find related tracks by Shazam track ID
goshazam related 53982678

# Self-upgrade to the latest GitHub release
goshazam upgrade

# Check version
goshazam --version
```

Global flags are `--country`, `--language`, `--proxy`, `--no-descriptions`, `--help` and `--version`. Run `goshazam help` for the full command list and `goshazam completion <bash|zsh|fish|powershell>` for shell completion.

## Development

Use `just`:

```bash
just setup   # fetch pinned dependencies
just build   # build bin/goshazam
just test    # run unit and behavioral tests
just check   # check, lint, and all tests
just clean   # remove build output
```

## License

MIT License (compatible with ShazamIO).
