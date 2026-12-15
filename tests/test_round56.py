"""Round 56: the NVIDIA check — do G-Sync, V-Sync and the frame rate limit in the driver fit the monitor?

  1. NVAPI structures have the sizes the driver expects; ids as in NVIDIA's public header
  2. the judgement: what is a hint, what is only an information, what would be changed
  3. apply: the values from before are noted first, read back in a new session, all or nothing
  4. undo: back to before, what the user changed since stays theirs
  5. dashboard line and the NVIDIA view in Diagnose (not on the CI: GOP_TEST_NO_UI)

The driver is a stand-in in memory: the real driver settings are never written.
"""
import ctypes as C
import os
import sys
import tempfile
import time
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path[:0] = [ROOT, HERE]
os.chdir(ROOT)

FAILS = []


def check(cond, label):
    print(("  ok   " if cond else "  FAIL ") + label, flush=True)
    if not cond:
        FAILS.append(label)


import core.i18n as I18N  # noqa: E402
I18N._save_lang = lambda lang: None
I18N._current_lang = "en"
from core import nv_driver as N, safe_json  # noqa: E402

safe_json._note = lambda text: None
safe_json.RETRY_WAITS = (0.01, 0.01)
TMP = Path(tempfile.mkdtemp(prefix="gop_r56_"))
N.STATE = TMP / "nvidia_before.json"


class FakeSession:
    def __init__(self, d):
        self.d = d

    def __enter__(self):
        self.d.sessions += 1
        if self.d.dead:
            raise N.NvError("load", -1)
        self.v = dict(self.d.saved)
        return self

    def __exit__(self, *_e):
        pass

    def get(self, sid):
        return self.v.get(sid)

    def set(self, sid, value):
        if sid in self.d.refuse:
            raise N.NvError("set", -137)
        self.v[sid] = value

    def reset(self, sid):
        self.v.pop(sid, None)

    def save(self):
        self.d.saves += 1
        self.d.noted_at_save.append(N._noted())
        self.d.saved = {k: v for k, v in self.v.items() if k not in self.d.forget}

    def programs(self, sids):
        self.d.walked += 1
        return list(self.d.progs)


class FakeDriver:
    """One driver: saved values, G-Sync of the monitor, and the ways it can refuse."""

    def __init__(self, saved=None, gsync=(True, True), progs=()):
        self.saved, self.g, self.progs = dict(saved or {}), gsync, list(progs)
        self.refuse, self.forget, self.dead = set(), set(), False
        self.sessions = self.saves = self.walked = 0
        self.noted_at_save = []

    def gsync(self, device):
        return self.g

    def session(self):
        return FakeSession(self)


def use(saved=None, **kw):
    N._forget()
    d = FakeDriver(saved, **kw)
    N._api = d
    return d


def levels(rep):
    return {ln.key: ln.level for ln in rep.lines}


def wanted(rep):
    return {c.sid: c.value for c in rep.changes}


DEV = r"\\.\DISPLAY1"
FIT = {N.FRL_FPS: 162, N.VSYNC: N.VSYNC_ON, N.TEAR: N.TEAR_STANDARD, N.PRERENDER: 1, N.VRR_MODE: 2}

print("1. NVAPI")
check(C.sizeof(N._Setting) == 12320 and N._v1(N._Setting) == 0x13020, "NVDRS_SETTING_V1: 12320 bytes, version 0x13020")
check(C.sizeof(N._Profile) == 4116, "NVDRS_PROFILE_V1: 4116 bytes")
check(C.sizeof(N._Vrr) == 24, "NV_GET_VRR_INFO_V1: 24 bytes")
check((N.FRL_FPS, N.VSYNC, N.PRERENDER, N.PSTATE, N.VRR_MODE, N.VRR_APP, N.TEAR)
      == (0x10835002, 0x00A879CF, 0x007BA09E, 0x1057EB71, 0x1194F158, 0x10A879CF, 0x005A375C), "setting ids as in NvApiDriverSettings.h")
