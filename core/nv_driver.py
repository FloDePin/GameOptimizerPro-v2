"""
GameOptimizerPro — NVIDIA driver settings: do G-Sync, V-Sync and the frame rate limit fit the monitor?

The same values as in the NVIDIA app (Graphics → Global settings), read and written through NVAPI, NVIDIA's
public interface (github.com/NVIDIA/nvapi, MIT licence: names, ids and structures are taken from there).
Nothing in a game's process, no driver file, no registry value that is only guessed.

What is checked and why (measured by Blur Busters, "G-SYNC 101"; NVIDIA describes the same combination):
  * G-Sync only works below the monitor's refresh rate. Without a limit a fast game runs out of that range:
    tearing, or the delay of plain V-Sync. A limit at least 3 FPS below the refresh rate keeps it inside.
  * V-Sync "On" in the DRIVER belongs to G-Sync (it catches single late frames); V-Sync in the game stays off.
  * Low latency mode "On" keeps one frame in the queue. It only helps where the graphics card is the limit
    and the game has no Reflex — so it is an information, never a warning.
No FPS gain is promised: it is about a picture without tearing and about delay.

apply()   notes the values from before in logs/nvidia_before.json FIRST, writes, reads them back in a new
          session and puts everything back when one of them didn't arrive
undo()    puts the noted values back — except one the user changed since: that stays theirs
"""

from __future__ import annotations

import ctypes as C
import os
import threading
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional

from core import safe_json
from core.i18n import tr as _tr

STATE: Optional[Path] = None      # logs/nvidia_before.json, set when the app starts; without it nothing is changed

# NvApiDriverSettings.h
FRL_FPS = 0x10835002            # "Max frame rate": 0 = off, otherwise the limit
FRL_MASK = 0x3FF
VSYNC = 0x00A879CF
VSYNC_APP, VSYNC_OFF, VSYNC_ON, VSYNC_FAST = 0x60925292, 0x08416747, 0x47814940, 0x18888888
TEAR = 0x005A375C               # together with V-Sync on: "Adaptive"
TEAR_STANDARD, TEAR_ADAPTIVE = 0x96861077, 0x99941284
PRERENDER = 0x007BA09E          # 1 = low latency mode on
PSTATE = 0x1057EB71
PSTATE_MAX = 1
VRR_MODE = 0x1194F158           # 0 off, 1 full screen, 2 full screen and windowed
VRR_APP = 0x10A879CF            # per program: 0 = G-Sync allowed, anything else switches it off there

BELOW_HZ = 3                    # the smallest distance to the refresh rate that was measured to be enough

OK, HINT, INFO = "ok", "hint", "info"

_lock = threading.RLock()


class NvError(Exception):
    def __init__(self, what: str, code: int = 0):
        super().__init__(f"{what} ({code})" if code else what)
        self.code = code


# ── NVAPI ─────────────────────────────────────────────────────────────────────

_U32, _PTR = C.c_uint32, C.c_void_p
_WSTR = C.c_uint16 * 2048
NOT_FOUND = -160                # NVAPI_SETTING_NOT_FOUND


class _Setting(C.Structure):    # NVDRS_SETTING_V1
    _fields_ = [("version", _U32), ("name", _WSTR), ("id", _U32), ("type", _U32), ("location", _U32),
                ("predefined", _U32), ("predefined_valid", _U32),
                ("predefined_value", C.c_uint8 * 4100), ("value", C.c_uint8 * 4100)]


class _Profile(C.Structure):    # NVDRS_PROFILE_V1
    _fields_ = [("version", _U32), ("name", _WSTR), ("gpus", _U32), ("predefined", _U32),
                ("apps", _U32), ("settings", _U32)]


class _Vrr(C.Structure):        # NV_GET_VRR_INFO_V1
    _fields_ = [("version", _U32), ("flags", _U32), ("reserved", _U32 * 4)]


def _v1(struct) -> int:
    return C.sizeof(struct) | (1 << 16)


