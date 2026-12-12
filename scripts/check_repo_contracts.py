"""Check skill navigation, CLI examples, delivery layout and Remotion pins."""
import json
from pathlib import Path
import re
import shlex
import subprocess
import sys


LOOSE_OUTPUT = re.compile(r"(?<![\w/.-])outputs/([^/\s`'\"<>]+\.(?:mp4|mov|webm|wav|mp3|png|jpg|zip|skill))(?=$|[\s`'\"),;])", re.I)


def documented_commands(guide):
    """Extract literal public CLI invocations without executing their arguments."""
    for block in re.finditer(r"(?ms)^```(?:sh|bash|shell|zsh)\n(.*?)^```", guide.read_text()):
        for line in block[1].replace("\\\n", " ").splitlines():
            if not re.match(r"^\s*(?:\S*/)?python(?:3(?:\.\d+)?)?\s+", line):
                continue
            tokens = shlex.split(line, comments=True)
            if len(tokens) < 3 or not tokens[1].endswith("scripts/production.py"):
                continue
            verb = tokens[2]
            if not re.fullmatch(r"[a-z][a-z-]*", verb):
                continue
            args = tokens[3:]
            if verb == 'archive' and args:
                # Only pass a literal subcommand to --help, never a path or example value.
                if args[0].partition('=')[0] == '--root':
                    yield verb, {'--root'}
                    args = args[1 if '=' in args[0] else 2:]
                if args and re.fullmatch(r"[a-z][a-z-]*", args[0]):
                    verb += ' ' + args[0]
            flags = {t.partition("=")[0] for t in args if t.startswith("--")}
            yield verb, flags


def guide_issues(root):
    guides = [*root.glob("*.md"), *(root / "references").rglob("*.md"),
              *(root / "assets").glob("*/README.md")]
    options, failures, links = {}, {}, {}
    for guide in guides:
        targets = links[guide.resolve()] = set()
        for verb, flags in documented_commands(guide):
            if verb not in options:
                # Ask argparse for its public interface. Never run the example.
                result = subprocess.run([sys.executable, str(root / "scripts/production.py"), *verb.split(), "--help"],
                                        capture_output=True, text=True)
                options[verb] = set(re.findall(r"--[a-z][a-z0-9-]*", result.stdout))
                if result.returncode:
                    failures[verb] = (result.stderr.strip() or f'exit {result.returncode}').splitlines()[-1]
            if verb in failures:
                yield f"{guide}: production.py {verb} --help failed: {failures[verb]}"
            elif flags - options[verb]:
                yield f"{guide}: unsupported {verb} options {sorted(flags - options[verb])}"
        fence = None
        for number, line in enumerate(guide.read_text().splitlines(), 1):
            if line.lstrip().startswith("```"):
                fence = line.strip()[3:] if fence is None else None
                continue
            if fence in ("sh", "bash", "shell", "zsh") and LOOSE_OUTPUT.search(line):
                yield f"{guide}:{number}: example writes directly to outputs/"
            if fence is None:
                for link in re.findall(r"\]\(([^\s)]+)\)", line):
                    target = link.split("#", 1)[0]
                    if not target or ":" in target:
                        continue
                    path = guide.parent / target
                    if not path.exists():
                        yield f"{guide}:{number}: missing local link {target}"
                    elif path.suffix == ".md":
                        targets.add(path.resolve())

    # An installed skill has neither the repository README nor AGENTS.md as a route.
    entry = (root / 'SKILL.md').resolve()
    direct = links.get(entry, set())
    reached, pending = set(), [entry]
    while pending:
        guide = pending.pop()
        if guide not in reached:
            reached.add(guide)
            pending.extend(links.get(guide, ()))
    for guide in sorted((root / 'references').rglob('*.md')):
        path = guide.resolve()
        if guide.parent == root / 'references/routes' and path not in direct:
            yield f"{guide}: route must be linked directly from SKILL.md"
        elif path not in reached:
            yield f"{guide}: unreachable from SKILL.md"


def issues(root):
    yield from guide_issues(root)
    outputs = root / "outputs"
    if outputs.is_dir():
        for child in sorted(outputs.iterdir()):
            if not child.name.startswith(".") and not child.is_dir():
                yield f"{child}: put the deliverable in its project directory"
    for manifest in sorted((root / "assets").glob("*/package.json")):
        dependencies = json.loads(manifest.read_text()).get("dependencies", {})
        pins = {name: version for name, version in dependencies.items()
                if name == "remotion" or name.startswith("@remotion/")}
        if not pins:
            continue
        lock_file = manifest.with_name("package-lock.json")
        if not lock_file.is_file():
            yield f"{manifest}: missing package-lock.json"
            continue
        lock = json.loads(lock_file.read_text())["packages"]
        for name, pin in pins.items():
            declared = lock[""].get("dependencies", {}).get(name)
            resolved = lock.get("node_modules/" + name, {}).get("version")
            if not (pin == pins.get("remotion") == declared == resolved):
                yield f"{manifest}: {name} {pin}, lock declaration {declared}, resolved {resolved}"


if __name__ == "__main__":
    errors = list(issues(Path(__file__).resolve().parents[1]))
    for error in errors:
        print(error, file=sys.stderr)
    sys.exit(bool(errors))