src = Path("core/nv_driver.py").read_text(encoding="utf-8")
check('"System32", "nvapi64.dll"' in src, "the driver's file is loaded by its full path")

print("2. the judgement")
d = use(FIT)
r = N.check(DEV, 165)
check(r.ok and not r.hints and not r.changes and not r.can_undo, "everything fits: no hint, nothing to change")
check(d.saves == 0 and d.walked == 0, "reading saves nothing and doesn't walk the programs")
check(N.short(r)[0] == N.OK and "162 FPS" in N.short(r)[1] and "165 Hz" in N.short(r)[1], f"dashboard line: {N.short(r)[1]}")

use({})
r = N.check(DEV, 165)
check(levels(r) == {"gsync": "ok", "vsync": "hint", "limit": "hint", "latency": "info"}, f"driver defaults: {levels(r)}")
check(wanted(r) == {N.VSYNC: N.VSYNC_ON, N.FRL_FPS: 162, N.PRERENDER: 1}, "V-Sync on, limit 3 below the refresh rate, low latency on")
check(N.short(r)[0] == N.HINT and "don't fit" in N.short(r)[1], "... and the dashboard says so")

for have, hz, hint in ((162, 165, False), (163, 165, True), (200, 165, True), (120, 165, False), (141, 144, False),
                       (144, 144, True), (57, 60, False), (237, 240, False)):
    use(FIT | {N.FRL_FPS: have})
    r = N.check(DEV, hz)
    check((levels(r)["limit"] == "hint") == hint and (N.FRL_FPS in wanted(r)) == hint
          and (not hint or wanted(r)[N.FRL_FPS] == hz - 3), f"limit {have} at {hz} Hz: {'hint, ' + str(hz - 3) if hint else 'fine'}")
use(FIT | {N.FRL_FPS: 0x40000000 | 162})
check(N.limit_text(0x40000000 | 162) == "162 FPS" and not N.check(DEV, 165).hints, "only the low bits are the limit")

use(FIT | {N.TEAR: N.TEAR_ADAPTIVE})
r = N.check(DEV, 165)
check(levels(r)["vsync"] == "hint" and wanted(r) == {N.VSYNC: N.VSYNC_ON, N.TEAR: N.TEAR_STANDARD}, "adaptive V-Sync: both values are set")
use(FIT | {N.VSYNC: N.VSYNC_OFF})
check(wanted(N.check(DEV, 165)) == {N.VSYNC: N.VSYNC_ON}, "V-Sync off: only that one is changed")
use(FIT | {N.PRERENDER: 0})
r = N.check(DEV, 165)
check(not r.hints and wanted(r) == {N.PRERENDER: 1} and "Reflex" in [x.note for x in r.lines if x.key == "latency"][0],
      "low latency off is no warning, only offered, with what it is good for")
use(FIT | {N.PSTATE: 1})
r = N.check(DEV, 165)
check(levels(r)["power"] == "info" and not r.changes, "global maximum power: an information, never changed")
use(FIT)
check("power" not in levels(N.check(DEV, 165)), "... and without it there is no such line")

for g, state, key in (((True, False), "off", "hint"), ((False, False), "none", "info"), (None, "?", "info")):
    use({}, gsync=g)
    r = N.check(DEV, 165)
    check(r.ok and r.gsync == state and levels(r)["gsync"] == key and not r.changes, f"G-Sync {state}: nothing is offered")
    check(all(x.level != "hint" for x in r.lines if x.key != "gsync"), "... and V-Sync / limit are no hints then")
use({})
check(not N.check(DEV, 0).changes, "refresh rate unknown: nothing is offered")

d = use(FIT, progs=[("Editor", {N.FRL_FPS: 0, N.VSYNC: N.VSYNC_OFF}), ("Viewer", {N.PSTATE: 1, N.VRR_APP: 1})])
r = N.check(DEV, 165, programs=True)
check(r.programs == [("Editor", "limit off, V-Sync off"), ("Viewer", "G-Sync off, power: maximum")], f"programs with own values: {r.programs}")
d.dead = True
r = N.check(DEV, 165)
check(not r.ok and "(-1)" in r.error and N.short(r) == (N.INFO, r.error), "the driver doesn't answer: said, no crash")

