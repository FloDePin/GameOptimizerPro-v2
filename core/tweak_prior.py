"""
GameOptimizerPro — what was there before a tweak

Many reverts write Windows' default. Right for most PCs, wrong for one where the value was something else
before: the own mouse settings, a service on "delayed start", the power plan of the PC's maker. So the app
looks at exactly those values right before it applies a tweak and, after the revert script has run, puts
back what they were.

Only what a revert script sets or deletes is recorded (read from the script itself; what it sets through
variables, per device or with another tool is listed in EXTRA and live_targets), and only when the tweak
really changed it: a setting that already had the tweak's value is switched off by "revert" as before.
Tweaks that keep their own copy (…\\Software\\GameOptimizerPro in the registry) are left out.

Round 54: a value is never forgotten while it could still be needed. A tweak that failed half-way leaves
what it had already changed as "pending" (value before + value it left behind): the next apply takes the
real original from there. A value that could not be written back stays noted, and the revert says so.

Round 55: the values are on disk BEFORE the tweak changes anything ("started"). They used to be written
afterwards, and a write that failed (file locked, disk full) or an app that ended meanwhile lost them without
a word. Can't they be read or written, the tweak is not applied.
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
_MEDIA = "HKLM\\SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion\\Multimedia\\SystemProfile"
# values a revert sets through variables or another tool
EXTRA = {
    "ultimate_performance": ["plan"],
    "power_high": ["plan"],
    "power_balanced": ["plan"],
    # "?:\\pagefile.sys" = Windows manages it; anything else is the own drive / size
    "pagefile_system_managed": ["reg|HKLM\\SYSTEM\\CurrentControlSet\\Control\\Session Manager\\Memory Management|PagingFiles"],
    # not SystemResponsiveness: audio_service_priority shares it (its own marker decides there)
    "disable_network_throttle": [f"reg|{_MEDIA}|NetworkThrottlingIndex"],
    "mmcss_audio_profile": [f"reg|{_MEDIA}\\Tasks\\Audio|{n}" for n in ("Latency Sensitive", "Scheduling Category", "SFIO Priority")],
    "prevent_device_companion": ["reg|HKLM\\SOFTWARE\\Policies\\Microsoft\\Windows\\Device Metadata|PreventDeviceMetadataFromNetwork"],
    "explorer_folder_discovery": ["reg|HKCU\\Software\\Classes\\Local Settings\\Software\\Microsoft\\Windows\\Shell\\Bags"
                                  "\\AllFolders\\Shell|FolderType"],
    "windowed_game_optimizations": ["dx|SwapEffectUpgradeEnable"],
    "disable_tcp_autotuning": ["tcp|autotuninglevel"],
    "visual_effects_perf": [f"reg|{_VFX}VisualEffects|VisualFXSetting", f"reg|{_VFX}Advanced|TaskbarAnimations"],
    "disable_nahimic": ["svc|NahimicService", "svc|A-Volute", "svc|nahimicSvc"],
}
# tweaks whose "revert" is nothing but the value from before (what they set is Windows' default)
ONLY_PRIOR = {"power_balanced", "pagefile_system_managed"}
PENDING = "~pending"
STARTED = "~started"

_SOUNDS = "HKCU\\AppEvents\\Schemes"
_TCPIP = "HKLM\\SYSTEM\\CurrentControlSet\\Services\\Tcpip\\Parameters\\Interfaces"
_NET = "HKLM\\SYSTEM\\CurrentControlSet\\Control\\Class\\{4d36e972-e325-11ce-bfc1-08002be10318}"
_GPU = "HKLM\\SYSTEM\\CurrentControlSet\\Control\\Class\\{4d36e968-e325-11ce-bfc1-08002be10318}"
_DISKS = "HKLM\\SYSTEM\\CurrentControlSet\\Services\\disk\\Enum"
_ENUM = "HKLM\\SYSTEM\\CurrentControlSet\\Enum"
_DX = "HKCU\\Software\\Microsoft\\DirectX\\UserGpuPreferences"
# on mains power: screen off, sleep, hibernate — set to "never" by the two performance plans
_IDLE = (("7516b95f-f776-4464-8c53-06167f40cc99", "3c0bc021-c8a8-4e07-a973-6b14cbcb2b7e"),
         ("238c9fa8-0aad-41ed-83f4-97be242c8f20", "29f6c1db-86da-48c5-9fdb-f2b67b1f44da"),
         ("238c9fa8-0aad-41ed-83f4-97be242c8f20", "9d7815a6-7ee4-497e-8888-515a05f02364"))
_AUTOTUNING = ("disabled", "highlyrestricted", "restricted", "normal", "experimental")
_START = {2: "auto", 3: "demand", 4: "disabled"}
_NONE = object()                                      # "could not be read" (None = the value isn't there)
_GUID = re.compile(r"[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}", re.I)


def targets(tweak) -> list[str]:
    """"reg|KEY|value", "svc|Name" or "plan" for everything this tweak's revert sets or deletes."""
    cmd = tweak.revert_cmd or ""
    if not cmd.strip():
        return []
    out = []
    if not _OWN_COPY.search(cmd):
        out = [f"reg|{k}|{v.strip(chr(34))}" for k, v in _REG_SET.findall(cmd)]
        out += [f"svc|{s}" for s in _SERVICE.findall(cmd)]
    return list(dict.fromkeys(out + EXTRA.get(tweak.id, [])))


