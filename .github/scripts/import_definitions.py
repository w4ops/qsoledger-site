#!/usr/bin/env python3
"""Copy the ready contest definitions from w4ops/mac-logger v2/main into contests/RA/.

  python3 .github/scripts/import_definitions.py /path/to/mac-logger [--hold ID ...] [--branch NAME]

Fetches v2/main (or the --branch given, e.g. a definitions PR not yet merged) in that checkout (its working tree is not touched or read), takes
LoggerCore/Sources/ContestEngine/Definitions/ from it, and:
  1. runs validate.py --feed on only the `status: ready` contests plus the
     templates, shared domains and rule-module registry they need (unverified contests stay out);
  2. writes each ready contest as contests/RA/<id>@<version>.json, self-contained: its template
     is merged in (README "Template merge"; variant defaults are left for the app) and every
     shared domain it names is copied into its own `domains` list;
  3. runs validate.py --feed again on the self-contained files alone, with no templates or
     shared domains present;
  4. rebuilds index.json (definitions.py build).
While contests/RA/locked says "false" (until the first TestFlight build), a changed contest is
rewritten in place at the same version. Once locked, a published <id>@<version>.json is never
rewritten: bump its version in mac-logger. With --branch, only the definitions come from that branch;
validate.py, schema/ and rule-modules.json always come from v2/main, so importing an unmerged branch never runs
its code (merge validator changes first). `--hold ID` keeps a ready contest out (e.g. while a fix is pending). Needs `jsonschema` (python3 -m pip install --user jsonschema). Signing happens on
main after merge (sign-definitions.yml).
"""
import copy
import io
import json
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FEED_DIR = ROOT / "contests" / "RA"
BRANCH = "v2/main"
DEFS = "LoggerCore/Sources/ContestEngine/Definitions"
TEMPLATE_DROP = ("$schema", "kind", "id", "version", "notes", "engineMin")
REPLACE_KEYS = {"modeGroups"}


def fail(msg):
    sys.exit(f"error: {msg}")


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True).stdout


