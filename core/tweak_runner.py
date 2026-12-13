"""
GameOptimizerPro Tweak Runner
Executes PowerShell tweaks as subprocess, tracks state, provides revert.
"""

import logging, os, re, subprocess, threading
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable, Optional
from core import tweak_prior
from core.i18n import tr as _tr
from core.tweaks import Tweak, get_by_id


LOG_DAYS = 30


def open_log(log_dir: Path) -> logging.Logger:
    """logs/tweaks_<day>.log for everything below the logger "gop" (tweaks, start-up). Created with the
    first line (every start used to leave a file, most of them empty), kept for LOG_DAYS days. Not on
    the root logger: other packages' messages don't belong in it."""
    top = logging.getLogger("gop")
    for h in list(top.handlers):
        if getattr(h, "_gop_tweak_log", False):
            top.removeHandler(h)
            h.close()
    now = datetime.now()
    h = logging.FileHandler(log_dir / f"tweaks_{now:%Y%m%d}.log", encoding="utf-8", delay=True)
    h._gop_tweak_log = True
    h.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
    top.addHandler(h)
    top.setLevel(logging.INFO)
    top.propagate = False
    oldest = f"tweaks_{now - timedelta(days=LOG_DAYS):%Y%m%d}.log"
    for f in log_dir.glob("tweaks_*.log"):
        if re.fullmatch(r"tweaks_\d{8}\.log", f.name) and f.name < oldest:
            try:
                f.unlink()
            except OSError:
                pass
    return logging.getLogger("gop.tweaks")


