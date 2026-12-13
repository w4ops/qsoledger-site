# qsoledger-site
QSOledger.com marketing site for QSO Ledger, the ham radio logbook for Mac (GitHub Pages)

## Upcoming DXpeditions list

QSO Ledger's Upcoming DXpeditions window, the DXpeditions list in the iPhone/iPad Spots tab, the DXpeditions widget and the DXpedition tag on DX spots all read `https://qsoledger.com/dxpeditions/index.json`, checking it at most every 6 hours.

```json
{"format": 1, "updated": "2026-12-13", "dxpeditions": [{"call": "3Y0L", "location": "Peter I", "start": "2027-02-01", "end": "2027-02-28"}]}
```

`start` and `end` are the first and last UTC days on the air. Use full calls only (no bare prefixes like `T8`). Rows whose last day has passed may stay; the app hides them. The list is kept by hand from published announcements and credits NG3K's Announced DX Operations in the app. Don't automate copying from NG3K's page without his permission.

## Contest definitions feed

QSO Ledger downloads contest definitions from `https://qsoledger.com/contests/RA/`, so new contests reach the app without an App Store release.

`RA` is revision A of the feed format. It is not a contest year: the same `contests/RA/` folder carries every year's contests for as long as the app reads this feed format. Only an incompatible change (a new signing key or signature method, or a list layout older apps can't read) gets a new folder beside it, `contests/RB/`, then `RC` and so on. The old folder stays frozen for older apps.

| File | Format |
| --- | --- |
| `contests/RA/<id>@<version>.json` | One contest definition. Must contain `"id"` and `"version"` matching the file name (lowercase id, integer version) and an integer `"engineMin"`. |
| `contests/RA/index.json` | Generated, never edit by hand. UTF-8 JSON: `{"format": 1, "definitions": [{"id", "version", "engineMin", "sha256", "url"}]}`, sorted by id then version. Each entry also copies listing fields from its file so the app can show a contest in Events before downloading it: `kind`, `status`, `name`, `year`, `group`, `family`, `adifContestID`, `cabrilloContest`, `sponsor` (name), `periods` (`start`/`end`), `modeGroups` (group ids) and `rulesURL`. `sha256` is lowercase hex of the definition file's exact bytes; `url` is absolute. |
| `contests/RA/index.json.sig` | Generated. Base64 (standard alphabet, padded, one line, no trailing newline) of the raw 64-byte Ed25519 signature over the exact bytes of `index.json`. |
| `contests/RA/public-key.txt` | Base64 of the raw 32-byte Ed25519 public key (one line). The app bundles the same value. |

In the app (CryptoKit):

```swift
let key = try Curve25519.Signing.PublicKey(rawRepresentation: Data(base64Encoded: bundledPublicKeyBase64)!)
let sig = Data(base64Encoded: String(decoding: sigBytes, as: UTF8.self).trimmingCharacters(in: .whitespacesAndNewlines))!
guard key.isValidSignature(sig, for: indexBytes) else { /* reject the feed */ }
// then check each downloaded definition's SHA-256 against its index entry
```

### What the feed carries

Only contests marked `status: ready` in `w4ops/mac-logger` (`v2/main`, `LoggerCore/Sources/ContestEngine/Definitions/`). Each file is self-contained: its template is merged in and every shared domain it uses (`us-states`, `arrl-rac-sections`, …) is copied into its own `domains` list, so the file's SHA-256 in the index covers everything it needs. Templates, shared domains and the rule-module registry are not published as files. Variant defaults are left in place; the app merges them as it does for its bundled definitions.

The app keeps its bundled definitions as the floor: for each contest id it uses the highest `version` whose `engineMin` is no higher than its own engine number, and only replaces a bundled definition with a higher version. Every 2027 file is `engineMin` 1, the first engine.

Until the first TestFlight build the feed is unlocked: `contests/RA/locked` says `false`, and a published `<id>@<version>.json` may be rewritten in place at the same version (a re-import overwrites changed files; the PR check allows it). Before the first TestFlight build, change `contests/RA/locked` to `true`. From then on a published file never changes (pull requests that modify one fail the check, and the import refuses), and a corrected contest gets a new version, e.g. `202702`. Anything other than `false`, or a missing file, counts as locked, and the lock is one-way: the PR check fails a change from locked back to `false`.

### Publishing

To bring in contests from mac-logger, run this with a local clone of it (needs `python3 -m pip install --user jsonschema`), then open a pull request with the result:

```sh
python3 .github/scripts/import_definitions.py ~/path/to/mac-logger
```

It fetches `v2/main`, runs `validate.py --feed` on the ready contests with the templates and domains they use, writes the self-contained files, checks them again on their own, and rebuilds `index.json`. Unverified contests are listed as held back.

`--hold ID ...` keeps ready contests out too. Until w4ops/mac-logger#352 (Vermont FT8/FT4 fix) and w4ops/mac-logger#354 (Salmon Run bonus `per` change) are merged, run it with `--hold vt-qso-party --hold wa-salmon-run` so their old files aren't published.

Merge the pull request to `main`. The **Sign contest definitions** Action rebuilds `index.json`, signs it with the `CONTEST_SIGNING_KEY` repository secret (an Ed25519 private key, either OpenSSH format from `ssh-keygen` or PEM PKCS#8), verifies the signature against `public-key.txt` and commits `index.json` and `index.json.sig`; GitHub Pages then serves them. Pull requests that touch `contests/` get a check that the files build into an index.

Locally (signing and verifying need `python3 -m pip install --user cryptography`):

```sh
python3 .github/scripts/definitions.py build            # rewrite index.json
python3 .github/scripts/definitions.py sign KEY.pem     # build + write index.json.sig
python3 .github/scripts/definitions.py verify           # hashes + signature vs public-key.txt
```

Make a key with the `ssh-keygen` built into macOS, and print the public key for `public-key.txt`:

```sh
ssh-keygen -t ed25519 -N "" -C qsoledger-contests -f ~/contest-signing
awk '{print $2}' ~/contest-signing.pub | base64 -d | tail -c 32 | base64
```

With OpenSSL 3 instead: `openssl genpkey -algorithm ed25519 -out contest-signing.pem`, then
`openssl pkey -in contest-signing.pem -pubout -outform DER | tail -c 32 | base64`.

Never commit the private key.