def _text(chars) -> str:
    return bytes(chars).decode("utf-16-le", "replace").split("\0")[0]


class Api:
    """The few NVAPI calls this needs. Raises NvError when the driver is not there or refuses."""

    _IDS = {"init": (0x0150E828,), "display_id": (0xAE457190, C.c_char_p, C.POINTER(_U32)),
            "vrr": (0xDF8FDA57, _U32, C.POINTER(_Vrr)),
            "create": (0x0694D52E, C.POINTER(_PTR)), "destroy": (0xDAD9CFF8, _PTR), "load": (0x375DBD6B, _PTR),
            "save": (0xFCBC7E14, _PTR), "global": (0x617BFF9F, _PTR, C.POINTER(_PTR)),
            "get": (0x73BF8338, _PTR, _PTR, _U32, C.POINTER(_Setting)),
            "set": (0x577DD202, _PTR, _PTR, C.POINTER(_Setting)), "delete": (0xE4A26362, _PTR, _PTR, _U32),
            "enum": (0xBC371EE0, _PTR, _U32, C.POINTER(_PTR)),
            "info": (0x61CD6FD6, _PTR, _PTR, C.POINTER(_Profile))}

    def __init__(self):
        if os.name != "nt" or C.sizeof(_PTR) != 8:
            raise NvError("no NVAPI here")
        # the driver's own file by its full path: never one that lies next to the app
        dll = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "nvapi64.dll")
        try:
            lib = C.WinDLL(dll)
            query = lib.nvapi_QueryInterface
        except (OSError, AttributeError) as e:
            raise NvError(f"nvapi64.dll: {e}") from None
        query.restype, query.argtypes = _PTR, [_U32]
        self._lib, self._fn = lib, {}
        for name, (ident, *args) in self._IDS.items():
            at = query(ident)
            if at:
                self._fn[name] = C.CFUNCTYPE(C.c_int, *args)(at)
        self.call("init")

    def call(self, name: str, *args, allow=()) -> int:
        fn = self._fn.get(name)
        if fn is None:
            raise NvError(f"{name}: not in this driver")
        r = fn(*args)
        if r != 0 and r not in allow:
            raise NvError(name, r)
        return r

    def gsync(self, device: str) -> Optional[tuple]:
        """(the monitor can, it is switched on) — None when the driver doesn't say (older than 525)."""
        try:
            ident = _U32(0)
            self.call("display_id", device.encode("ascii", "ignore"), C.byref(ident))
            v = _Vrr(version=_v1(_Vrr))
            self.call("vrr", ident, C.byref(v))
        except NvError:
            return None
        return bool(v.flags & 2), bool(v.flags & 16)        # bIsVRRPossible, bIsDisplayInVRRMode

    def session(self) -> "Session":
        return Session(self)


class Session:
    """One look into the driver's settings. Nothing is kept unless save() is called."""

    def __init__(self, api: Api):
        self.api, self.h = api, _PTR()

    def __enter__(self):
        self.api.call("create", C.byref(self.h))
        try:
            self.api.call("load", self.h)
            self.glob = _PTR()
            self.api.call("global", self.h, C.byref(self.glob))
        except NvError:
            self.__exit__()
            raise
        self._s = _Setting()
        return self

    def __exit__(self, *_exc):
        if self.h:
            self.api.call("destroy", self.h, allow=range(-1000, 0))
            self.h = _PTR()

    def _read(self, profile, sid: int) -> Optional[tuple]:
        s = self._s
        s.version = _v1(_Setting)
        if self.api.call("get", self.h, profile, sid, C.byref(s), allow=(NOT_FOUND,)) == NOT_FOUND:
            return None
        if s.location != 0:                                 # comes from another profile or the default
            return None
        return int.from_bytes(bytes(s.value[:4]), "little"), not s.predefined

    def get(self, sid: int) -> Optional[int]:
        """The global value somebody set — None: the driver's default is in charge."""
        got = self._read(self.glob, sid)
        return got[0] if got and got[1] else None

    def set(self, sid: int, value: int):
        s = _Setting(version=_v1(_Setting), id=sid, type=0, location=0)
        s.value[:4] = list(int(value).to_bytes(4, "little"))
        self.api.call("set", self.h, self.glob, C.byref(s))

    def reset(self, sid: int):
        self.api.call("delete", self.h, self.glob, sid, allow=(NOT_FOUND,))

    def save(self):
        self.api.call("save", self.h)

    def programs(self, sids) -> list:
        """[(profile name, {id: value})] of every program profile with values the user set."""
        out, n, p = [], 0, _PTR()
        base = self._name(self.glob)
        while self.api.call("enum", self.h, n, C.byref(p), allow=range(-1000, 0)) == 0:
            n += 1
            own = {}
            for sid in sids:
                got = self._read(p, sid)
                if got and got[1]:
                    own[sid] = got[0]
            if own:
                name = self._name(p)
                if name != base:
                    out.append((name, own))
            if n > 50000:                                   # safety net
                break
        return sorted(out, key=lambda x: x[0].lower())

    def _name(self, profile) -> str:
        i = _Profile(version=_v1(_Profile))
        self.api.call("info", self.h, profile, C.byref(i))
        return _text(i.name)


