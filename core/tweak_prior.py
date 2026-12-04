"""
GameOptimizerPro — what was there before a tweak

Many reverts write Windows' default. Right for most PCs, wrong for one where the value was something else
before: the own mouse settings, a service on "delayed start", the power plan of the PC's maker. So the app
looks at exactly those values right before it applies a tweak and, after the revert script has run, puts
back what they were.

Only what a revert script sets or deletes is recorded (read from the script itself), and only when
the tweak really changed it: a setting that already had the tweak's value is switched off by "revert" as
before. Tweaks that keep their own copy (…\\Software\\GameOptimizerPro in the registry) are left out.
"""

from __future__ import annotations

import re
import subprocess
import threading
from pathlib import Path

from core import safe_json

try:
    import winreg
except ImportError:
    winreg = None

_REG_SET = re.compile(r'''reg (?:add|delete) ["']([^"'$]+)["'] /v ("[^"$]+"|[^\s"$]+) (?:/t REG_|/f)''')
_OWN_COPY = re.compile(r"GameOptimizerPro(?!-Test)")
_SERVICE = re.compile(r"Set-Service (?:-Name )?([A-Za-z][\w.-]*) -StartupType")
_VFX = "HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\"
# values a revert sets through variables or another tool
EXTRA = {
    "ultimate_performance": ["plan"],
    "visual_effects_perf": [f"reg|{_VFX}VisualEffects|VisualFXSetting", f"reg|{_VFX}Advanced|TaskbarAnimations"],
    "disable_nahimic": ["svc|NahimicService", "svc|A-Volute", "svc|nahimicSvc"],
}
_START = {2: "auto", 3: "demand", 4: "disabled"}
_GUID = re.compile(r"[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}", re.I)


def targets(tweak) -> list[str]:
    """"reg|KEY|value", "svc|Name" or "plan" for everything this tweak's revert sets or deletes."""
    cmd = tweak.revert_cmd or ""
    if not cmd.strip() or _OWN_COPY.search(cmd):
        return []
    out = [f"reg|{k}|{v.strip(chr(34))}" for k, v in _REG_SET.findall(cmd)]
    out += [f"svc|{s}" for s in _SERVICE.findall(cmd)] + EXTRA.get(tweak.id, [])
    return list(dict.fromkeys(out))


def _hive(key: str):
    root, _, sub = key.partition("\\")
    return {"HKCU": winreg.HKEY_CURRENT_USER, "HKLM": winreg.HKEY_LOCAL_MACHINE, "HKU": winreg.HKEY_USERS}[root.upper()], sub


def _reg_get(key: str, name: str):
    """[type, data] or None when the value isn't there."""
    hive, sub = _hive(key)
    try:
        with winreg.OpenKey(hive, sub) as k:
            data, kind = winreg.QueryValueEx(k, name)
    except FileNotFoundError:
        return None
    return [kind, data.hex() if isinstance(data, bytes) else data]


def _powercfg(*args) -> str:
    r = subprocess.run(["powercfg", *args], capture_output=True, timeout=15,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return r.stdout.decode("ascii", "ignore")


def read(target: str):
    kind, _, rest = target.partition("|")
    if kind == "plan":
        m = _GUID.search(_powercfg("/getactivescheme"))
        return m.group(0).lower() if m else None
    if kind == "svc":
        key = "HKLM\\SYSTEM\\CurrentControlSet\\Services\\" + rest
        start, delayed = _reg_get(key, "Start"), _reg_get(key, "DelayedAutostart")
        mode = _START.get(start[1]) if start else None
        return "delayed-auto" if mode == "auto" and delayed and delayed[1] == 1 else mode
    key, _, name = rest.rpartition("|")
    return _reg_get(key, name)


def write(target: str, value):
    """Puts one value back. Raises OSError when Windows refuses."""
    kind, _, rest = target.partition("|")
    if kind == "plan":
        if value and value.lower() in _powercfg("/L").lower():       # a plan that still exists
            _powercfg("-setactive", value)
        return
    if kind == "svc":
        if value:
            r = subprocess.run(["sc.exe", "config", rest, "start=", value], capture_output=True, timeout=15,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if r.returncode:
                raise OSError(f"sc config {rest}: {r.returncode}")
        return
    key, _, name = rest.rpartition("|")
    hive, sub = _hive(key)
    if value is None:
        try:
            with winreg.OpenKey(hive, sub, 0, winreg.KEY_SET_VALUE) as k:
                winreg.DeleteValue(k, name)
        except FileNotFoundError:
            pass
        return
    vtype, data = value
    if vtype == winreg.REG_BINARY and isinstance(data, str):
        data = bytes.fromhex(data)
    with winreg.CreateKeyEx(hive, sub, 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, name, 0, vtype, data)


def capture(tweak) -> dict:
    """{target: value now}; a value that can't be read is left out."""
    out = {}
    for t in targets(tweak) if winreg else []:
        try:
            out[t] = read(t)
        except (OSError, KeyError, subprocess.SubprocessError):
            pass
    return out


class PriorStore:
    """logs/tweak_before.json: {tweak id: {target: value before}}."""

    def __init__(self, path: Path):
        self._path = path
        self._lock = threading.Lock()
        self._data: dict | None = None

    def _load(self) -> dict:
        if self._data is None:
            data = safe_json.read(self._path, {}, strict=True)        # unreadable right now: raises, tried again
            self._data = data if isinstance(data, dict) else {}
        return self._data

    def remember(self, tweak, before: dict):
        """After a successful apply: keep what it changed."""
        now = capture(tweak)
        changed = {t: v for t, v in before.items() if t in now and now[t] != v}
        with self._lock:
            try:
                data = self._load()
                if changed:
                    data[tweak.id] = changed
                elif data.pop(tweak.id, None) is None:
                    return
                safe_json.write(self._path, data)
            except safe_json.Unreadable:
                pass                                  # the revert then writes Windows' default, as before

    def forget(self, tweak_id: str):
        with self._lock:
            try:
                data = self._load()
                if data.pop(tweak_id, None) is not None:
                    safe_json.write(self._path, data)
            except safe_json.Unreadable:
                pass

    def restore(self, tweak_id: str) -> list[str]:
        """After the revert script: put the values from before back -> what did not work."""
        with self._lock:
            try:
                saved = dict(self._load().get(tweak_id) or {})
            except safe_json.Unreadable:
                return []
        failed = []
        for target, value in saved.items():
            try:
                write(target, value)
            except (OSError, KeyError, ValueError, TypeError, subprocess.SubprocessError) as e:
                failed.append(f"{target}: {e}")
        return failed