print("3. setting")
d = use({N.VSYNC: N.VSYNC_OFF, N.PSTATE: 1})
r = N.check(DEV, 165)
ok, msg = N.apply(r.changes)
check(ok and d.saved == {N.VSYNC: N.VSYNC_ON, N.FRL_FPS: 162, N.PRERENDER: 1, N.PSTATE: 1}, f"set and kept ({msg})")
check(d.noted_at_save[0].get(N.VSYNC) == {"before": N.VSYNC_OFF, "set": N.VSYNC_ON}
      and d.noted_at_save[0].get(N.FRL_FPS) == {"before": None, "set": 162}, "the values from before were on disk BEFORE the driver saved")
r = N.check(DEV, 165)
check(not r.hints and not r.changes and r.can_undo, "the next check is clean and offers the way back")
r = N.check(DEV, 144)
check(wanted(r) == {N.FRL_FPS: 141}, "another refresh rate: the limit no longer fits")
N.apply(r.changes)
check(N._noted()[N.FRL_FPS] == {"before": None, "set": 141}, "set twice: the ORIGINAL stays noted, not our own value")

ok, msg = N.undo()
check(ok and d.saved == {N.VSYNC: N.VSYNC_OFF, N.PSTATE: 1}, f"undo: as before, unset values are unset again ({msg})")
check(not N.STATE.exists() and not N.check(DEV, 165).can_undo, "... and nothing is noted any more")
check(N.undo()[0] is False, "nothing to undo: said")

d = use({})
N.apply(N.check(DEV, 165).changes)
d.saved[N.FRL_FPS] = 100                                # the user sets an own limit afterwards
ok, msg = N.undo()
check(ok and d.saved == {N.FRL_FPS: 100} and "1 value" in msg, f"changed by the user since: stays ({msg})")

d = use({N.FRL_FPS: 200})
N.apply(N.check(DEV, 165).changes)
d.saved[N.FRL_FPS] = 170
r = N.check(DEV, 165)
N.apply(r.changes)
check(N._noted()[N.FRL_FPS]["before"] == 170, "set by the user in between: that is the value from before now")

for how in ("refuse", "forget"):
    d = use({N.VSYNC: N.VSYNC_OFF})
    ch = N.check(DEV, 165).changes
    getattr(d, how).add(N.FRL_FPS)
    ok, msg = N.apply(ch)
    check(not ok and d.saved == {N.VSYNC: N.VSYNC_OFF}, f"one value {'refused' if how == 'refuse' else 'silently lost'}: everything is as before ({msg})")
    check(N._noted() == {} and not N.STATE.exists(), "... and nothing stays noted")

d = use({})
ch = N.check(DEV, 165).changes
real = safe_json.write
safe_json.write = lambda *a, **k: False
try:
    ok, msg = N.apply(ch)
finally:
    safe_json.write = real
check(not ok and d.saves == 0 and d.saved == {}, f"can't note: the driver isn't touched ({msg})")
N.STATE.write_text("{broken", encoding="utf-8")
ok, msg = N.apply(ch)
check(not ok and d.saves == 0, f"the notes are broken: the driver isn't touched ({msg[:60]})")
for f in TMP.glob("nvidia_before*"):
    f.unlink()
d.dead = True
check(N.apply(ch)[0] is False and not N.STATE.exists(), "the driver is gone: nothing noted, nothing changed")
d.dead = False
check(N.apply([])[0] is False, "nothing to change: said")

d = use({})
N.apply(N.check(DEV, 165).changes)
d.dead = True
ok, msg = N.undo()
check(not ok and N._noted(), "undo without the driver: the values stay noted")
d.dead = False
check(N.undo()[0] and d.saved == {}, "... and the next try brings them back")
N.STATE.write_text('{"settings": {"zz": 1, "0x10835002": {"before": null}, "0x00a879cf": {"before": 1, "set": 2}}}', encoding="utf-8")
check(N._noted() == {N.VSYNC: {"before": 1, "set": 2}}, "broken entries of the notes are left out")

