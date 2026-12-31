# argument vectors shared by the differential harness
COMMANDS = ["", "completion", "help", "recognize", "related", "signature", "upgrade", "self-update",
            "update-self", "completion bash", "completion zsh", "completion fish", "completion powershell",
            "recogniz", "Relate", "upg", "self-updat", "nope", "comp", "COMPLETION", "x"]
TOKENS = ["--help", "-h", "-v", "--version", "--json", "--json=true", "--json=false", "--json=x", "--help=false",
          "--version=false", "--version=true", "-h=x", "-v=true", "-hv", "-hx", "-x", "-", "--", "---x", "--=1", "-=1",
          "--country", "--country=US", "--language", "--proxy=", "--no-descriptions", "--no-descriptions=0",
          "--bogus", "--bogus=1", "extra", "", "a b", "bash", "related", "help", "1", "-5", 'q"u\'o`te', "tab\there", "é"]
WORDS = ["", "r", "re", "rec", "-", "--", "--c", "--j", "--json=", "--json=t", "--country", "--country=", "-h", "-v",
         "--help", "--n", "b", "z", "h", "x", "--bogus", "--no-descriptions"]

def vectors():
    seen = []
    def add(*args):
        seen.append(list(args))
    add()
    for command in COMMANDS:
        base = command.split()
        add(*base)
        for token in TOKENS:
            add(*base, token)
            add(token, *base)
        for first in ["--help", "--json", "--country", "-h", "--", "--bogus", "extra"]:
            for second in ["extra", "--help", "-x", "--country", "US"]:
                add(*base, first, second)
        add("help", *base)
        add("help", *base, "extra")
        add("help", "--json", *base)
        add("--country", "US", *base)
    for request in ["__complete", "__completeNoDesc"]:
        add(request)
        for command in ["", "completion", "completion bash", "help", "help completion", "recognize", "related",
                        "upgrade", "self-update", "nope", "recognize x", "help nope"]:
            for word in WORDS:
                add(request, *command.split(), word)
            for previous in ["--country", "--json", "--help", "-h", "--bogus", "-z", "--no-descriptions", "--", "--json=x",
                             "--country=US", "-v"]:
                for word in ["", "r", "-", "--"]:
                    add(request, *command.split(), previous, word)
        add("--json", request, "")
    unique = []
    for item in seen:
        if item not in unique:
            unique.append(item)
    return unique
