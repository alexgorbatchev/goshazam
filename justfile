# goshazam task automation

set dotenv-load := false

default:
    @just --list

# Download and verify pinned Blood dependencies
setup:
    blood pkg fetch

# Build bin/goshazam
build:
    mkdir -p bin
    blood --frozen build --release -o bin/goshazam

# Run from source
run *args:
    blood --frozen run -- {{ args }}

# Static analysis
lint:
    blood --frozen check
    blood --frozen lint

# Unit and behavioral tests
test: build
    blood --frozen test --engine native --guard
    python3 tests/cancellation.py bin/goshazam
    python3 tests/upgrade.py bin/goshazam

# Validate without modifying tracked files
check: lint test

# Remove ignored, reinstallable outputs and expired scratch files
clean:
    #!/bin/sh
    set -eu
    git config --no-includes --file .cleanup --list >/dev/null
    targets=$(git config --no-includes --file .cleanup --get-all clean.path) || test "$?" -eq 1
    printf '%s\n' "$targets" | while IFS= read -r target; do
        case "$target" in
            '') continue ;;
            /*|../*|*/../*|*/..|..|.|./*|*/./*) exit 1 ;;
            */) [ -d "$target" ] && [ ! -L "${target%/}" ] || continue ;;
            *) [ -f "$target" ] && [ ! -L "$target" ] || continue ;;
        esac
        git --literal-pathspecs clean -fdX -- "$target"
    done
    if [ -d .tmp ] && [ ! -L .tmp ] && git check-ignore -q -- .tmp/; then
        find .tmp -xdev -mindepth 1 -maxdepth 1 -type f -mtime +0 -ctime +0 \
            -exec git --literal-pathspecs clean -fX -- {} +
    fi