class TweakRunner:
    def __init__(self, log_dir: str = "logs"):
        self._log_dir = Path(log_dir)
        self._log_dir.mkdir(parents=True, exist_ok=True)
        # Keep the state file next to the logs (absolute) — NOT a CWD-relative
        # path, which would land elsewhere when the app is started from another
        # working dir (autostart / UAC relaunch) and lose the applied-state.
        self._state_file = self._log_dir / "applied_tweaks.json"
        self._lock = threading.RLock()
        self.last_superseded: list[str] = []
        self.last_note = ""                  # what the last successful revert has to add ("" = nothing)
        self._removed: set = set()           # dropped this session (a late merge must not bring them back)
        self._starting: dict[str, str] = {}  # its script runs right now: in the file already, not in the list
        self._state_ok = True
        self._applied: dict[str, str] = self._load_state()
        self._prior = tweak_prior.PriorStore(self._log_dir / "tweak_before.json")
        self.normalized = self._normalize()

        self.logger = open_log(self._log_dir)

    def _load_state(self) -> dict:
        """Which tweaks THIS app applied — what "revert" and the live status rely on. Not readable
        right now (a virus scanner at boot): start empty, but never write {} over the file —
        _save_state reads it again and merges (audit 2026-10-23: it used to be overwritten, and
        the app could no longer revert its own tweaks)."""
        from core import safe_json
        try:
            data = safe_json.read(self._state_file, {}, strict=True)
            self._state_ok = True
        except safe_json.Unreadable:
            self._state_ok = False
            data = {}
        return data if isinstance(data, dict) else {}

    def _drop(self, tweak_id: str, shelve: bool = False) -> bool:
        """No longer applied by this app (under the lock). shelve: it was not reverted, its values may
        still be there — what was before them stays noted for the next apply."""
        self._removed.add(tweak_id)
        if self._applied.pop(tweak_id, None) is None:
            return False
        if shelve and get_by_id(tweak_id):
            self._prior.shelve(tweak_id)
        else:
            self._prior.forget(tweak_id)
        return True

    def _normalize(self) -> list[str]:
        """Either-or tweaks applied together by older versions (both DNS
        providers, several power plans): only the one applied LAST is in effect —
        drop the others from the list, otherwise the drift check would ping-pong
        between them. Returns the dropped ids."""
        from core.tweaks import EXCLUSIVE_GROUPS
        dropped = []
        with self._lock:
            for group in EXCLUSIVE_GROUPS:
                members = [t for t in group if t in self._applied]
                if len(members) > 1:
                    newest = max(members, key=lambda t: str(self._applied.get(t) or ""))
                    for t in members:
                        if t != newest:
                            self._drop(t)
                            dropped.append(t)
            if dropped:
                self._save_state()
        return dropped

    def adopt(self, old_id: str, new_id: str):
        """An either-or choice was changed outside the app (e.g. the DNS): the
        choice that is really active is the one this app manages from now on."""
        with self._lock:
            if old_id in self._applied:
                self._drop(old_id)
                self._removed.discard(new_id)
                self._applied[new_id] = datetime.now().isoformat()
                self._save_state()

    def forget(self, tweak_ids):
        """No longer tracked as applied (drift dialog: dropped by the user, or the
        re-apply failed) — under the lock: the drift re-apply runs in a worker thread
        while the window can apply / revert at the same time."""
        with self._lock:
            gone = [tid for tid in tweak_ids if self._drop(tid, shelve=True)]
            if gone:
                self._save_state()
        return gone

    def _save_state(self) -> bool:
        """-> True when the list is on disk."""
        from core import safe_json
        with self._lock:
            if not self._state_ok:
                # the file could not be read at start: read it now and keep what is in it
                try:
                    disk = safe_json.read(self._state_file, {}, strict=True)
                except safe_json.Unreadable:
                    self.logger.warning("applied_tweaks.json still not readable — the change is "
                                        "kept in memory, the file is not overwritten")
                    return False
                merged = {k: v for k, v in (disk if isinstance(disk, dict) else {}).items()
                          if k not in self._removed}
                merged.update(self._applied)
                self._applied = merged
                self._state_ok = True
            return safe_json.write(self._state_file, {**self._starting, **self._applied})

    def is_applied(self, tweak_id: str) -> bool:
        return tweak_id in self._applied

    def known_applied(self) -> list[str]:
        """Applied ids that are still tweaks (not retired / unknown to this version)."""
        with self._lock:
            return [tid for tid in self._applied if get_by_id(tid)]

    def retired_applied(self) -> list[str]:
        """Applied ids of tweaks this version took out (core.tweaks.RETIRED_TWEAKS)."""
        from core.tweaks import RETIRED_TWEAKS
        with self._lock:
            return [tid for tid in self._applied if tid in RETIRED_TWEAKS]

    def clean_retired(self, tweak_id: str) -> tuple[bool, str]:
        """'Revert all' for a tweak that no longer exists: remove only the value the old
        tweak set (if it is still that value) and stop tracking it."""
        from core.tweaks import RETIRED_TWEAKS
        cmd = RETIRED_TWEAKS.get(tweak_id, ("", "", ""))[2]
        ok, out = self._run_ps(cmd) if cmd else (True, "")
        self.logger.info(f"RETIRED {tweak_id}: {'OK' if ok else 'FAIL'} | {out[:200]}")
        if ok:
            self.forget([tweak_id])
        return ok, out

    def _begin(self, tweak: Tweak, before: dict, missing: list) -> str:
        """Before the script changes anything: the values from before and the tweak itself on disk — a file
        that can't be written, or an app that ends meanwhile, must not cost the way back (round 55).
        -> "" or why nothing may be changed."""
        from core.tweaks import alternatives_of
        if missing:
            return _tr(f"Nichts geändert: Der jetzige Wert ist nicht lesbar, ein Zurücksetzen wäre unvollständig ({missing[0]})",
                       f"Nothing changed: the current value can't be read, a revert would be incomplete ({missing[0]})")
        refused = _tr("Nichts geändert: Der jetzige Wert ließ sich nicht sichern (Datei gesperrt, Laufwerk voll oder Ordner "
                      "schreibgeschützt?). Bitte noch einmal versuchen.",
                      "Nothing changed: the current value could not be saved (file locked, drive full or folder "
                      "write-protected?). Please try again.")
        with self._lock:
            again = tweak.id in self._applied
            if not self._prior.begin(tweak.id, before, [t for t in alternatives_of(tweak.id) if t in self._applied]):
                return refused
            if not again:
                self._starting[tweak.id] = datetime.now().isoformat()
                if not self._save_state():
                    del self._starting[tweak.id]
                    self._prior.cancel(tweak.id)
                    return refused
        return ""

    def apply(
        self,
        tweak: Tweak,
        on_result: Optional[Callable[[str, bool, str], None]] = None
    ) -> tuple[bool, str]:
        """Apply a tweak. Returns (success, output)."""
        cmd = tweak.ps_command.strip()
        again = tweak.id in self._applied    # after a drift: what was there before the first time still counts
        missing: list = []
        before = self._prior.originals(tweak.id, tweak_prior.capture(tweak, missing))
        self.last_superseded = []
        refused = self._begin(tweak, before, missing)
        if refused:
            self.logger.warning(f"APPLY {tweak.id}: NOT STARTED | {refused}")
            if on_result:
                on_result(tweak.id, False, refused)
            return False, refused
        ok, out = self._run_ps(cmd, getattr(tweak, "timeout_s", 60))
        self.logger.info(f"APPLY {tweak.id}: {'OK' if ok else 'FAIL'} | {out[:200]}")
        if not ok:
            # timed out or stopped half-way: what it had changed by then is not what the user had —
            # a second, successful apply noted exactly that as "before" (round 54)
            self._prior.failed(tweak.id, before)
            with self._lock:
                if self._starting.pop(tweak.id, None):
                    self._save_state()
        else:
            from core.tweaks import alternatives_of
            with self._lock:
                self._starting.pop(tweak.id, None)
                # an either-or alternative is replaced by this one (e.g. DNS)
                self.last_superseded = [t for t in alternatives_of(tweak.id)
                                        if t in self._applied]
                self._prior.remember(tweak, before, keep=again, replaced=self.last_superseded)
                self._removed.discard(tweak.id)
                self._applied[tweak.id] = datetime.now().isoformat()
                for t in self.last_superseded:
                    self._drop(t)
                self._save_state()
            if self.last_superseded:
                self.logger.info(f"SUPERSEDED by {tweak.id}: {', '.join(self.last_superseded)}")
        if on_result:
            on_result(tweak.id, ok, out)
        return ok, out

    def revert(
        self,
        tweak: Tweak,
        on_result: Optional[Callable[[str, bool, str], None]] = None
    ) -> tuple[bool, str]:
        """Revert a tweak if revert_cmd is defined. Not OK when a value from before could not be put back:
        the tweak stays in the list and the value stays noted, so the revert can be repeated."""
        self.last_note = ""
        if not tweak.revert_cmd:
            msg = f"No revert command for '{tweak.name}'"
            if on_result: on_result(tweak.id, False, msg)
            return False, msg
        ok, out = self._run_ps(tweak.revert_cmd.strip(), getattr(tweak, "timeout_s", 60))
        self.logger.info(f"REVERT {tweak.id}: {'OK' if ok else 'FAIL'} | {out[:200]}")
        if ok:
            # the script wrote Windows' defaults: put back what was there before the tweak
            if tweak.id in tweak_prior.ONLY_PRIOR and not self._prior.noted(tweak.id):
                self.last_note = _tr("kein früherer Wert notiert — bleibt beim Windows-Standard",
                                     "no earlier value noted — stays at Windows' default")
            failed = self._prior.restore(tweak.id)
            for msg in failed:
                self.logger.warning(f"REVERT {tweak.id}: not put back — {msg}")
            if failed:
                ok = False
                out = _tr("Windows' Standard ist gesetzt, aber der Wert von vorher ließ sich nicht zurückschreiben "
                          "(bleibt notiert, bitte erneut zurücksetzen): ",
                          "Windows' default is set, but the value from before could not be written back "
                          "(still noted, please revert again): ") + failed[0] + (f" (+{len(failed) - 1})" if failed[1:] else "")
        if ok and (tweak.id in self._applied or not self._state_ok):
            with self._lock:
                self._drop(tweak.id)
                if not self._save_state():
                    self.last_note = _tr("zurückgesetzt, aber nicht vermerkt (Datei gesperrt?) — nach einem Neustart der App "
                                         "kann er wieder als angewendet dastehen",
                                         "reverted, but not recorded (file locked?) — after a restart of the app it may be "
                                         "listed as applied again")
        if on_result: on_result(tweak.id, ok, out)
        return ok, out

    def backup_registry(self, label: str = "Backup"):
        """Exportiert die betroffenen Registry-Zweige als .reg (wie in v1).
        Best-effort: ein fehlgeschlagenes Backup blockiert nie das Anwenden."""
        try:
            from core import registry_backup
            res = registry_backup.create(label)
            self.logger.info(
                f"REGBACKUP {label}: saved={res.saved} skipped={res.skipped} -> {res.path}")
            return res
        except Exception as e:
            self.logger.warning(f"REGBACKUP {label} failed: {e}")
            return None

    def apply_batch(
        self,
        tweaks: list[Tweak],
        on_each: Optional[Callable[[Tweak, bool, str], None]] = None,
        on_progress: Optional[Callable[[int, int], None]] = None
    ) -> dict[str, tuple[bool, str]]:
        # Sicherheitsnetz vor einem Stapel-Apply (v1-Verhalten: PreApply)
        self.backup_registry("PreApply")
        results = {}
        for i, tweak in enumerate(tweaks):
            ok, out = self.apply(tweak)
            results[tweak.id] = (ok, out)
            if on_each: on_each(tweak, ok, out)
            if on_progress: on_progress(i + 1, len(tweaks))
        return results

    def revert_all(
        self,
        on_each: Optional[Callable[[Tweak, bool, str], None]] = None
    ) -> dict[str, tuple[bool, str]]:
        # Sicherheitsnetz vor einem Massen-Revert (v1-Verhalten: PreRevert)
        self.backup_registry("PreRevert")
        results = {}
        applied_ids = list(self._applied.keys())
        for tid in applied_ids:
            tweak = get_by_id(tid)
            if tweak:
                ok, out = self.revert(tweak)
                results[tid] = (ok, out)
                if on_each: on_each(tweak, ok, out)
        for tid in self.retired_applied():
            results[tid] = self.clean_retired(tid)
        return results

    @staticmethod
    def _run_ps(command: str, timeout: int = 60) -> tuple[bool, str]:
        """Run a PowerShell command block silently (no window), return (success, output)."""
        try:
            # CREATE_NO_WINDOW + WindowStyle Hidden = completely invisible on Windows
            flags = 0
            startupinfo = None
            if os.name == "nt":
                flags = subprocess.CREATE_NO_WINDOW
                startupinfo = subprocess.STARTUPINFO()
                startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                startupinfo.wShowWindow = 0  # SW_HIDE

            result = subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive",
                 "-WindowStyle", "Hidden",
                 "-ExecutionPolicy", "Bypass", "-Command", command],
                capture_output=True, text=True, timeout=timeout,
                encoding="oem" if os.name == "nt" else "utf-8", errors="replace",
                creationflags=flags,
                startupinfo=startupinfo,
            )
            out = ((result.stdout or "") + (result.stderr or "")).strip()
            return result.returncode == 0, out
        except subprocess.TimeoutExpired:
            return False, f"Timeout after {timeout}s"
        except Exception as e:
            return False, str(e)
