"""
GameOptimizerPro — is this update really from the maintainer? (standard library only)

The app runs as administrator and replaces its own code with what it downloads. HTTPS only proves
that the zip came from GitHub: anyone who gets into the GitHub account (or a stolen token) could put
other code there. So every release carries `update.sig` — the SHA-256 of every file plus the build
number, signed with a key that is not on GitHub (tools/sign_update.py). The app knows the public half
and takes an update only when

  * the signature is valid,
  * the signed build number is the one that was offered (no older release under a new number),
  * every file is in the list with exactly that content, and no file is missing or extra.

RSA-3072, PKCS#1 v1.5, SHA-256. Verifying needs no secret: the expected block is built completely and
compared as a whole (no parsing of the decrypted block, the classic mistake).
Line endings don't count: git hands out some files with CRLF, others with LF.
"""

from __future__ import annotations

import hashlib
import io
import json
import zipfile
from pathlib import Path

from core.i18n import tr as _tr

SIG_FILE = "update.sig"
HEADER = "GameOptimizerPro update 1"
PUBLIC_E = 65537
PUBLIC_N = int(
    "c19084b0ee7126e75ecd9350fd2b599a6b53828980b792ff22527544fbe588021ab3dd55f3c2106ca6f1294af2ad5bce"
    "505367e8d5e2d3e22fa6e1b2494bc0c8455bff311a32ac2520cb3603f645f7ad8f127f553e22cc6d964ac254cc770eee"
    "10326a75a899da5bcb95b58f2b2fba9fc07a797c3711f6941c8a16e42e1279b91b01d3b8812762aca093c781c44fd02b"
    "af6a32bb1e00dd9d9cc917e9396ad2570536256ad5e5386324075a5ee8851d9a63ffefc53567a0e69434447705e29d5f"
    "8e8a14760660929bfdffd1f76097c0b658e2c9240f4e50c4309b41e9dd9a819646255fca847e7bac098a435fabeb7d11"
    "3fba26aa1044e446ff2980aba7d904536fdfcc16f7a8dbc4cadc9318850cf2eb7fda5097ab730088c7ef0e226226a337"
    "7751ab8ebb2d8a5741a9a04445520112e6cfdceca0f189d3da95cd8bcc5adda3a7f6572d48e2a0b4076af5aec3ba8066"
    "7c625f0950f52baf6ace80b6f0aa58b014a3fdf23183fc193aba2f156ee0181e231e0f5e6c59a996dcd66f3827a2dca1", 16)
# Not signed and never installed: the CI's own files (tools/apply_update.py leaves them out as well)
UNSIGNED_TOP = (".github",)

_DIGEST_INFO = bytes.fromhex("3031300d060960864801650304020105000420")     # SHA-256, RFC 8017


class SignatureError(ValueError):
    """The update is not signed by the maintainer or was changed afterwards."""


def file_hash(data: bytes) -> str:
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def is_signed_path(rel: str) -> bool:
    return rel != SIG_FILE and rel.split("/", 1)[0] not in UNSIGNED_TOP


def payload(build: int, files: dict) -> bytes:
    """What is signed: the header, the build number and every file, in a fixed order."""
    lines = [HEADER, f"build {int(build)}"] + [f"{files[p]}  {p}" for p in sorted(files)]
    return ("\n".join(lines) + "\n").encode("utf-8")


def _block(data: bytes, size: int) -> bytes:
    t = _DIGEST_INFO + hashlib.sha256(data).digest()
    return b"\x00\x01" + b"\xff" * (size - len(t) - 3) + b"\x00" + t


def sign(data: bytes, n: int, d: int) -> str:
    """Only for tools/sign_update.py and the tests: the app has no private key."""
    size = (n.bit_length() + 7) // 8
    return pow(int.from_bytes(_block(data, size), "big"), d, n).to_bytes(size, "big").hex()


def signature_ok(data: bytes, sig_hex: str, n: int | None = None, e: int = PUBLIC_E) -> bool:
    n = PUBLIC_N if n is None else n
    size = (n.bit_length() + 7) // 8
    try:
        sig = bytes.fromhex(sig_hex)
    except (ValueError, TypeError):
        return False
    s = int.from_bytes(sig, "big")
    if size < 256 or len(sig) != size or s >= n:
        return False
    return pow(s, e, n).to_bytes(size, "big") == _block(data, size)


def verify(sig_text: str, files: dict, build: int, n: int | None = None):
    """files: {relative path with '/': content hash} of the update. Raises SignatureError."""
    try:
        d = json.loads(sig_text)
        signed, number, sig = dict(d["files"]), int(d["build"]), str(d["sig"])
    except (ValueError, KeyError, TypeError):
        raise SignatureError(_tr("die Signaturdatei fehlt oder ist unlesbar",
                                 "the signature file is missing or unreadable")) from None
    if not all(isinstance(p, str) and isinstance(h, str) for p, h in signed.items()) or \
            not signature_ok(payload(number, signed), sig, n):
        raise SignatureError(_tr("die Signatur ist ungültig", "the signature is not valid"))
    if number != int(build):
        raise SignatureError(_tr(f"signiert ist Build {number}, angeboten wurde Build {build}",
                                 f"build {number} is signed, build {build} was offered"))
    have = {p: h for p, h in files.items() if is_signed_path(p)}
    bad = sorted(set(have) ^ set(signed)) or sorted(p for p in signed if have[p] != signed[p])
    if bad:
        raise SignatureError(_tr(f"{len(bad)} Datei(en) passen nicht zur Signatur, z. B. {bad[0]}",
                                 f"{len(bad)} file(s) don't match the signature, e.g. {bad[0]}"))


def tree_files(root: Path) -> dict:
    """{path: hash} of every file below root."""
    out = {}
    for p in sorted(root.rglob("*")):
        if p.is_file():
            out[p.relative_to(root).as_posix()] = file_hash(p.read_bytes())
    return out


def verify_zip(data: bytes, build: int, n: int | None = None):
    """The zip of a `git archive` (no folder around it). Raises SignatureError."""
    files, sig = {}, ""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            for info in zf.infolist():
                if not info.is_dir():
                    content = zf.read(info)
                    files[info.filename] = file_hash(content)
                    if info.filename == SIG_FILE:
                        sig = content.decode("utf-8", "replace")
    except (zipfile.BadZipFile, OSError) as e:
        raise SignatureError(str(e)) from None
    verify(sig, files, build, n)


def verify_tree(root: Path, build: int, n: int | None = None):
    """Raises SignatureError (also when a file can't be read)."""
    try:
        files = tree_files(root)
        sig = (root / SIG_FILE).read_text(encoding="utf-8") if (root / SIG_FILE).exists() else ""
    except OSError as e:
        raise SignatureError(str(e)) from None
    verify(sig, files, build, n)