real_api, N._api = N.Api, None
try:
    def gone():
        raise N.NvError("nvapi64.dll")
    N.Api = gone
    check(N.available() is False and N.check(DEV, 165).ok is False, "no NVIDIA driver: not available, no exception")
finally:
    N.Api = real_api

N.STATE, keep = None, N.STATE
d = use({})
ch = N.check(DEV, 165).changes
check(N.apply(ch)[0] is False and d.saves == 0 and N.undo()[0] is False, "not the running app (no place for the notes): nothing is changed")
N.STATE = keep
main = Path("GameOptimizerPro.py").read_text(encoding="utf-8")
check("nv_driver.STATE = " in main and "nvidia_before.json" in main, "the app sets that place when it starts")

print("texts in both languages")
use({}, gsync=(True, True))
en = [(x.label, x.value, x.note) for x in N.check(DEV, 165).lines]
I18N._current_lang = "de"
de = [(x.label, x.value, x.note) for x in N.check(DEV, 165).lines]
I18N._current_lang = "en"
check(len(en) == len(de) and all(a[2] != b[2] for a, b in zip(en, de) if a[2]), "every note exists in both languages")
check("No FPS gain" in src, "no FPS gain is promised")

if os.environ.get("GOP_TEST_NO_UI"):
    print("  (no window here: the UI part is skipped)")
