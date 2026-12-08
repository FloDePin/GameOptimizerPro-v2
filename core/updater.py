"""
GameOptimizerPro — updates from GitHub (stdlib only)

Releases are named by version only (2.1); the app tells its updates apart by the
integer in build.json (raised with every update). At start-up — when the user
leaves "check for updates" on — the app compares it with build.json on GitHub:

  * zip install: download the repository zip, unpack it to logs/update/ and
    check it, including the maintainer's signature over every file
    (core/update_sign.py); the user is asked to restart. tools/apply_update.py (from the new
    version) then waits until the app has exited, backs up every file it
    replaces (logs/update_backup_<build>/), copies the new files, removes app
    code that no longer exists and starts the app again. Answering "later"
    leaves it pending: the next start applies it before anything else runs.
  * git checkout (a .git folder): fetch, check the signature of the fetched
    commit, then `merge --ff-only` — only on a clean tree.

logs/ and profiles/ (the user's data) are never touched.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional
from core import update_sign
from core.i18n import tr as _tr

REPO = "FloDePin/GameOptimizerPro-v2"
BRANCH = "main"
BASE = Path(__file__).resolve().parent.parent
BUILD_FILE = BASE / "build.json"
RAW_BUILD_URL = f"https://raw.githubusercontent.com/{REPO}/{BRANCH}/build.json"
ZIP_URL = f"https://codeload.github.com/{REPO}/zip/refs/heads/{BRANCH}"
STAGING = BASE / "logs" / "update"
PENDING = STAGING / "pending.json"
MAX_ZIP_BYTES = 60 * 1024 * 1024
# Unpacked: a release is a few MB in a few hundred files. A zip that unpacks to far more (a "zip bomb")
# would fill the disk before the signature check could refuse it.
MAX_UNPACKED_BYTES = 300 * 1024 * 1024
MAX_FILES = 5000
USER_AGENT = "GameOptimizerPro-Updater"


@dataclass
class BuildInfo:
    build: int
    date: str = ""
    notes: str = ""           # German (older versions read only this one)
    notes_en: str = ""        # English; "" = the German text

    def text(self) -> str:
        """The notes in the app's language."""
        return _tr(self.notes, self.notes_en or self.notes)


def parse_build(text: str) -> Optional[BuildInfo]:
    try:
        d = json.loads(text)
        b = int(d["build"])
    except (ValueError, KeyError, TypeError):
        return None
    if b <= 0:
        return None
    return BuildInfo(b, str(d.get("date") or ""), str(d.get("notes") or ""), str(d.get("notes_en") or ""))


def local_build(base: Path = BASE) -> BuildInfo:
    try:
        return parse_build((base / "build.json").read_text(encoding="utf-8")) or BuildInfo(0)
    except OSError:
        return BuildInfo(0)


def _get(url: str, timeout: float) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Cache-Control": "no-cache"})
    with urllib.request.urlopen(req, timeout=timeout) as r:      # noqa: S310 — fixed https URLs
        return r.read(MAX_ZIP_BYTES + 1)


def fetch_remote(timeout: float = 6.0) -> Optional[BuildInfo]:
    """build.json of the newest release on GitHub, None when offline / unreadable."""
    try:
        return parse_build(_get(f"{RAW_BUILD_URL}?t={int(time.time())}", timeout).decode("utf-8", "replace"))
    except (urllib.error.URLError, OSError, ValueError):
        return None


def is_git_checkout(base: Path = BASE) -> bool:
    return (base / ".git").exists()


def _no_window() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0)


def git_clean(base: Path = BASE) -> Optional[bool]:
    """True = no local changes, False = changes, None = git not usable."""
    try:
        r = subprocess.run(["git", "-C", str(base), "status", "--porcelain", "--untracked-files=no"],
                           capture_output=True, text=True, timeout=20, creationflags=_no_window())
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0:
        return None
    return not r.stdout.strip()


class UnsignedUpdate(str):
    """The message of an update that was refused because of its signature (the app shows it once per
    build, also after the automatic check)."""


def unsigned_text(reason) -> UnsignedUpdate:
    return UnsignedUpdate(_tr(f"Update NICHT installiert — es ist nicht echt signiert: {reason}.\n\nDeine installierte Version "
               f"läuft unverändert weiter. Im Zweifel abwarten; von Hand herunterladen nur, wenn du sicher bist, "
               f"dass es vom Entwickler kommt.",
               f"Update NOT installed — its signature is not valid: {reason}.\n\nYour installed version keeps "
               f"running unchanged. When in doubt, wait; download it by hand only when you are sure that it comes "
               f"from the developer."))


def git_pull(base: Path = BASE) -> tuple[bool, str]:
    """`git pull --ff-only` in three steps: nothing of the fetched commit reaches the folder before its
    signature is checked."""
    def git(*args, timeout=30):
        r = subprocess.run(["git", "-C", str(base), *args], capture_output=True, timeout=timeout,
                           creationflags=_no_window())
        if r.returncode:
            raise OSError((r.stderr or r.stdout).decode("utf-8", "replace").strip()[-600:] or f"git {args[0]}")
        return r.stdout
    try:
        git("fetch", "--quiet", timeout=120)
        commit = git("rev-parse", "--verify", "@{upstream}^{commit}").decode().strip()
        info = parse_build(git("show", f"{commit}:build.json").decode("utf-8", "replace"))
        if info is None:
            return False, _tr("Update unvollständig (build.json fehlt)", "Update incomplete (build.json missing)")
        update_sign.verify_zip(git("archive", "--format=zip", commit, timeout=60), info.build)
        return True, git("merge", "--ff-only", commit, timeout=60).decode("utf-8", "replace").strip()[-600:]
    except update_sign.SignatureError as e:
        return False, unsigned_text(e)
    except (OSError, subprocess.SubprocessError) as e:
        return False, str(e)


