# goshazam

Blood CLI for Shazam audio fingerprinting and track recognition. Recognize a song from an audio file, generate a Shazam signature offline, fetch related tracks, and self-update. Command names, flags, help, shell completion, output and exit codes preserve the original Go CLI.

## Commands and checks

- Setup: `just setup`
- Build the CLI: `just build` (writes `bin/goshazam`); run from source: `just run -- <args>`
- Validate: `just check` (check, lint, unit and behavioral tests); unit tests only: `just test`
- Remove build output: `just clean`

Development requires the Blood version in `package.blood` (0.0.30), Clang 16 or newer (`$BLOOD_CC`), `just`, Python 3 and `curl`. Audio other than PCM WAV needs `ffmpeg` on `PATH` at run time.

## Layout

- The package lives at the repository root: `package.blood`, `package.lock` and the `*.blood` sources under the `goshazam_cli` namespace. `main.blood` holds `main` and the command entry; `http.blood` carries Shazam requests over `curl`; `typed.blood` and `cobra.blood` reproduce the Go command line, JSON decoding and output text.
- `tests/` holds standalone behavioral tests that exercise the built binary: `cancellation.py` (interrupts stop child processes, exit 128 + signal) and `upgrade.py` (self-update, connection failures, completion debug log).

## Contracts

- **Version**: `package.blood` `version`, the `VERSION` constant in `main.blood` and the `--version` text in `cobra.blood` carry the same version.
- **Self-update**: `upgrade` replaces only the running executable after staging; failures leave it untouched. Release assets are named `goshazam_{version}_{os}_{arch}.tar.gz` with one `goshazam` binary, matching `cli_deps.self_update`.
- **No network in tests**: tests reach only loopback servers, throwaway copies and stub `curl`/`ffmpeg` shims. Self-update tests replace only a temporary copy.
- **Public repository**: keep private host names, addresses and account details out of commits and tracked files. Keep ticket numbers and tracker identity out of commit messages and pull requests; use the bare ticket number in branch names.

## Owners' packages

Pin `cli-deps-blood` and `shazam-blood` to full commit SHAs in `package.blood`/`package.lock`. No owner package is installed from a registry.