def _subkeys(key: str) -> list[str]:
    hive, sub = _hive(key)
    out = []
    try:
        with winreg.OpenKey(hive, sub) as k:
            while True:
                out.append(winreg.EnumKey(k, len(out)))
    except OSError:                                   # no more of them, or the key isn't there
        return out


def live_targets(tweak) -> list[str]:
    """What only this PC knows: one value per sound, network adapter, graphics card, drive or on the
    power plan in use. "dev|KEY|value" is "reg" without creating the key: the device may be gone."""
    tid, out = tweak.id, []
    if tid == "disable_sound_scheme":
        out = [f"reg|{_SOUNDS}|"]
        for app in _subkeys(_SOUNDS + "\\Apps"):
            base = f"{_SOUNDS}\\Apps\\{app}"
            out += [f"dev|{base}\\{event}\\.Current|" for event in _subkeys(base)]
    elif tid == "disable_nagle":
        out = [f"dev|{_TCPIP}\\{i}|{n}" for i in _subkeys(_TCPIP) for n in ("TcpAckFrequency", "TCPNoDelay")]
    elif tid in ("nic_power_saving", "enable_rss"):
        name = "PnPCapabilities" if tid == "nic_power_saving" else "*RSS"
        out = [f"dev|{_NET}\\{i}|{name}" for i in _subkeys(_NET) if re.fullmatch(r"\d{4}", i)]
    elif tid == "amd_disable_ulps":
        out = [f"dev|{_GPU}\\{i}|{n}" for i in _subkeys(_GPU) if re.fullmatch(r"\d{4}", i)
               for n in ("EnableULPS", "EnableULPS_NA")]
    elif tid == "disable_write_cache_flush":
        n = _reg_get(_DISKS, "Count")
        ids = [_reg_get(_DISKS, str(i)) for i in range(int(n[1]) if n else 0)]
        out = [f"dev|{_ENUM}\\{d[1]}\\Device Parameters\\Disk|CacheIsPowerProtected" for d in ids if d]
    elif tid in ("ultimate_performance", "power_high"):
        plan = read("plan")                           # only matters when it is the tweak's own plan already
        out = [f"idle|{plan}|{sub}|{setting}" for sub, setting in _IDLE] if plan else []
    return out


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
    if kind == "idle":                                # the last two numbers: on mains power, on battery
        nums = re.findall(r"0x[0-9a-f]{8}", _powercfg("/query", *rest.split("|")), re.I)
        return int(nums[-2], 16) if len(nums) >= 2 else None
    if kind == "dx":
        cur = _reg_get(_DX, "DirectXUserGlobalSettings")
        return next((p.partition("=")[2] for p in str(cur[1] if cur else "").split(";") if p.startswith(rest + "=")), None)
    if kind == "tcp":
        r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                            "[string](Get-NetTCPSetting -SettingName Internet).AutoTuningLevelLocal"],
                           capture_output=True, timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        level = r.stdout.decode("ascii", "ignore").strip().lower()
        if level not in _AUTOTUNING:
            raise OSError("autotuning level not readable")
        return level
    key, _, name = rest.rpartition("|")
    return _reg_get(key, name)