# ── zip install ──────────────────────────────────────────────────────────────

def _check_size(zf: zipfile.ZipFile):
    """Before anything is unpacked or tested (testzip unpacks every file once, too)."""
    infos = zf.infolist()
    mb = sum(i.file_size for i in infos) / 2**20
    if len(infos) > MAX_FILES or mb * 2**20 > MAX_UNPACKED_BYTES:
        raise ValueError(_tr(f"das Update entpackt zu viel ({len(infos)} Dateien, {mb:.0f} MB)",
                             f"the update unpacks to too much ({len(infos)} files, {mb:.0f} MB)"))


def _safe_extract(zf: zipfile.ZipFile, dest: Path):
    """Extract without leaving dest (no '..' / absolute paths) and without filling the disk."""
    root = dest.resolve()
    _check_size(zf)
    for info in zf.infolist():
        target = (dest / info.filename).resolve()
        if root != target and root not in target.parents:
            raise ValueError(f"unsafe path in the update zip: {info.filename}")
    zf.extractall(dest)


def download_and_stage(remote: BuildInfo, progress: Optional[Callable[[str], None]] = None,
                       base: Path = BASE, fetch: Callable[[str, float], bytes] = _get) -> tuple[bool, str]:
    """Download the release, unpack it to logs/update/new and check it (complete, the offered build,
    signed by the maintainer). -> (ok, message); ok writes logs/update/pending.json."""
    staging = base / "logs" / "update"
    try:
        if progress:
            progress("download")
        data = fetch(ZIP_URL, 60.0)
        if len(data) > MAX_ZIP_BYTES:
            return False, _tr("Update-Download zu groß", "Update download too large")
        if staging.exists():
            shutil.rmtree(staging, ignore_errors=True)
        staging.mkdir(parents=True, exist_ok=True)
        zpath = staging / "download.zip"
        zpath.write_bytes(data)
        with zipfile.ZipFile(zpath) as zf:
            _check_size(zf)
            if zf.testzip() is not None:
                return False, _tr("Update-Download beschädigt", "Update download damaged")
            _safe_extract(zf, staging / "new")
        zpath.unlink(missing_ok=True)
        roots = [p for p in (staging / "new").iterdir() if p.is_dir()]
        root = roots[0] if len(roots) == 1 else staging / "new"
        got = local_build(root)
        if not (root / "GameOptimizerPro.py").exists() or not (root / "tools" / "apply_update.py").exists():
            return False, _tr("Update unvollständig (Programmdateien fehlen)", "Update incomplete (program files missing)")
        if got.build != remote.build:
            return False, _tr(f"Update passt nicht (Build {got.build} statt {remote.build})", f"Update does not match (build {got.build} instead of {remote.build})")
        update_sign.verify_tree(root, got.build)
        (staging / "pending.json").write_text(json.dumps({"build": got.build, "date": got.date,
                                                          "notes": got.notes, "dir": str(root)}),
                                              encoding="utf-8")
        return True, _tr(f"Build {got.build} bereit", f"Build {got.build} ready")
    except update_sign.SignatureError as e:
        shutil.rmtree(staging, ignore_errors=True)
        return False, unsigned_text(e)
    except (urllib.error.URLError, OSError, zipfile.BadZipFile, ValueError) as e:
        return False, _tr(f"Update-Download fehlgeschlagen: {e}", f"Update download failed: {e}")


def pending(base: Path = BASE) -> Optional[dict]:
    """The downloaded, not yet installed update — only if it is newer, complete, below logs/update and
    (checked again: it may have been lying there for days) signed."""
    marker = base / "logs" / "update" / "pending.json"
    try:
        d = json.loads(marker.read_text(encoding="utf-8"))
        build, root = int(d["build"]), Path(d["dir"]).resolve()
    except (OSError, ValueError, KeyError, TypeError):
        return None
    ok = build > local_build(base).build and (root / "tools" / "apply_update.py").exists() and \
        (base / "logs" / "update").resolve() in root.parents
    if ok:
        try:
            update_sign.verify_tree(root, build)
        except update_sign.SignatureError:
            ok = False
    if not ok:
        clear_pending(base)
        return None
    return d


def clear_pending(base: Path = BASE):
    shutil.rmtree(base / "logs" / "update", ignore_errors=True)


def gui_python() -> str:
    exe = Path(sys.executable)
    w = exe.with_name("pythonw.exe")
    return str(w if w.exists() else exe)


def launch_apply(info: dict, relaunch: bool = True, base: Path = BASE) -> bool:
    """Start the new version's apply script; it waits for this process to end.
    The caller must exit right after (the files are replaced then)."""
    script = Path(info["dir"]) / "tools" / "apply_update.py"
    args = [gui_python(), str(script), "--src", str(info["dir"]), "--dst", str(base),
            "--pid", str(os.getpid()), "--build", str(info.get("build", 0))]
    if relaunch:
        args.append("--relaunch")
    flags = (getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
             | _no_window())
    try:
        subprocess.Popen(args, cwd=str(base), close_fds=True, creationflags=flags)
        return True
    except OSError:
        return False