_api: Optional[Api] = None


def api() -> Api:
    """The driver's interface, opened once. Raises NvError without an NVIDIA driver."""
    global _api
    with _lock:
        if _api is None:
            _api = Api()
        return _api


def available() -> bool:
    try:
        api()
        return True
    except NvError:
        return False


# ── The check ─────────────────────────────────────────────────────────────────

@dataclass
class Line:
    key: str
    level: str
    label: str
    value: str
    note: str = ""


@dataclass
class Change:
    sid: int
    value: int
    text: str                   # "Max frame rate: off → 162 FPS"


@dataclass
class Report:
    ok: bool = False
    error: str = ""
    hz: int = 0
    gsync: str = ""             # "on" | "off" | "none" | "?"
    lines: list = field(default_factory=list)
    changes: list = field(default_factory=list)
    programs: list = field(default_factory=list)
    can_undo: bool = False

    @property
    def hints(self) -> list:
        return [ln for ln in self.lines if ln.level == HINT]


def _on_off(on: bool) -> str:
    return _tr("an", "on") if on else _tr("aus", "off")


def limit_text(v: Optional[int]) -> str:
    n = (v or 0) & FRL_MASK
    return f"{n} FPS" if n else _tr("aus", "off")


def vsync_text(v: Optional[int], tear: Optional[int] = None) -> str:
    if v == VSYNC_ON:
        return _tr("adaptiv", "adaptive") if tear == TEAR_ADAPTIVE else _on_off(True)
    return {VSYNC_OFF: _on_off(False), VSYNC_FAST: _tr("schnell", "fast"), None: _tr("wie im Spiel", "as set in the game"),
            VSYNC_APP: _tr("wie im Spiel", "as set in the game")}.get(v, _tr("halbe Bildwiederholrate", "half refresh rate"))


def check(device: str, hz: int, programs: bool = False) -> Report:
    """The report for the main monitor (device like \\\\.\\DISPLAY1, running at hz). Read-only."""
    rep = Report(hz=hz)
    try:
        a = api()
        g = a.gsync(device)
        with _lock, a.session() as s:
            val = {sid: s.get(sid) for sid in (FRL_FPS, VSYNC, TEAR, PRERENDER, PSTATE, VRR_MODE)}
            if programs:
                rep.programs = [(name, program_text(own)) for name, own in
                                s.programs((FRL_FPS, VSYNC, PRERENDER, PSTATE, VRR_APP))]
    except NvError as e:
        rep.error = _tr(f"Der NVIDIA-Treiber gibt seine Einstellungen nicht her: {e}",
                        f"The NVIDIA driver doesn't hand out its settings: {e}")
        return rep
    rep.gsync = "?" if g is None else "none" if not g[0] else "on" if g[1] else "off"
    rep.can_undo = bool(_noted())
    _judge(rep, val)
    rep.ok = True
    return rep


