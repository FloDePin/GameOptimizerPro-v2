"""
GameOptimizerPro Startup Loader
- Lädt beim Start das "Tray Default" Profil automatisch in Afterburner
- Prüft ob letzter Run gecrasht ist und warnt den User
- Registriert / entfernt GameOptimizerPro aus dem Windows-Autostart (geplante Aufgabe)
"""

import logging
import os, re, subprocess
try:
    import winreg
except ImportError:
    winreg = None
from pathlib import Path
from typing import Optional, Callable
from core.i18n import tr as _tr


AUTOSTART_KEY  = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Run"
AUTOSTART_NAME = "GameOptimizerPro"
TASK_NAME      = "GameOptimizerPro_Autostart"
NO_ADMIN_ARG   = "--no-admin-prompt"          # GameOptimizerPro.NO_ADMIN_PROMPT: no question at every sign-in


def _nw_flags():
    return subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


class StartupLoader:
    def __init__(self, base_dir: str, ab, pm, crash_recovery):
        self.base    = Path(base_dir)
        self.ab      = ab      # AfterburnerController
        self.pm      = pm      # ProfileManager
        self.cr      = crash_recovery
        self.last_error = ""      # why set_autostart() refused ("" = Windows' own reason is in the log)

    # ── Crash recovery check ──────────────────────────────────────────────────

    def check_and_handle_crash(self, on_crash_detected: Optional[Callable] = None) -> bool:
        """
        Call on startup. Returns True if a crash was detected.
        Loads last_stable profile if crash detected.
        """
        crashed_profile = self.cr.crashed_last_run()
        if crashed_profile is None:
            return False

        # Crash detected — load last stable profile
        last_stable = self.cr.load_last_stable()
        no_crash = self.cr.reset_failed()         # the tune ended, only the way back to stock did not work
        self.cr.clear_tuning_flag()

        loaded = False
        if last_stable and self.ab.available:
            from core.nvtune_core import TuneProfile
            try:
                p = TuneProfile.from_dict(last_stable)
                p.name = "__crash_recovery__"
                loaded = bool(self.ab.write_and_apply(2, p)[0])
            except Exception: pass
        stock = False
        if no_crash and not loaded and self.ab.available:
            try:
                stock = bool(self.ab.reset_to_stock(2)[0])
            except Exception: pass

        if on_crash_detected and no_crash:
            done = (_tr("Jetzt ist das letzte stabile Profil geladen.", "The last stable profile is loaded now.") if loaded else
                    _tr("Jetzt läuft sie mit Standardwerten.", "It runs at stock now.") if stock else
                    _tr("Auch jetzt hat Afterburner nichts übernommen — bitte Afterburner öffnen und dort auf Standard "
                        "zurücksetzen.", "Afterburner took nothing this time either — please open Afterburner and reset "
                        "it to stock there."))
            on_crash_detected(_tr(
                f"Nach dem letzten Tuning ließ sich die Grafikkarte nicht auf Standard zurücksetzen.\n\n{done}",
                f"After the last tuning run the graphics card could not be put back to stock.\n\n{done}"))
        elif on_crash_detected:
            if crashed_profile:
                name = crashed_profile.get("name", "?")
                core = crashed_profile.get("core_offset_mhz", 0)
                pwr  = crashed_profile.get("power_limit_pct", 100)
                what = _tr(f"Aktives Profil beim Crash: {name} (Core {core:+d} MHz, Power {pwr} %)",
                           f"Active profile at the crash: {name} (core {core:+d} MHz, power {pwr} %)"
                           ) if isinstance(core, int) else str(name)
            else:
                what = _tr("Welche Werte liefen, ist nicht mehr lesbar (die Datei wurde beim Absturz beschädigt).",
                           "Which values were running can't be read any more (the crash damaged the file).")
            # what really happened: this always said "loaded", also without a stable profile / Afterburner
            done = (_tr("GameOptimizerPro hat das letzte stabile Profil geladen.",
                        "GameOptimizerPro loaded the last stable profile.") if loaded else
                    _tr("Es gab kein stabiles Profil zum Laden (oder Afterburner ist nicht verfügbar) — bitte in "
                        "Afterburner prüfen, ob die Karte auf Standard läuft.",
                        "There was no stable profile to load (or Afterburner is not available) — please check in "
                        "Afterburner that the card runs at stock."))
            on_crash_detected(_tr(
                f"Der letzte Tuning-Lauf endete mit einem Absturz!\n\n{what}\n\n{done}\n"
                f"Empfehlung: Tuning mit konservativeren Werten wiederholen.",
                f"The last tuning run ended in a crash!\n\n{what}\n\n{done}\n"
                f"Recommendation: repeat the tune with more conservative values."))
        return True

    # ── Startup profile load ──────────────────────────────────────────────────

    def load_startup_profile(self) -> tuple[bool, str]:
        """
        Loads tray_default profile into Afterburner on startup.
        Returns (success, message).
        """
        if not self.ab.available:
            return False, "Afterburner not available"

        # Try tray default first
        profile = self.pm.get_tray_default()

        # Fallback: last applied profile
        if not profile:
            last = self.cr.load_last_applied()
            if last:
                from core.nvtune_core import TuneProfile
                try:
                    profile = TuneProfile.from_dict(last)
                except Exception: pass

        if not profile:
            return False, "No startup profile configured"

        # Don't load placeholder names
        if profile.name.startswith("__"):
            return False, "No startup profile configured"

        slot = self._startup_slot(profile)
        ok, err = self.ab.write_and_apply(slot, profile)
        if ok:
            return True, f"Startup profile loaded: {profile.name} (slot {slot})"
        return False, f"Failed to load startup profile: {err}"

    def _startup_slot(self, profile) -> int:
        """The slot that already holds the profile — applied from there, nothing else is
        overwritten and Afterburner needs no restart (it was always slot 2: an app start
        replaced what the user had there). Else slot 2 as before."""
        finder = getattr(self.ab, "slot_holding", None)
        if finder is not None:
            try:
                s = finder(profile)
            except Exception:
                s = None
            if s:
                return int(s)
        return 2

    # ── Windows Autostart (per Task Scheduler) ────────────────────────────────
    # Not through HKCU\Run: the app would ask for admin rights at every sign-in. Since round 55 the task
    # starts the app with normal rights and without the question (monitoring, tray, GPU watchdog; one click
    # restarts it as administrator). "/RL HIGHEST" starts it with admin rights and no prompt — then whoever
    # can change the app's or Python's files gets them too, so it is a choice of its own, and refused when
    # other accounts of the PC may write there.

    def is_autostart_enabled(self) -> bool:
        try:
            r = subprocess.run(["schtasks", "/Query", "/TN", TASK_NAME],
                               capture_output=True, text=True, creationflags=_nw_flags(), timeout=30)
            if r.returncode == 0:
                return True
        except Exception:
            pass
        # Migration: alter (UAC-verursachender) Run-Eintrag noch vorhanden?
        return self._legacy_run_present()

    def autostart_is_admin(self) -> bool:
        """Does the autostart task start the app with administrator rights?"""
        try:
            r = subprocess.run(["schtasks", "/Query", "/TN", TASK_NAME, "/XML"],
                               capture_output=True, creationflags=_nw_flags(), timeout=30)
            return r.returncode == 0 and "<RunLevel>HighestAvailable</RunLevel>" in self._xml_text(r.stdout or b"")
        except Exception:
            return False

    @staticmethod
    def _xml_text(xml) -> str:
        if isinstance(xml, bytes):               # schtasks writes UTF-16 into a file, the console's code page here
            return xml.decode("utf-16" if xml[:2] in (b"\xff\xfe", b"\xfe\xff") else "oem" if os.name == "nt" else "utf-8",
                              errors="replace")
        return xml

    @staticmethod
    def _gui_python() -> str:
        """pythonw.exe next to the running interpreter, so the logon task never
        opens a console window — even if the app was started with python.exe."""
        from core.app_launch import gui_python
        return gui_python()

    @staticmethod
    def harden_task(task_name: str = TASK_NAME, exe: str = "", script: str = "", extra: str = "") -> bool:
        """Fix the Task Scheduler defaults that `schtasks /Create` gives every task
        (verified on a throwaway task): ExecutionTimeLimit=PT72H would make
        Windows KILL the tray app after 3 days of uptime, and
        DisallowStartIfOnBatteries / StopIfGoingOnBatteries = True would keep it
        from starting on a laptop on battery and kill it on unplugging.
        exe + script: the task starts these from now on (everything else of the task stays; the
        paths go through the environment, so no character in them can end the PowerShell text).
        Idempotent; returns True if the settings were applied."""
        ps = (
            f"$t = Get-ScheduledTask -TaskName '{task_name}' -EA Stop; "
            "$s = $t.Settings; "
            "$s.ExecutionTimeLimit = 'PT0S'; "            # PT0S = no time limit
            "$s.DisallowStartIfOnBatteries = $false; "
            "$s.StopIfGoingOnBatteries = $false; "
            "if ($env:GOP_TASK_EXE) { $a = @($t.Actions)[0]; $a.Execute = $env:GOP_TASK_EXE; "
            "$a.Arguments = ('\"' + $env:GOP_TASK_SCRIPT + '\" ' + $env:GOP_TASK_ARGS).Trim() }; "
            "Set-ScheduledTask -InputObject $t | Out-Null; 'OK'"
        )
        try:
            r = subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive",
                 "-ExecutionPolicy", "Bypass", "-Command", ps],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=30, creationflags=_nw_flags(),
                env=dict(os.environ, GOP_TASK_EXE=exe, GOP_TASK_SCRIPT=script, GOP_TASK_ARGS=extra)
                if exe and script else None)
            return r.returncode == 0 and "OK" in (r.stdout or "")
        except Exception:
            return False

    def repair_autostart_task(self) -> bool:
        """If the autostart task exists: fix its settings (older versions), and its paths when they no
        longer fit — after a change of the Python version or a moved app folder the task started nothing
        any more while the settings page said "on" (round 54). Call from a background thread."""
        try:
            r = subprocess.run(["schtasks", "/Query", "/TN", TASK_NAME, "/XML"],
                               capture_output=True, creationflags=_nw_flags(), timeout=30)
            if r.returncode != 0:
                return False
        except Exception:
            return False
        new = self._task_paths(r.stdout or b"")
        if not new:
            return self.harden_task()
        ok = self.harden_task(exe=new[0], script=new[1],
                              extra=NO_ADMIN_ARG if NO_ADMIN_ARG in self._xml_text(r.stdout or b"") else "")
        logging.getLogger("gop.startup").info("Autostart: task now starts %s (%s)", new[0], "OK" if ok else "FAIL")
        return ok

    def _task_paths(self, xml) -> Optional[tuple[str, str]]:
        """(exe, script) the autostart task should start instead, None = it is fine as it is. Another app
        folder that still exists is left alone: the user may have two copies, and starting one once
        must not take the autostart from the other."""
        from html import unescape
        xml = self._xml_text(xml)
        cmd = re.search(r"<Command>(.*?)</Command>", xml, re.S)
        args = re.search(r"<Arguments>(.*?)</Arguments>", xml, re.S)
        if not cmd or not args:
            return None                          # not the task this app makes: hands off
        old_exe, old_args = (unescape(m.group(1)).strip() for m in (cmd, args))
        old_exe = old_exe.strip('"')
        old_script = old_args[1:].partition('"')[0] if old_args.startswith('"') else old_args
        exe, script = self._gui_python(), str(Path(__file__).resolve().parent.parent / "GameOptimizerPro.py")

        def same(a, b):
            return os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))
        if same(old_script, script):
            return None if same(old_exe, exe) else (exe, script)
        return None if os.path.exists(old_script) and os.path.exists(old_exe) else (exe, script)

    @staticmethod
    def open_to_others(exe: str, script: str) -> list[str]:
        """The app's and Python's places another account of this PC may change."""
        from core.path_safety import others_can_write
        app = os.path.dirname(script)
        return others_can_write([app, script, os.path.join(app, "core"), os.path.dirname(exe), exe])

    def set_autostart(self, enabled: bool, admin: bool = False) -> bool:
        """admin: with administrator rights and no prompt (see above) — False when that isn't safe here."""
        exe    = self._gui_python()
        script = str(Path(__file__).resolve().parent.parent / "GameOptimizerPro.py")
        self.last_error = ""
        try:
            if enabled and admin:
                bad = self.open_to_others(exe, script)
                if bad:
                    self.last_error = _tr(
                        f"Nicht eingerichtet: Andere Konten dieses PCs dürfen hier Dateien ändern:\n{bad[0]}\n\n"
                        "Damit bekämen sie beim Anmelden Administratorrechte. Verschiebe die App in deinen Benutzerordner "
                        "oder lass sie ohne Administratorrechte starten.",
                        f"Not set up: other accounts of this PC may change files here:\n{bad[0]}\n\n"
                        "They would get administrator rights at sign-in. Move the app into your user folder, or let it "
                        "start without administrator rights.")
                    logging.getLogger("gop.startup").warning("Autostart as admin refused, writable for others: %s", bad)
                    return False
            if enabled:
                # /TR als EIN Argument — subprocess quoted es korrekt (Pfade mit Leerzeichen)
                r = subprocess.run(
                    ["schtasks", "/Create", "/TN", TASK_NAME,
                     "/TR", f'"{exe}" "{script}"' + ("" if admin else f" {NO_ADMIN_ARG}"),
                     "/SC", "ONLOGON", "/RL", "HIGHEST" if admin else "LIMITED", "/F"],
                    capture_output=True, text=True, creationflags=_nw_flags(), timeout=30)
                self._remove_legacy_run()   # alten Run-Eintrag entfernen
                if r.returncode != 0:
                    # the settings page only says "failed" — the reason goes into the log
                    logging.getLogger("gop.startup").warning(
                        "Autostart: schtasks /Create failed (%s): %s", r.returncode,
                        ((r.stderr or "") + (r.stdout or "")).strip()[:300])
                    return False
                if not self.harden_task():  # no 72 h kill, runs on battery too
                    logging.getLogger("gop.startup").warning(
                        "Autostart: task created, its settings (time limit, battery) not changed")
                return True
            else:
                subprocess.run(["schtasks", "/Delete", "/TN", TASK_NAME, "/F"],
                               capture_output=True, text=True, creationflags=_nw_flags(), timeout=30)
                self._remove_legacy_run()
                return True
        except Exception:
            logging.getLogger("gop.startup").warning("Autostart change failed", exc_info=True)
            return False

    # ── Legacy HKCU\Run Migration/Cleanup ─────────────────────────────────────

    def _legacy_run_present(self) -> bool:
        if not winreg:
            return False
        try:
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOSTART_KEY, 0, winreg.KEY_READ)
            winreg.QueryValueEx(key, AUTOSTART_NAME)
            winreg.CloseKey(key)
            return True
        except Exception:
            return False

    def _remove_legacy_run(self):
        if not winreg:
            return
        try:
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOSTART_KEY, 0, winreg.KEY_SET_VALUE)
            try:
                winreg.DeleteValue(key, AUTOSTART_NAME)
            except FileNotFoundError:
                pass
            winreg.CloseKey(key)
        except Exception:
            pass
