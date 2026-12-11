#!/usr/bin/env python3
"""Build, sign and verify the contest-definition index served at
https://qsoledger.com/contests/RA/.

  python3 .github/scripts/definitions.py build              # rewrite index.json from the files present
  python3 .github/scripts/definitions.py sign KEY.pem       # build, then write index.json.sig
  python3 .github/scripts/definitions.py verify             # check index.json, hashes and signature

Signing and verifying need the `cryptography` package
(python3 -m pip install --user cryptography). Building does not.
"""
import base64
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FEED_DIR = ROOT / "contests" / "RA"
BASE_URL = "https://qsoledger.com/contests/RA/"
INDEX = FEED_DIR / "index.json"
SIG = FEED_DIR / "index.json.sig"
PUBLIC_KEY = FEED_DIR / "public-key.txt"
FILE_RE = re.compile(r"^(?P<id>[a-z0-9][a-z0-9-]*)@(?P<version>[1-9][0-9]*)\.json$")


def fail(msg):
    sys.exit(f"error: {msg}")


def listing(doc):
    """Metadata the app shows in Events before a definition is downloaded."""
    out = {}
    for key in ("kind", "status", "name", "year", "group", "family", "adifContestID", "cabrilloContest"):
        if doc.get(key) is not None:
            out[key] = doc[key]
    sponsor = doc.get("sponsor")
    if isinstance(sponsor, dict):
        sponsor = sponsor.get("name")
    if sponsor:
        out["sponsor"] = sponsor
    periods = [{"start": p["start"], "end": p["end"]} for p in doc.get("periods") or [] if p.get("start") and p.get("end")]
    if periods:
        out["periods"] = periods
    modes = doc.get("modeGroups")
    if isinstance(modes, dict) and modes:
        out["modeGroups"] = sorted(modes)
    rules = (doc.get("source") or {}).get("rulesURL")
    if rules:
        out["rulesURL"] = rules
    return out


def build_index_bytes():
    entries = []
    for path in sorted(FEED_DIR.glob("*.json")):
        if path.name == INDEX.name:
            continue
        m = FILE_RE.match(path.name)
        if not m:
            fail(f"{path.name}: definition files must be named <id>@<version>.json (lowercase id, integer version)")
        raw = path.read_bytes()
        try:
            doc = json.loads(raw)
        except ValueError as e:
            fail(f"{path.name}: not valid JSON ({e})")
        if doc.get("id") != m["id"]:
            fail(f"{path.name}: \"id\" inside the file must be \"{m['id']}\"")
        version = doc.get("version")
        if type(version) is not int or version != int(m["version"]):
            fail(f"{path.name}: \"version\" inside the file must be {m['version']}")
        engine_min = doc.get("engineMin")
        if type(engine_min) is not int or engine_min < 1:
            fail(f"{path.name}: \"engineMin\" must be a positive integer")
        entry = {
            "id": m["id"],
            "version": int(m["version"]),
            "engineMin": engine_min,
            "sha256": hashlib.sha256(raw).hexdigest(),
            "url": BASE_URL + path.name,
        }
        entry.update(listing(doc))
        entries.append(entry)
    entries.sort(key=lambda e: (e["id"], e["version"]))
    index = {"format": 1, "definitions": entries}
    return (json.dumps(index, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def load_private_key(path):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    data = Path(path).read_bytes()
    if b"OPENSSH PRIVATE KEY" in data:
        key = serialization.load_ssh_private_key(data, password=None)
    else:
        key = serialization.load_pem_private_key(data, password=None)
    if not isinstance(key, Ed25519PrivateKey):
        fail("signing key is not an Ed25519 private key")
    return key


def load_public_key():
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    if not PUBLIC_KEY.exists():
        fail(f"{PUBLIC_KEY.relative_to(ROOT)} is missing")
    raw = base64.b64decode(PUBLIC_KEY.read_text().strip(), validate=True)
    if len(raw) != 32:
        fail(f"public-key.txt must be base64 of 32 raw bytes, got {len(raw)} bytes")
    return Ed25519PublicKey.from_public_bytes(raw)


def cmd_build():
    data = build_index_bytes()
    if INDEX.exists() and INDEX.read_bytes() == data:
        print("index.json is up to date")
    else:
        INDEX.write_bytes(data)
        print("wrote index.json")


def cmd_sign(key_path):
    cmd_build()
    key = load_private_key(key_path)
    signature = key.sign(INDEX.read_bytes())
    SIG.write_bytes(base64.b64encode(signature))
    print("wrote index.json.sig")


def cmd_verify():
    from cryptography.exceptions import InvalidSignature
    if not INDEX.exists():
        fail("index.json is missing")
    data = INDEX.read_bytes()
    if data != build_index_bytes():
        fail("index.json does not match the definition files (run build)")
    for entry in json.loads(data)["definitions"]:
        name = entry["url"][len(BASE_URL):]
        if hashlib.sha256((FEED_DIR / name).read_bytes()).hexdigest() != entry["sha256"]:
            fail(f"sha256 mismatch for {name}")
    if not SIG.exists():
        fail("index.json.sig is missing")
    signature = base64.b64decode(SIG.read_bytes().strip(), validate=True)
    if len(signature) != 64:
        fail(f"index.json.sig must be base64 of 64 raw bytes, got {len(signature)} bytes")
    try:
        load_public_key().verify(signature, data)
    except InvalidSignature:
        fail("signature does not verify against public-key.txt")
    print(f"OK: index.json lists {len(json.loads(data)['definitions'])} definition(s); signature verifies")


def main(argv):
    if argv[:1] == ["build"] and len(argv) == 1:
        cmd_build()
    elif argv[:1] == ["sign"] and len(argv) == 2:
        cmd_sign(argv[1])
    elif argv[:1] == ["verify"] and len(argv) == 1:
        cmd_verify()
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
