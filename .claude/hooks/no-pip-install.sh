#!/bin/sh
# PreToolUse(Bash): block package installs however they are spelled
# (pip, pip3, pip3.12, .venv/bin/pip, python -m pip, uv pip, uv add, pipx),
# with options anywhere. The deny rules in settings.json only match one
# spelling each. Fails open when python3 is missing.
command -v python3 >/dev/null || exit 0
exec python3 -I -c '
import json, os, re, shlex, sys
cmd = json.load(sys.stdin).get("tool_input", {}).get("command", "")
def args_of(words):
    return [w for w in words if not w.startswith("-")]
def installs(words):
    prog = os.path.basename(words[0])
    rest = args_of(words[1:])
    if re.fullmatch(r"pip[\d.]*|pipx", prog):
        return rest[:1] == ["install"]
    if re.fullmatch(r"python[\d.]*", prog):
        return words[1:3] == ["-m", "pip"] and "install" in args_of(words[3:])[:1]
    if prog == "uv":
        return rest[:2] == ["pip", "install"] or rest[:1] == ["add"]
    return False
for part in re.split(r"&&|\|\||[;|\n]", cmd):
    try:
        words = shlex.split(part)
    except ValueError:
        words = part.split()
    while words and (words[0] in ("sudo", "env", "command", "exec") or re.fullmatch(r"\w+=.*", words[0])):
        words = words[1:]
    if words and installs(words):
        print("Package installs are blocked in this project. Edit pyproject.toml, then ask the user to run: ! make setup", file=sys.stderr)
        sys.exit(2)
'
