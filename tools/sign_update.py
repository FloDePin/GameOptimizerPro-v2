r"""
GameOptimizerPro — sign a release (maintainer only; see core/update_sign.py for what it is for)

    python tools\sign_update.py keygen   create the signing key once (needs openssl — Git brings it)
    python tools\sign_update.py sign     hash everything that is staged in git, sign it, write and
                                         stage update.sig — the last step before `git commit`
    python tools\sign_update.py check    does update.sig belong to what is in git? (also in the CI)

The private key is kept outside the repository: %LOCALAPPDATA%\GameOptimizerPro-Release\update_key.pem
(GOP_SIGN_KEY: another place). Without it no update can be signed any more and the installed apps stop
taking updates — keep a copy on another drive. It never goes to GitHub.
"""

import base64
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from core import update_sign as US                                                   # noqa: E402

KEY = Path(os.environ.get("GOP_SIGN_KEY") or
           Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "GameOptimizerPro-Release" / "update_key.pem")


def git(*args, data: bytes | None = None, root: Path = ROOT) -> bytes:
    r = subprocess.run(["git", "-C", str(root), *args], input=data, capture_output=True)
    if r.returncode:
        raise SystemExit(f"git {' '.join(args)}: {r.stderr.decode('utf-8', 'replace').strip()}")
    return r.stdout


def index_files(root: Path = ROOT) -> dict:
    """{path: content} of git's index — exactly what the next commit (and GitHub's zip) holds."""
    entries = []
    for line in git("ls-files", "-s", "-z", root=root).split(b"\0"):
        if line:
            meta, path = line.split(b"\t", 1)
            entries.append((path.decode("utf-8"), meta.split()[1]))
    out, blob = {}, git("cat-file", "--batch", data=b"".join(s + b"\n" for _p, s in entries), root=root)
    pos = 0
    for path, _sha in entries:
        end = blob.index(b"\n", pos)
        size = int(blob[pos:end].split()[2])
        out[path] = blob[end + 1:end + 1 + size]
        pos = end + 1 + size + 1
    return out


def build_number(files: dict) -> int:
    return int(json.loads(files["build.json"].decode("utf-8"))["build"])


def _der_ints(der: bytes) -> list:
    """The integers of a PKCS#1 RSAPrivateKey: version, n, e, d, …"""
    def head(i):
        size, i = der[i + 1], i + 2
        if size & 0x80:
            k = size & 0x7F
            size, i = int.from_bytes(der[i:i + k], "big"), i + k
        return size, i
    if der[0] != 0x30:
        raise ValueError("no PKCS#1 key")
    _size, i = head(0)
    out = []
    while i < len(der) and der[i] == 0x02:
        size, i = head(i)
        out.append(int.from_bytes(der[i:i + size], "big"))
        i += size
    return out


def private_key(path: Path = KEY) -> tuple[int, int]:
    """(n, d) from a "BEGIN RSA PRIVATE KEY" file."""
    try:
        text = path.read_text(encoding="ascii")
    except OSError as e:
        raise SystemExit(f"no signing key: {e}")
    if "BEGIN RSA PRIVATE KEY" not in text:
        raise SystemExit(f"{path}: not a PKCS#1 RSA key")
    _v, n, _e, d, *_rest = _der_ints(base64.b64decode("".join(
        ln for ln in text.splitlines() if ln and not ln.startswith("-----"))))
    return n, d


def _openssl() -> str:
    exe = shutil.which("openssl")
    if exe:
        return exe
    base = Path(git("--exec-path").decode().strip())
    for up in base.parents:
        for rel in ("usr/bin/openssl.exe", "bin/openssl.exe", "mingw64/bin/openssl.exe"):
            if (up / rel).exists():
                return str(up / rel)
    raise SystemExit("openssl not found (Git for Windows brings it)")


def keygen(path: Path = KEY) -> int:
    if path.exists():
        raise SystemExit(f"{path} exists already — a new key would lock out every installed app")
    path.parent.mkdir(parents=True, exist_ok=True)
    r = subprocess.run([_openssl(), "genrsa", "-traditional", "-out", str(path), "3072"], capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(r.stderr)
    n, _d = private_key(path)
    print(f"key: {path}\npublic modulus for core/update_sign.py:")
    h = f"{n:x}"
    for i in range(0, len(h), 96):
        print(f'    "{h[i:i + 96]}"')
    return 0


def make(files: dict, n: int, d: int) -> str:
    """The text of update.sig for {path: content}."""
    hashes = {p: US.file_hash(c) for p, c in files.items() if US.is_signed_path(p)}
    build = build_number(files)
    return json.dumps({"build": build, "files": hashes, "sig": US.sign(US.payload(build, hashes), n, d)},
                      indent=0, sort_keys=True) + "\n"


def sign(root: Path = ROOT) -> int:
    n, d = private_key()
    if n != US.PUBLIC_N:
        raise SystemExit("this key does not belong to the public key in core/update_sign.py")
    files = index_files(root)
    (root / US.SIG_FILE).write_text(make(files, n, d), encoding="utf-8", newline="\n")
    git("add", "--", US.SIG_FILE, root=root)
    print(f"signed: build {build_number(files)}, {len(files)} files -> {US.SIG_FILE} (staged)")
    dirty = [x for x in git("diff", "--name-only", root=root).decode().splitlines() if x]
    if dirty:
        print("NOT staged, so not signed:", ", ".join(dirty[:10]))
        return 1
    return check(root)


def check(root: Path = ROOT) -> int:
    files = index_files(root)
    try:
        US.verify(files.get(US.SIG_FILE, b"").decode("utf-8", "replace"),
                  {p: US.file_hash(c) for p, c in files.items()}, build_number(files))
    except US.SignatureError as e:
        print(f"FAIL update.sig: {e} — run: python tools/sign_update.py sign")
        return 1
    print(f"ok   update.sig belongs to these files (build {build_number(files)})")
    return 0


if __name__ == "__main__":
    cmds = {"keygen": keygen, "sign": sign, "check": check}
    if len(sys.argv) != 2 or sys.argv[1] not in cmds:
        print(__doc__)
        sys.exit(2)
    sys.exit(cmds[sys.argv[1]]())
