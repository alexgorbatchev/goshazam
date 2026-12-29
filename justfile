# goshazam task automation

default: test

# Run tests
test:
    go test -v -race ./...

# Run tests with coverage
coverage:
    go test -v -race -coverprofile=coverage.txt -covermode=atomic ./...
    go tool cover -func=coverage.txt

# Run linter / static analysis
lint:
    go vet ./...

# Tidy dependencies
tidy:
    go mod tidy -diff

# Run the Blood port's recipes
blood *args:
    just --justfile blood/justfile {{ args }}

# Build CLI or library examples
build:
    mkdir -p bin
    go build -o bin/goshazam ./cmd/goshazam

# Download project dependencies for local development
setup:
    go mod download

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
