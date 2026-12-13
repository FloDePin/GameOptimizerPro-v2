"""
GameOptimizerPro Crash Recovery
Erkennt GPU TDR (Timeout Detection & Recovery) Events via Windows Event Log.
Schreibt "last_stable" Profil vor jedem Tuning-Schritt.
Beim nächsten Start: prüft ob letzter Run gecrasht ist → lädt letztes stabiles Profil.
"""

import os, json, subprocess, time
from pathlib import Path
from datetime import datetime
from typing import Optional


class CrashRecovery:
    def __init__(self, base_dir: str):
        self.base = Path(base_dir)
        self.base.mkdir(parents=True, exist_ok=True)
        self._crash_flag  = self.base / ".crash_flag"
        self._last_stable = self.base / ".last_stable_profile.json"
        self._last_applied = self.base / ".last_applied_profile.json"

    # ── Flag management ───────────────────────────────────────────────────────

    def set_tuning_active(self, profile_data: dict):
        """Call before each tuning step. Marks tuning in progress. On disk (flushed) before the step
        starts: this file is read after the PC froze in exactly this step."""
        from core import safe_json
        safe_json.write(self._crash_flag, {"ts": datetime.now().isoformat(), "profile": profile_data},
                        indent=None, backup=False)

    def set_reset_failed(self):
        """The run is over, but Afterburner did not take the stock values: the flag stays, marked — no
        crash, yet the card may still run the last test step (nvtune_tuner._back_to_stock)."""
        from core import safe_json
        safe_json.write(self._crash_flag, {"ts": datetime.now().isoformat(), "profile": self.crashed_last_run() or {},
                                           "reset_failed": True}, indent=None, backup=False)

    def reset_failed(self) -> bool:
        try:
            return bool(json.loads(self._crash_flag.read_text(encoding="utf-8")).get("reset_failed"))
        except Exception:
            return False

    def clear_tuning_flag(self):
        """Call after successful step or on clean exit."""
        for wait in (0.0, 0.1, 0.3):             # a virus scanner lets go within moments
            if wait:
                time.sleep(wait)
            try:
                self._crash_flag.unlink(missing_ok=True)
                return
            except OSError:
                continue

    def crashed_last_run(self) -> Optional[dict]:
        """
        Returns the profile that was active when last crash happened ({} = there was a crash, but the
        flag file is damaged), or None if last run was clean.
        """
        if not self._crash_flag.exists():
            return None
        try:
            p = json.loads(self._crash_flag.read_text(encoding="utf-8")).get("profile")
        except Exception:
            # the flag is there, so a step was running: a hard crash can leave the file empty or full
            # of zeros — that used to read as "no crash", at exactly the crash it was made for
            return {}
        return p if isinstance(p, dict) else {}

    # ── Stable profile tracking ───────────────────────────────────────────────

    def save_last_stable(self, profile_dict: dict):
        """Save the last known-good profile (atomic, the last good copy kept: core/safe_json)."""
        from core import safe_json
        safe_json.write(self._last_stable, profile_dict)

    def load_last_stable(self) -> Optional[dict]:
        from core import safe_json
        d = safe_json.read(self._last_stable, None)
        return d if isinstance(d, dict) else None

    def save_last_applied(self, profile_dict: dict):
        """Track the most recently applied profile (for startup loader)."""
        from core import safe_json
        safe_json.write(self._last_applied, profile_dict)
        if self.reset_failed():              # Afterburner takes values again: nothing left to put right
            self.clear_tuning_flag()

    def rename_last_applied(self, old: str, new: str) -> bool:
        """A profile was renamed: the last-applied record follows. Its time stays
        — the GPU watchdog counts events since the profile was APPLIED."""
        try:
            d = self.load_last_applied()
            if not d or d.get("name") != old:
                return False
            st = self._last_applied.stat()
            d["name"] = new
            self.save_last_applied(d)
            os.utime(self._last_applied, (st.st_atime, st.st_mtime))
            return True
        except OSError:
            return False

    def load_last_applied(self) -> Optional[dict]:
        """A broken file after a power cut: the last good copy (core/safe_json) — the profile the
        PC starts with must not just vanish."""
        from core import safe_json
        d = safe_json.read(self._last_applied, None)
        return d if isinstance(d, dict) else None

    # ── TDR detection via Windows Event Log ──────────────────────────────────

    # Display driver reset (Display 4101) and the NVIDIA driver's error reports
    # nvlddmkm 13 (graphics exception) / 14. The live Rundum run on an RTX 4080
    # (memory +1500) logged a burst of nvlddmkm 13 + 14 when FurMark's picture
    # got green speckles, the screens went black and FurMark died — no 4101, so
    # a 4101-only check missed that crash. NOT nvlddmkm 153: the driver logs it
    # at the end of EVERY stress step (the worker is stopped mid-kernel) — 17x
    # in a run without any problem; counting it stopped a tune at stock clocks.
    GPU_ERROR_EVENTS = "4101,13,14"

    def check_tdr_since(self, seconds_back: int = 120) -> bool:
        """
        Check Windows Event Log for a driver reset / NVIDIA GPU error in the
        last N seconds. Returns True if one was found.
        """
        if os.name != "nt":
            return False
        try:                                   # native first: no powershell.exe mid-step (23.10.)
            import time as _time
            from core.gpu_flight import events_since
            return bool(events_since(_time.time() - int(seconds_back),
                                     {"nvlddmkm": {13, 14}, "Display": {4101}}))
        except Exception:
            pass                               # the native API not usable here: PowerShell
        try:
            ps_cmd = (
                f"$cutoff = (Get-Date).AddSeconds(-{int(seconds_back)}); "
                f"$events = Get-WinEvent -FilterHashtable "
                f"@{{LogName='System'; Id={self.GPU_ERROR_EVENTS}; StartTime=$cutoff}} "
                f"-ErrorAction SilentlyContinue | "
                f"Where-Object {{ $_.Id -eq 4101 -or $_.ProviderName -eq 'nvlddmkm' }}; "
                f"if ($events) {{ 'TDR_FOUND' }} else {{ 'NO_TDR' }}"
            )
            result = subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive",
                 "-ExecutionPolicy", "Bypass", "-Command", ps_cmd],
                capture_output=True, text=True, timeout=10,
                creationflags=subprocess.CREATE_NO_WINDOW
            )
            return "TDR_FOUND" in result.stdout
        except Exception:
            return False