else:
    print("5. dashboard and Diagnose")
    import tkinter as tk
    from tkinter import messagebox
    import customtkinter as ctk
    from core import display_info as DI, optimization_score as OS
    from core.hardware import HardwareInfo
    ASKED, ANSWER = [], [True]
    messagebox.askyesno = lambda t, m, **k: (ASKED.append((t, m)), ANSWER[0])[1]
    messagebox.showinfo = lambda t, m, **k: ASKED.append((t, m))
    ERR = []
    tk.Tk.report_callback_exception = lambda self, e, v, tb: ERR.append(repr(v))
    DI.displays = lambda: [DI.DisplayState(DEV, "Monitor", True, 2560, 1440, 165, 165)]

    class Score:
        active, checkable, unknown, score = 70, 80, 0, 88
    OS.compute_score = lambda hw, verifier=None: Score()

    root = ctk.CTk()
    root.attributes("-alpha", 0.0)
    root.geometry("1200x900")
    from ui.tab_dashboard import DashboardTab
    from ui.tab_diagnose import DiagnoseTab

    class NoMon:
        def read(self):
            raise RuntimeError("no gpu in test")

    OPENED, out = [], {}

    def steps():
        d = use({})
        dash = DashboardTab(root, HardwareInfo(), NoMon(), open_nv=lambda: OPENED.append(1))
        dash.pack(fill="both", expand=True)
        yield lambda: hasattr(dash, "lbl_nv")
        text = dash.lbl_nv.cget("text")
        check("don't fit" in text and "165 Hz" in text, f"dashboard: the line is there ({text})")
        btn = [w for w in dash._nv_row.winfo_children()[0].winfo_children() if isinstance(w, ctk.CTkButton)]
        btn[0].invoke()
        check(OPENED == [1], "'Details' leads to Diagnose")
        d.saved = dict(FIT)
        old = dash.lbl_nv
        dash._refresh_monitors()
        yield lambda: dash.lbl_nv is not old
        check("fits" in dash.lbl_nv.cget("text") and len(dash._nv_row.winfo_children()) == 1, "check again: one line, up to date")
        check(d.saves == 0, "the dashboard only reads")
        dash._running = False
        dash.pack_forget()

        busy = [False]
        d = use({N.VSYNC: N.VSYNC_OFF}, progs=[("Editor", {N.FRL_FPS: 0})])
        diag = DiagnoseTab(root, busy=lambda: busy[0])
        diag.pack(fill="both", expand=True)
        check(list(diag._view_keys.values()) == ["health", "remn", "irq", "nv"] and d.sessions == 0, "Diagnose: an NVIDIA view, read only when it is opened")
        diag.show_nvidia()
        log = diag.nv_log.txt
        yield lambda: "Editor" in log.get("1.0", "end") and diag._nv_rep is not None
        check(len(diag._nv_rows.winfo_children()) == 4 and "2 hints" in diag.lbl_nv.cget("text"), f"four lines, two hints ({diag.lbl_nv.cget('text')})")
        check(diag.btn_nv_set.cget("state") == "normal" and diag.btn_nv_undo.cget("state") == "disabled", "'Set to fit' on, 'Put back' off")
        busy[0] = True
        diag._nv_set()
        check(d.saves == 0 and "GPU test" in ASKED[-1][1], "a GPU test is running: refused")
        busy[0], ANSWER[0] = False, False
        diag._nv_set()
        check(d.saves == 0 and "162 FPS" in ASKED[-1][1] and "V-Sync" in ASKED[-1][1], "the question names every change; 'No' changes nothing")
        ANSWER[0] = True
        diag._nv_set()
        yield lambda: "Set and read back" in log.get("1.0", "end") and diag.btn_nv_undo.cget("state") == "normal"
        check(d.saved[N.FRL_FPS] == 162 and diag.lbl_nv.cget("text").startswith("✓"), "set: the view shows it fits")
        check(diag.btn_nv_set.cget("state") == "disabled", "... and nothing is left to set")
        diag._nv_undo()
        yield lambda: "from before are back" in log.get("1.0", "end") and diag.btn_nv_set.cget("state") == "normal"
        check(d.saved == {N.VSYNC: N.VSYNC_OFF} and diag.btn_nv_undo.cget("state") == "disabled", "'Put back': as before")
        diag.destroy()

        # "Revert all" brings the driver's values back too
        from core.tweak_runner import TweakRunner
        from ui.tab_optimizer import OptimizerTab
        from core import game_profiles as GP
        GP.list_profiles = lambda *a, **k: []
        OptimizerTab._live_verify = lambda self, *a, **k: None
        d = use({N.VSYNC: N.VSYNC_OFF})
        N.apply(N.check(DEV, 165).changes)
        opt = OptimizerTab(root, TweakRunner(log_dir=str(TMP)), HardwareInfo(), profiles_dir=str(TMP / "p"), logs_dir=str(TMP))
        opt._backup_before = lambda *a, **k: None
        ANSWER[0] = False
        opt._revert_all()
        check("3 NVIDIA driver setting(s)" in ASKED[-1][1] and N.changed() == 3, "'Revert all' names the driver's values; 'No' keeps them")
        ANSWER[0] = True
        opt._revert_all()
        yield lambda: N.changed() == 0
        check(d.saved == {N.VSYNC: N.VSYNC_OFF}, "... 'Yes' puts them back")
        opt.destroy()

        N._api = None
        N.Api = gone
        diag = DiagnoseTab(root)
        check("nv" not in diag._view_keys.values(), "no NVIDIA driver: no view")
        diag.show_nvidia()
        diag.destroy()
        dash2 = DashboardTab(root, HardwareInfo(), NoMon())
        t0 = time.time()
        yield lambda: time.time() - t0 > 1.6
        check(not dash2._nv_row.winfo_children(), "... and no line in the dashboard")
        dash2._running = False
        out["done"] = True

    gen = steps()
    state = {"cond": None, "until": 0.0}

    def drive():
        try:
            if state["cond"] is None or state["cond"]():
                state["cond"], state["until"] = next(gen), time.time() + 8
            elif time.time() > state["until"]:
                check(False, "waited too long")
                state["cond"] = next(gen)
            root.after(40, drive)
        except StopIteration:
            root.quit()
        except Exception as e:
            check(False, f"UI part ended early: {e!r}")
            root.quit()

    root.after(50, drive)
    root.mainloop()
    check(out.get("done") is True and not ERR, f"no error in a handler ({ERR})")
    N.Api = real_api

import shutil  # noqa: E402
shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{len(FAILS)} failure(s)")
for f in FAILS:
    print("  -", f)
sys.stdout.flush()
os._exit(1 if FAILS else 0)