def _judge(rep: Report, val: dict):
    hz, on = rep.hz, rep.gsync == "on" and rep.hz > BELOW_HZ
    limit, want = (val[FRL_FPS] or 0) & FRL_MASK, hz - BELOW_HZ
    add = rep.lines.append

    # G-Sync
    if rep.gsync == "on":
        where = _tr("Vollbild und Fenster", "full screen and windowed") if val[VRR_MODE] == 2 else _tr("Vollbild", "full screen")
        add(Line("gsync", OK, "G-Sync", f"{_on_off(True)} ({where})"))
    elif rep.gsync == "off":
        add(Line("gsync", HINT, "G-Sync", _on_off(False), _tr(
            "Der Monitor kann G-Sync, es ist aber nicht eingeschaltet: NVIDIA App → System → G-SYNC. Danach hier neu prüfen.",
            "The monitor can do G-Sync, but it isn't switched on: NVIDIA app → System → G-SYNC. Then check again here.")))
    elif rep.gsync == "none":
        add(Line("gsync", INFO, "G-Sync", _tr("kann dieser Monitor nicht", "this monitor can't"), _tr(
            "Ohne G-Sync sind V-Sync und FPS-Limit Geschmackssache: hier gibt es nichts passend einzustellen.",
            "Without G-Sync, V-Sync and a frame rate limit are a matter of taste: nothing to set up here.")))
    else:
        add(Line("gsync", INFO, "G-Sync", _tr("unbekannt", "unknown"), _tr(
            "Der Treiber verrät es hier nicht: Der Hauptmonitor hängt an einer anderen Grafik, oder der Treiber ist "
            "älter als Version 525.",
            "The driver doesn't tell here: the main monitor is connected to another graphics chip, or the driver is "
            "older than version 525.")))

    # V-Sync in the driver
    v, tear = val[VSYNC], val[TEAR]
    text = vsync_text(v, tear)
    label = _tr("V-Sync im Treiber", "V-Sync in the driver")
    if on and not (v == VSYNC_ON and tear != TEAR_ADAPTIVE):
        add(Line("vsync", HINT, label, text, _tr(
            "Mit G-Sync gehört V-Sync im Treiber auf „an“ und im Spiel auf „aus“: so reißt auch bei einzelnen "
            "verspäteten Bildern nichts.",
            "With G-Sync, V-Sync belongs on \"on\" in the driver and \"off\" in the game: then not even a single "
            "late frame tears.")))
        rep.changes.append(Change(VSYNC, VSYNC_ON, f"{label}: {text} → {_on_off(True)}"))
        if tear == TEAR_ADAPTIVE:
            rep.changes.append(Change(TEAR, TEAR_STANDARD, _tr("V-Sync adaptiv: aus", "Adaptive V-Sync: off")))
    else:
        add(Line("vsync", OK if on else INFO, label, text))

    # The limit
    label = _tr("FPS-Limit im Treiber", "Frame rate limit in the driver")
    if on and not limit:
        add(Line("limit", HINT, label, limit_text(0), _tr(
            f"Über {hz} FPS verlässt ein Spiel den Bereich von G-Sync: Bildrisse oder die Verzögerung von V-Sync. "
            f"Passend sind {want} FPS. Spiele mit Reflex begrenzen sich selbst.",
            f"Above {hz} FPS a game leaves G-Sync's range: tearing, or V-Sync's delay. {want} FPS fit. "
            "Games with Reflex limit themselves.")))
    elif on and limit > want:
        add(Line("limit", HINT, label, limit_text(limit), _tr(
            f"Zu nah an (oder über) {hz} Hz: G-Sync braucht mindestens {BELOW_HZ} FPS Abstand, also höchstens {want} FPS.",
            f"Too close to (or above) {hz} Hz: G-Sync needs a distance of at least {BELOW_HZ} FPS, so {want} FPS at most.")))
    else:
        add(Line("limit", OK if on else INFO, label, limit_text(limit)))
    if on and (not limit or limit > want):
        rep.changes.append(Change(FRL_FPS, want, f"{label}: {limit_text(limit)} → {limit_text(want)}"))

    # Low latency mode: worth knowing, never a warning
    label = _tr("Niedrige Latenz", "Low latency mode")
    low = val[PRERENDER] == 1
    add(Line("latency", OK if low and on else INFO, label, _on_off(low), "" if low else _tr(
        "Hilft nur, wenn die Grafikkarte bremst und das Spiel kein Reflex hat.",
        "Only helps where the graphics card is the limit and the game has no Reflex.")))
    if on and not low:
        rep.changes.append(Change(PRERENDER, 1, f"{label}: {_on_off(False)} → {_on_off(True)}"))

    # Power management: global "maximum" costs power on the desktop
    if val[PSTATE] == PSTATE_MAX:
        add(Line("power", INFO, _tr("Energiemodus (global)", "Power management (global)"),
                 _tr("maximale Leistung", "maximum performance"), _tr(
            "Hält den Takt auch auf dem Desktop hoch und kostet dort Strom. Wer sparen will: global auf „Normal“ und "
            "Maximum nur in den Profilen der Spiele.",
            "Keeps the clock high on the desktop too and costs power there. To save: \"Normal\" globally and maximum "
            "only in the games' profiles.")))