def _run(*args):
    r = subprocess.run([*args], capture_output=True, timeout=15, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode:
        raise OSError(f"{args[0]}: {r.returncode}")


def write(target: str, value):
    """Puts one value back. Raises OSError when Windows refuses."""
    kind, _, rest = target.partition("|")
    if kind == "plan":
        if value and value.lower() in _powercfg("/L").lower():       # a plan that still exists
            _run("powercfg", "-setactive", value)
        return
    if kind == "svc":
        if value:
            r = subprocess.run(["sc.exe", "config", rest, "start=", value], capture_output=True, timeout=15,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if r.returncode and r.returncode != 1060:                 # 1060: the service is gone by now
                raise OSError(f"sc config {rest}: {r.returncode}")
        return
    if kind == "idle":
        plan, sub, setting = rest.split("|")
        if value is not None and plan.lower() in _powercfg("/L").lower():
            _run("powercfg", "/SETACVALUEINDEX", plan, sub, setting, str(int(value)))
            _run("powercfg", "/SETACTIVE", "SCHEME_CURRENT")          # takes effect if it is the plan in use
        return
    if kind == "dx":
        cur = _reg_get(_DX, "DirectXUserGlobalSettings")
        parts = [p for p in str(cur[1] if cur else "").split(";") if p and not p.startswith(rest + "=")]
        parts += [f"{rest}={value}"] if value is not None else []
        write(f"reg|{_DX}|DirectXUserGlobalSettings", [winreg.REG_SZ, ";".join(parts) + ";"] if parts else None)
        return
    if kind == "tcp":
        if value in _AUTOTUNING:
            _run("netsh", "int", "tcp", "set", "global", f"autotuninglevel={value}")
        return
    key, _, name = rest.rpartition("|")
    hive, sub = _hive(key)
    if kind == "dev":
        try:
            winreg.OpenKey(hive, sub).Close()
        except FileNotFoundError:
            return                                    # the device or program is gone: nothing to put back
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


def capture(tweak, missing: list | None = None) -> dict:
    """{target: value now}; a value that can't be read is left out and named in `missing`."""
    if not winreg:
        return {}
    unread = []
    try:
        live = live_targets(tweak)
    except (OSError, KeyError, ValueError, subprocess.SubprocessError) as e:
        live = []
        unread.append(str(e))
    names = targets(tweak) + live
    out = _read_all(names)
    if missing is not None:
        missing += unread + [t for t in names if t not in out]
    return out


def _whole(before: dict, note: dict) -> dict:
    """Two things belong together, also the part the tweak did not change: the plan in use with its times,
    and a sound scheme with its sounds (one that was silent before must not get Windows' default)."""
    if note and before.get("plan"):
        note.setdefault("plan", before["plan"])
    if f"reg|{_SOUNDS}|" in note:
        note = {**before, **note}
    return note


def _read_all(names) -> dict:
    out = {}
    for t in names:
        try:
            out[t] = read(t)
        except (OSError, KeyError, ValueError, subprocess.SubprocessError):
            pass
    return out


class PriorStore:
    """logs/tweak_before.json: {tweak id: {target: value before}}, and under PENDING the tweaks that are not
    applied but left something changed: {tweak id: {target: [value before, value left behind]}}. Under STARTED
    the tweak whose script runs right now: {tweak id: {target: value before}} — found at the next start only
    when the app ended meanwhile or the result could not be written."""

    def __init__(self, path: Path):
        self._path = path
        self._lock = threading.Lock()
        self._data: dict | None = None

    def _load(self) -> dict:
        if self._data is None:
            data = safe_json.read(self._path, {}, strict=True)        # unreadable right now: raises, tried again
            data = data if isinstance(data, dict) else {}
            started = data.pop(STARTED, None)
            if isinstance(started, dict):
                for tweak_id, before in started.items():              # never finished: what it changed is pending
                    if isinstance(before, dict):
                        self._settle(data, tweak_id, before, _read_all(before))
                self._save(data)
            self._data = data
        return self._data

    def _save(self, data: dict) -> bool:
        return safe_json.write(self._path, data)

    def _settle(self, data: dict, tweak_id: str, before: dict, now: dict) -> bool:
        """A tweak that did not finish: what it did change until then is pending."""
        noted = data.get(tweak_id) or {}
        note = _whole(before, {t: v for t, v in before.items() if t in now and now[t] != v})
        entry = {t: e for t, e in (self._pending(data).get(tweak_id) or {}).items() if t not in now}
        entry.update({t: [v, now[t]] for t, v in note.items() if t in now and t not in noted})
        return self._set_pending(data, tweak_id, entry)

    def _end(self, data: dict, tweak_id: str) -> bool:
        """The script is done -> True when it was noted as started (the caller writes the file)."""
        started = dict(data.get(STARTED) or {})
        if started.pop(tweak_id, None) is None:
            return False
        data.pop(STARTED, None)
        if started:
            data[STARTED] = started
        return True

    def begin(self, tweak_id: str, before: dict, replaced=()) -> bool:
        """Right before the script runs: the values from before on disk. False: not possible — then
        nothing may be changed. replaced: as in remember()."""
        with self._lock:
            try:
                data = self._load()
            except safe_json.Unreadable:
                return False
            note = dict(before)
            for old in replaced:
                note.update(data.get(old) or {})
            if not note:
                return True                           # nothing it could put back
            data[STARTED] = {**(data.get(STARTED) or {}), tweak_id: note}
            if self._save(data):
                return True
            self._end(data, tweak_id)
            return False

    def cancel(self, tweak_id: str):
        """begin() without a script run after it."""
        with self._lock:
            try:
                data = self._load()
                if self._end(data, tweak_id):
                    self._save(data)
            except safe_json.Unreadable:
                pass

    def _pending(self, data: dict) -> dict:
        p = data.get(PENDING)
        return p if isinstance(p, dict) else {}

    def _set_pending(self, data: dict, tweak_id: str, entry: dict) -> bool:
        """-> True when something changed (the caller writes the file)."""
        p = dict(self._pending(data))
        if (p.get(tweak_id) or {}) == entry:
            return False
        p.pop(tweak_id, None)
        if entry:
            p[tweak_id] = entry
        data.pop(PENDING, None)
        if p:
            data[PENDING] = p
        return True

    def originals(self, tweak_id: str, before: dict) -> dict:
        """`before` with the real original where an earlier, failed apply of this tweak left its value:
        that value is not what the user had. Changed since then = the user's own choice, it counts."""
        with self._lock:
            try:
                left = self._pending(self._load()).get(tweak_id) or {}
            except safe_json.Unreadable:
                return before
        return {t: (left[t][0] if t in left and left[t][1] == v else v) for t, v in before.items()}

    def remember(self, tweak, before: dict, keep: bool = False, replaced=()):
        """After a successful apply: keep what it changed. keep: applied before (a drift) — what is noted
        already is the real original. replaced: either-or tweaks this one takes the place of — the plan
        from before the first of them is the one to go back to."""
        now = _read_all(before)
        note = _whole(before, {t: v for t, v in before.items() if t in now and now[t] != v})
        with self._lock:
            try:
                data = self._load()
                for old in [*replaced, *([tweak.id] if keep else [])]:
                    note.update(data.get(old) or {})
                changed = self._set_pending(data, tweak.id, {})
                changed = self._end(data, tweak.id) or changed
                if note != (data.get(tweak.id) or {}):
                    data.pop(tweak.id, None)
                    if note:
                        data[tweak.id] = note
                    changed = True
                if changed:
                    self._save(data)                  # not written: begin() left the values on disk
            except safe_json.Unreadable:
                pass

    def failed(self, tweak_id: str, before: dict):
        """After an apply that failed or timed out: what it did change until then is not forgotten."""
        now = _read_all(before)
        with self._lock:
            try:
                data = self._load()
                ended = self._end(data, tweak_id)
                if self._settle(data, tweak_id, before, now) or ended:
                    self._save(data)
            except safe_json.Unreadable:
                pass

    def shelve(self, tweak_id: str):
        """No longer tracked, but not reverted either (drift dialog: not re-applied): its values may
        still be there — the originals wait for the next apply."""
        with self._lock:
            try:
                noted = dict(self._load().get(tweak_id) or {})
            except safe_json.Unreadable:
                return
        if not noted:
            return
        now = _read_all(noted)
        with self._lock:
            data = self._load()
            data.pop(tweak_id, None)
            self._set_pending(data, tweak_id, {**(self._pending(data).get(tweak_id) or {}),
                                               **{t: [v, now[t]] for t, v in noted.items() if t in now and now[t] != v}})
            self._save(data)

    def forget(self, tweak_id: str):
        with self._lock:
            try:
                data = self._load()
                gone = data.pop(tweak_id, None) is not None
                if self._set_pending(data, tweak_id, {}) or gone:
                    self._save(data)
            except safe_json.Unreadable:
                pass

    def _saved(self, tweak_id: str) -> dict:
        """What revert puts back: the notes, and what an apply that never finished left pending."""
        data = self._load()
        return {**{t: e[0] for t, e in (self._pending(data).get(tweak_id) or {}).items()}, **(data.get(tweak_id) or {})}

    def noted(self, tweak_id: str) -> bool:
        with self._lock:
            try:
                return bool(self._saved(tweak_id))
            except safe_json.Unreadable:
                return False

    def restore(self, tweak_id: str) -> list[str]:
        """After the revert script: put the values from before back -> what did not work (then nothing
        is forgotten: the caller keeps the tweak, the next revert tries again)."""
        with self._lock:
            try:
                saved = self._saved(tweak_id)
            except safe_json.Unreadable as e:
                return [f"{self._path.name}: {e}"]
        failed = []
        for target, value in saved.items():
            try:
                if _read_all([target]).get(target, _NONE) != value:
                    write(target, value)
            except (OSError, KeyError, ValueError, TypeError, subprocess.SubprocessError) as e:
                failed.append(f"{target}: {e}")
        return failed