def extract(repo, dest, branch):
    git(repo, "fetch", "--quiet", "origin", branch)
    commit = git(repo, "rev-parse", "FETCH_HEAD").decode().strip()
    tar = git(repo, "archive", "FETCH_HEAD", DEFS)
    with tarfile.open(fileobj=io.BytesIO(tar)) as t:
        t.extractall(dest, filter="data")
    return commit, dest / DEFS


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def dump(doc):
    return (json.dumps(doc, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def merge(base, over):
    out = copy.deepcopy(base)
    for k, v in over.items():
        mergeable = isinstance(v, dict) and isinstance(out.get(k), dict) and k not in REPLACE_KEYS
        out[k] = merge(out[k], v) if mergeable else copy.deepcopy(v)
    return out


def strings(node):
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for v in node.values():
            yield from strings(v)
    elif isinstance(node, list):
        for v in node:
            yield from strings(v)


def self_contained(contest, templates, shared):
    template = templates.get(contest.get("template"), {})
    base = {k: v for k, v in template.items() if k not in TEMPLATE_DROP}
    body = {k: v for k, v in contest.items() if k not in ("$schema", "template")}
    merged = merge(base, body)
    out = {k: merged[k] for k in body}
    out.update((k, merged[k]) for k in merged if k not in out)
    out["engineMin"] = max(contest["engineMin"], template.get("engineMin", 1))
    used = set(strings(out)) & set(shared)
    local = list(out.get("domains", []))
    for did in sorted(used):
        d = shared[did]
        local.append({k: d[k] for k in ("id", "title", "notes", "entries") if k in d})
    if local:
        out["domains"] = local
    return out


def self_contained_special_event(se):
    return {k: v for k, v in se.items() if k != "$schema"}


def validate(stage, src):
    shutil.copy(src / "validate.py", stage / "validate.py")
    shutil.copytree(src / "schema", stage / "schema")
    shutil.copy(src / "rule-modules.json", stage / "rule-modules.json")
    r = subprocess.run([sys.executable, str(stage / "validate.py"), "--feed"], capture_output=True, text=True)
    print("  " + (r.stdout.strip().splitlines() or ["(no output)"])[-1])
    if r.returncode:
        fail(f"validate.py --feed failed in {stage.name}:\n{r.stdout}{r.stderr}")


def feed_locked():
    """contests/RA/locked: "false" until the first TestFlight build; anything else, or no file, is locked."""
    path = FEED_DIR / "locked"
    return not path.exists() or path.read_text().strip() != "false"


def main(argv):
    args, hold, branch, tools_from_branch = [], set(), BRANCH, False
    while argv:
        a = argv.pop(0)
        if a == "--hold" and argv:
            hold.add(argv.pop(0))
        elif a == "--branch" and argv:
            branch = argv.pop(0)
        elif a == "--tools-from-branch":
            tools_from_branch = True
        else:
            args.append(a)
    if len(args) != 1:
        sys.exit(__doc__)
    repo = Path(args[0]).resolve()
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        commit, src = extract(repo, tmp / "src", branch)
        tools = src if (branch == BRANCH or tools_from_branch) else extract(repo, tmp / "tools", BRANCH)[1]
        print(f"mac-logger {branch} at {commit}")
        contests = {p.stem: load(p) for p in sorted((src / "contests").glob("*.json"))}
        se_dir = src / "special-events"
        special_events = {p.stem: load(p) for p in sorted(se_dir.glob("*.json"))} if se_dir.exists() else {}
        templates = {p.stem: load(p) for p in sorted((src / "templates").glob("*.json"))}
        shared = {p.stem: load(p) for p in sorted((src / "domains").glob("*.json"))}
        ready_contests = {i: c for i, c in contests.items() if c.get("status") == "ready" and i not in hold}
        ready_special = {i: se for i, se in special_events.items() if se.get("status") == "ready" and i not in hold}
        held = sorted([i for i in contests if i not in ready_contests] + [i for i in special_events if i not in ready_special])

        print("checking the ready definitions with the templates and domains they use")
        stage = tmp / "ready"
        (stage / "contests").mkdir(parents=True)
        for i in ready_contests:
            shutil.copy(src / "contests" / f"{i}.json", stage / "contests" / f"{i}.json")
        if ready_special:
            (stage / "special-events").mkdir(parents=True)
            for i in ready_special:
                shutil.copy(se_dir / f"{i}.json", stage / "special-events" / f"{i}.json")
        resolved = {i: self_contained(c, templates, shared) for i, c in ready_contests.items()}
        resolved_special = {i: self_contained_special_event(se) for i, se in ready_special.items()}
        for tid in sorted({c["template"] for c in ready_contests.values() if c.get("template")}):
            (stage / "templates").mkdir(exist_ok=True)
            shutil.copy(src / "templates" / f"{tid}.json", stage / "templates" / f"{tid}.json")
        for did in sorted({d for i, c in ready_contests.items() for d in set(strings(merge(templates.get(c.get("template"), {}), c))) & set(shared)}):
            (stage / "domains").mkdir(exist_ok=True)
            shutil.copy(src / "domains" / f"{did}.json", stage / "domains" / f"{did}.json")
        validate(stage, tools)

        print("checking the self-contained files on their own")
        alone = tmp / "alone"
        (alone / "contests").mkdir(parents=True)
        for i, doc in resolved.items():
            (alone / "contests" / f"{i}.json").write_bytes(dump(doc))
        if resolved_special:
            (alone / "special-events").mkdir(parents=True)
            for i, doc in resolved_special.items():
                (alone / "special-events" / f"{i}.json").write_bytes(dump(doc))
        validate(alone, tools)

        all_resolved = {**resolved, **resolved_special}
        locked = feed_locked()
        written, rewritten, unchanged = [], [], []
        for i, doc in sorted(all_resolved.items()):
            name = f"{i}@{doc['version']}.json"
            path = FEED_DIR / name
            data = dump(doc)
            if path.exists():
                if path.read_bytes() == data:
                    unchanged.append(name)
                    continue
                if locked:
                    fail(f"{name} is already published with different content and the feed is locked; bump \"version\" for {i} in mac-logger")
                path.write_bytes(data)
                rewritten.append(name)
            else:
                path.write_bytes(data)
                written.append(name)
    published = {p.name.split("@")[0] for p in FEED_DIR.glob("*@*.json")}
    subprocess.run([sys.executable, str(ROOT / ".github" / "scripts" / "definitions.py"), "build"], check=True)
    print(f"added {len(written)}: {', '.join(written) or '-'}")
    print(f"rewritten in place (feed unlocked) {len(rewritten)}: {', '.join(rewritten) or '-'}")
    print(f"already published, unchanged: {len(unchanged)}")
    print(f"held back (not ready): {len(held)}: {', '.join(held) or '-'}")
    stale = sorted(published - set(all_resolved))
    if stale:
        print(f"note: in the feed but not ready on {branch} (left as published): {', '.join(stale)}")


if __name__ == "__main__":
    main(sys.argv[1:])