def program_text(own: dict) -> str:
    """What a program's own profile sets, in words."""
    out = []
    if FRL_FPS in own:
        out.append(_tr("FPS-Limit ", "limit ") + limit_text(own[FRL_FPS]))
    if VSYNC in own:
        out.append("V-Sync " + vsync_text(own[VSYNC]))
    if PRERENDER in own:
        out.append(_tr("niedrige Latenz ", "low latency ") + _on_off(own[PRERENDER] == 1))
    if VRR_APP in own:
        out.append("G-Sync " + _on_off(own[VRR_APP] == 0))
    if PSTATE in own:
        out.append(_tr("Energie: ", "power: ") + (_tr("Maximum", "maximum") if own[PSTATE] == PSTATE_MAX else "normal"))
    return ", ".join(out)


def short(rep: Report) -> tuple:
    """(level, one line) for the dashboard."""
    if not rep.ok:
        return INFO, rep.error
    by = {ln.key: ln for ln in rep.lines}
    if rep.gsync != "on":
        return by["gsync"].level, f"G-Sync: {by['gsync'].value}"
    text = (f"G-Sync {_on_off(True)} · V-Sync {by['vsync'].value} · "
            + _tr("Limit ", "limit ") + by["limit"].value + _tr(f" bei {rep.hz} Hz", f" at {rep.hz} Hz"))
    if rep.hints:
        return HINT, text + _tr(" — passt nicht zusammen", " — don't fit together")
    return OK, text + _tr(" — passt", " — fits")


# ── Setting and putting back ──────────────────────────────────────────────────

def _noted(strict: bool = False) -> dict:
    """{id: {"before": value or None, "set": value}} — what the app changed and what was there."""
    data = safe_json.read(STATE, {}, strict=strict) if STATE else {}
    raw = data.get("settings") if isinstance(data, dict) else None
    out = {}
    for k, e in (raw.items() if isinstance(raw, dict) else ()):
        try:
            b = e["before"]
            out[int(k, 16)] = {"before": None if b is None else int(b), "set": int(e["set"])}
        except (ValueError, TypeError, KeyError):
            continue
    return out


def changed() -> int:
    """How many driver values the app changed and can put back."""
    return len(_noted())


def _note(entries: dict) -> bool:
    return STATE is not None and safe_json.write(STATE, {"when": f"{datetime.now():%Y-%m-%d %H:%M}",
                                   "settings": {f"{k:#010x}": v for k, v in entries.items()}})


def _forget():
    if STATE is None:
        return
    for p in (STATE, STATE.with_name(STATE.name + ".bak")):
        try:
            p.unlink()
        except FileNotFoundError:
            pass
        except OSError:
            _note({})


