# qsoledger-site
QSOledger.com marketing site for QSO Ledger, the ham radio logbook for Mac (GitHub Pages)

## Contest definitions feed

QSO Ledger downloads contest definitions from `https://qsoledger.com/contests/RA/`, so new contests reach the app without an App Store release.

`RA` is revision A of the feed format. It is not a contest year: the same `contests/RA/` folder carries every year's contests for as long as the app reads this feed format. Only an incompatible change (a new signing key or signature method, or a list layout older apps can't read) gets a new folder beside it, `contests/RB/`, then `RC` and so on. The old folder stays frozen for older apps.

| File | Format |
| --- | --- |
| `contests/RA/<id>@<version>.json` | One contest definition. Must contain `"id"` and `"version"` matching the file name (lowercase id, integer version) and an integer `"engineMin"`. |
| `contests/RA/index.json` | Generated, never edit by hand. UTF-8 JSON: `{"format": 1, "definitions": [{"id", "version", "engineMin", "sha256", "url"}]}`, sorted by id then version. `sha256` is lowercase hex of the definition file's exact bytes; `url` is absolute. |
| `contests/RA/index.json.sig` | Generated. Base64 (standard alphabet, padded, one line, no trailing newline) of the raw 64-byte Ed25519 signature over the exact bytes of `index.json`. |
| `contests/RA/public-key.txt` | Base64 of the raw 32-byte Ed25519 public key (one line). The app bundles the same value. |

In the app (CryptoKit):

```swift
let key = try Curve25519.Signing.PublicKey(rawRepresentation: Data(base64Encoded: bundledPublicKeyBase64)!)
let sig = Data(base64Encoded: String(decoding: sigBytes, as: UTF8.self).trimmingCharacters(in: .whitespacesAndNewlines))!
guard key.isValidSignature(sig, for: indexBytes) else { /* reject the feed */ }
// then check each downloaded definition's SHA-256 against its index entry
```

### Publishing

Add or change a file under `contests/RA/` and merge to `main`. The **Sign contest definitions** Action rebuilds `index.json`, signs it with the `CONTEST_SIGNING_KEY` repository secret (an Ed25519 private key, either OpenSSH format from `ssh-keygen` or PEM PKCS#8), verifies the signature against `public-key.txt` and commits `index.json` and `index.json.sig`; GitHub Pages then serves them. Pull requests that touch `contests/` get a check that the files build into an index.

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