def _write(values: dict):
    """{id: value or None} into the driver, then read back in a new session. Raises NvError."""
    a = api()
    with a.session() as s:
        for sid, v in values.items():
            if v is None:
                s.reset(sid)
            else:
                s.set(sid, v)
        s.save()
    with a.session() as s:
        missing = [f"{sid:#010x}" for sid, v in values.items() if s.get(sid) != v]
    if missing:
        raise NvError(_tr("nicht übernommen: ", "not taken over: ") + ", ".join(missing))


def apply(changes: list) -> tuple:
    """Set the changes of a report. (ok, message) — with ok=False everything is as it was before."""
    if not changes:
        return False, _tr("Nichts zu ändern.", "Nothing to change.")
    with _lock:
        try:
            entries = _noted(strict=True)
        except safe_json.Unreadable as e:
            return False, _tr(f"Nichts geändert: Die gemerkten Werte von vorher sind nicht lesbar ({e}).",
                              f"Nothing changed: the noted values from before can't be read ({e}).")
        try:
            with api().session() as s:
                now = {c.sid: s.get(c.sid) for c in changes}
        except NvError as e:
            return False, _tr(f"Nichts geändert: Der Treiber antwortet nicht ({e}).", f"Nothing changed: the driver doesn't answer ({e}).")
        old = {k: dict(v) for k, v in entries.items()}
        for c in changes:
            e = entries.get(c.sid)
            ours = e is not None and now[c.sid] == e["set"]     # set by the app earlier: the original stays noted
            entries[c.sid] = {"before": e["before"] if ours else now[c.sid], "set": c.value}
        if not _note(entries):
            return False, _tr("Nichts geändert: Die Werte von vorher ließen sich nicht merken.",
                              "Nothing changed: the values from before could not be noted.")
        try:
            _write({c.sid: c.value for c in changes})
        except NvError as e:
            try:
                _write(now)
            except NvError as e2:
                return False, _tr(f"Der Treiber hat abgelehnt ({e}) und die Werte von vorher nicht sicher zurückgenommen ({e2}). "
                                  "Sie sind gemerkt: „Zurücksetzen“ versucht es noch einmal.",
                                  f"The driver refused ({e}) and may not have taken the values from before back ({e2}). "
                                  "They are noted: \"Put back\" tries again.")
            if old:
                _note(old)
            else:
                _forget()
            return False, _tr(f"Der Treiber hat abgelehnt ({e}) — alles ist wie vorher.", f"The driver refused ({e}) — everything is as before.")
    return True, _tr("✓ Eingestellt und zurückgelesen. Gilt für Spiele, die ab jetzt starten.",
                     "✓ Set and read back. Counts for games started from now on.")


def undo() -> tuple:
    """Put the values from before back. (ok, message)"""
    with _lock:
        try:
            entries = _noted(strict=True)
        except safe_json.Unreadable as e:
            return False, _tr(f"Nichts geändert: Die gemerkten Werte sind nicht lesbar ({e}).", f"Nothing changed: the noted values can't be read ({e}).")
        if not entries:
            return False, _tr("Hier hat die App nichts geändert.", "The app changed nothing here.")
        try:
            with api().session() as s:
                now = {sid: s.get(sid) for sid in entries}
            back = {sid: e["before"] for sid, e in entries.items() if now[sid] == e["set"]}
            if back:
                _write(back)
        except NvError as e:
            return False, _tr(f"Nicht zurückgesetzt ({e}). Die Werte von vorher bleiben gemerkt.", f"Not put back ({e}). The values from before stay noted.")
        yours = sum(1 for sid, e in entries.items() if now[sid] not in (e["set"], e["before"]))
        _forget()
    msg = _tr("✓ Die Werte von vorher sind wieder da.", "✓ The values from before are back.") if back else _tr(
        "Es war nichts mehr zurückzusetzen.", "There was nothing left to put back.")
    if yours:
        msg += _tr(f" {yours} seither von dir geänderte(r) Wert(e) blieb(en) unberührt.", f" {yours} value(s) you changed since were left alone.")
    return True, msg
