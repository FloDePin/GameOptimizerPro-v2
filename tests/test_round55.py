"""Round 55: the way back is safe BEFORE a tweak changes anything, a refused removal is told, the autostart
runs without administrator rights unless the user decides otherwise.

  1. originals and the list of applied tweaks on disk first; can't they be read or written: nothing is changed
  2. the app ends while a tweak script runs: the tweak is known at the next start and reverts to the original
  3. game profiles: Windows refuses -> the profile stays and the reason is shown
  4. autostart: normal rights by default, admin rights never where other accounts may change the files
  5. an administrator's start takes the place of the running app without admin rights
  6. the SysMain tweak is in no preset

No window. Writes only under HKCU\\Software\\GameOptimizerPro-Test55 and a temp folder; no scheduled task.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import types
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


if os.name != "nt":
    print("  (Windows only: skipped)")
    sys.exit(2)

import winreg  # noqa: E402

import core.i18n as I18N  # noqa: E402
I18N._save_lang = lambda lang: None
I18N._current_lang = "de"
from core import game_profiles as GP, path_safety as PS, safe_json, startup_loader as SL  # noqa: E402
from core import tweak_presets as TP, tweak_prior as PR, tweak_runner as TR, tweaks as T  # noqa: E402

safe_json._note = lambda text: None                  # not into the app's error log
safe_json.RETRY_WAITS = (0.02, 0.02)
TMP = Path(tempfile.mkdtemp(prefix="gop_r55_"))
HKCU = winreg.HKEY_CURRENT_USER
TEST = r"Software\GameOptimizerPro-Test55"


def wipe(p=TEST):
    try:
        with winreg.OpenKey(HKCU, p) as k:
            subs = [winreg.EnumKey(k, i) for i in range(winreg.QueryInfoKey(k)[0])]
    except OSError:
        return
    for s in subs:
        wipe(p + "\\" + s)
    winreg.DeleteKey(HKCU, p)


def setv(name, val):
    with winreg.CreateKeyEx(HKCU, TEST) as k:
        winreg.SetValueEx(k, name, 0, winreg.REG_DWORD, val)


def getv(name):
    try:
        with winreg.OpenKey(HKCU, TEST) as k:
            return winreg.QueryValueEx(k, name)[0]
    except FileNotFoundError:
        return None


def disk(run, name):
    f = run / name
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


class Held:
    """Another program holds the file open: it can't be replaced (what a scanner or a backup does)."""
    def __init__(self, path):
        self.path = path

    def __enter__(self):
        if not self.path.exists():
            self.path.write_text("{}", encoding="utf-8")
        self.f = open(self.path, encoding="utf-8")

    def __exit__(self, *_a):
        self.f.close()


class Ended(BaseException):
    """The app is gone in the middle of it."""


K = f'"HKCU\\{TEST}"'
V = f"reg|HKCU\\{TEST}|V"
TW = T.Tweak(id="t55", name="t55", desc="", category="Windows", group="x",
             ps_command=f"reg add {K} /v V /t REG_DWORD /d 1 /f", revert_cmd=f"reg add {K} /v V /t REG_DWORD /d 0 /f")
get0, run_ps, read0 = TR.get_by_id, TR.TweakRunner._run_ps, PR.read
TR.get_by_id = lambda i: TW if i == "t55" else get0(i)
wipe()
try:
    # ── 1. first on disk, then the change ────────────────────────────────────
    print("the original is on disk before anything changes")
    run = TMP / "a"
    R = TR.TweakRunner(str(run))
    setv("V", 7)
    seen = {}

    def watch(cmd, timeout=60):
        seen.update(prior=disk(run, "tweak_before.json"), applied=disk(run, "applied_tweaks.json"), value=getv("V"),
                    listed=R.is_applied("t55"))
        return run_ps(cmd, timeout)
    R._run_ps = watch
    ok, _o = R.apply(TW)
    del R._run_ps
    check(ok and seen["value"] == 7 and seen["prior"][PR.STARTED] == {"t55": {V: [4, 7]}} and "t55" in seen["applied"],
          f"value and tweak are noted when the script starts {seen['prior']}")
    check(not seen["listed"] and R.is_applied("t55") and disk(run, "tweak_before.json") == {"t55": {V: [4, 7]}},
          "in the list only once it worked; afterwards the note is the usual one")
    ok, _o = R.revert(TW)
    check(ok and getv("V") == 7 and disk(run, "tweak_before.json") == {} and disk(run, "applied_tweaks.json") == {}, "revert: all as before")

    for name in ("tweak_before.json", "applied_tweaks.json"):
        for lang, word in (("de", "Nichts geändert"), ("en", "Nothing changed")):
            I18N._current_lang = lang
            told = []
            with Held(run / name):
                ok, out = R.apply(TW, on_result=lambda *a: told.append(a))
            check(not ok and out.startswith(word) and getv("V") == 7 and not R.is_applied("t55") and told == [("t55", False, out)],
                  f"{name} can't be written ({lang}): the tweak is not applied, and says why")
            R2 = TR.TweakRunner(str(run))
            check(not R2.is_applied("t55") and not R2._prior.noted("t55"), "... and nothing is left of it after a restart")
    I18N._current_lang = "de"
    ok, _o = R.apply(TW)
    check(ok and getv("V") == 1 and R.is_applied("t55"), "free again: it works")
    R.revert(TW)

    def no_read(target):
        raise PermissionError("denied")
    PR.read = no_read
    ok, out = R.apply(TW)
    PR.read = read0
    check(not ok and "nicht lesbar" in out and V in out and getv("V") == 7, f"the value can't be read: not applied either ({out[:60]})")
    plain = T.Tweak(id="t55", name="t55", desc="", category="Windows", group="x", ps_command="exit 0", revert_cmd="exit 0")
    with Held(run / "tweak_before.json"):
        ok, _o = R.apply(plain)
    check(ok, "a tweak without a value to put back does not need the note")
    R.revert(plain)

    # the result can't be written, only the first note is there
    real_write, n = safe_json.write, []

    def once(path, data, **k):                       # the note before the script works, the one after it doesn't
        if Path(path).name == "tweak_before.json":
            n.append(1)
            if len(n) > 1:
                return False
        return real_write(path, data, **k)
    safe_json.write = once
    ok, _o = R.apply(TW)
    safe_json.write = real_write
    R = TR.TweakRunner(str(run))
    check(ok and R.is_applied("t55") and R._prior.noted("t55"), "the note after the script fails: after a restart it is known all the same")
    ok, _o = R.revert(TW)
    check(ok and getv("V") == 7, f"... and the own value comes back ({getv('V')})")

    with Held(run / "applied_tweaks.json"):
        pass
    R.apply(TW)
    with Held(run / "applied_tweaks.json"):
        ok, _o = R.revert(TW)
    check(ok and getv("V") == 7 and "nicht vermerkt" in R.last_note, "reverted but not recorded: it says so")
    R._save_state()

    # ── 2. the app ends in the middle ────────────────────────────────────────
    print("the app ends while the script runs")

    def ends(cmd, timeout=60):
        run_ps(cmd, timeout)
        raise Ended()
    for then in ("revert", "apply again"):
        run = TMP / then.replace(" ", "_")
        R = TR.TweakRunner(str(run))
        setv("V", 7)
        R._run_ps = ends
        try:
            R.apply(TW)
        except Ended:
            pass
        R = TR.TweakRunner(str(run))
        check(getv("V") == 1 and R.is_applied("t55") and R._prior.noted("t55")
              and disk(run, "tweak_before.json")[PR.PENDING] == {"t55": {V: [[4, 7], [4, 1]]}}, "next start: known, the original is there")
        if then == "apply again":                    # the drift dialog
            R.apply(TW)
            check(disk(run, "tweak_before.json") == {"t55": {V: [4, 7]}}, "applied again: the real original is noted")
        ok, _o = R.revert(TW)
        check(ok and getv("V") == 7 and disk(run, "tweak_before.json") == {}, f"{then}: the own value is back")

    # either-or: the plan from before the FIRST one
    run = TMP / "plan"
    plan = {"now": "own"}
    PR.read = lambda t: plan["now"] if t == "plan" else None
    put = []
    real_put, PR.write = PR.write, lambda t, v: put.append((t, v)) or plan.update(now=v)
    live0, PR.live_targets = PR.live_targets, lambda tw: []
    R = TR.TweakRunner(str(run))
    R._run_ps = lambda cmd, timeout=60: (plan.update(now="high"), (True, ""))[1]
    R.apply(get0("power_high"))

    def ends2(cmd, timeout=60):
        plan["now"] = "ultimate"
        raise Ended()
    R._run_ps = ends2
    try:
        R.apply(get0("ultimate_performance"))
    except Ended:
        pass
    R = TR.TweakRunner(str(run))
    R._run_ps = lambda cmd, timeout=60: (plan.update(now="balanced"), (True, ""))[1]
    check(R.is_applied("ultimate_performance") and not R.is_applied("power_high"), "one plan replaced the other, then the app ended: one is listed")
    ok, _o = R.revert(get0("ultimate_performance"))
    check(ok and plan["now"] == "own", f"back to the plan from before both ({plan['now']})")
    PR.read, PR.write, PR.live_targets = read0, real_put, live0

    # ── 3. game profiles ─────────────────────────────────────────────────────
    print("a game profile Windows does not let go")
    GP.IFEO_ROOT, GP.STORE_ROOT, GP.LAYERS_ROOT = ((HKCU, TEST + s) for s in (r"\IFEO", r"\Store", r"\Layers"))
    for r in (GP.IFEO_ROOT, GP.STORE_ROOT, GP.LAYERS_ROOT):
        winreg.CreateKey(*r).Close()

    class Reg:
        """winreg, with one thing Windows refuses."""
        def __init__(self, deny):
            self.deny = deny

        def __getattr__(self, n):
            return getattr(winreg, n)

        def DeleteValue(self, k, n):
            if self.deny == "delete":
                raise PermissionError(13, "denied")
            if self.deny != "ignore":
                winreg.DeleteValue(k, n)

        def DeleteKeyEx(self, h, p, *a):
            if self.deny == "note" and "\\Store\\" in p:
                raise PermissionError(13, "denied")
            return winreg.DeleteKeyEx(h, p, *a)

        def OpenKey(self, h, p, r=0, a=winreg.KEY_READ):
            if a & winreg.KEY_SET_VALUE and (self.deny == "open" and "\\IFEO\\" in p or self.deny == "admin" and "\\Layers" not in p):
                raise PermissionError(13, "denied")
            if self.deny == "broken" and "\\Store\\" in p:
                raise OSError(1015, "broken")
            return winreg.OpenKey(h, p, r, a)

    def cpu():
        k = GP._open(GP.IFEO_ROOT, r"game.exe\PerfOptions")
        return GP._get(k, "CpuPriorityClass")

    GAME = r"C:\X\game.exe"
    for deny, label in (("delete", "a value can't be deleted"), ("open", "the key can't be opened for writing"),
                        ("ignore", "Windows says yes and does nothing"), ("admin", "no administrator rights"),
                        ("broken", "the note of what was before can't be read")):
        GP.save(GAME, fso_off=True)
        GP.winreg = Reg(deny)
        try:
            res = GP.remove("game.exe")
        except GP.GameProfileError as e:
            res = str(e)
        GP.winreg = winreg
        check(isinstance(res, str) and cpu() == 3 and GP.get_profile("game.exe") is not None, f"{label}: told, the profile stays ({str(res)[:50]})")
        if deny == "admin":
            check(GP.FSO_FLAG in GP._layer_tokens(GAME), "... and nothing was taken back by half")
    check(GP.remove("game.exe") is True and cpu() is None and GP.get_profile("game.exe") is None and not GP._layer_tokens(GAME),
          "with the rights the same removal works")
    GP.save(GAME)
    GP.winreg = Reg("note")
    try:
        GP.remove("game.exe")
        res = None
    except GP.GameProfileError as e:
        res = str(e)
    GP.winreg = winreg
    check(res and GP.get_profile("game.exe") is not None and GP.remove("game.exe") is True, "only the note could not go: told, the next try works")
    with winreg.CreateKeyEx(*GP.IFEO_ROOT[:1], GP.IFEO_ROOT[1] + r"\game.exe\PerfOptions") as k:
        winreg.SetValueEx(k, "CpuPriorityClass", 0, winreg.REG_DWORD, 6)
    GP.save(GAME)
    check(GP.remove("game.exe") is True and cpu() == 6 and GP.remove("game.exe") is False, "an own priority from before comes back")
finally:
    GP.winreg = winreg
    PR.read = read0
    TR.get_by_id = get0
    wipe()
check(getv("V") is None, "the scratch key is gone")

# ── 4. autostart ─────────────────────────────────────────────────────────────
print("autostart: normal rights, admin rights only where nobody else can change the files")
src = Path("GameOptimizerPro.py").read_text(encoding="utf-8")
check(f'NO_ADMIN_PROMPT = "{SL.NO_ADMIN_ARG}"' in src, "the task's argument is the one the app knows (no question at sign-in)")
loader = SL.StartupLoader(str(TMP), None, None, None)
loader._remove_legacy_run = lambda: None                     # never the user's registry
EXE, SCRIPT = loader._gui_python(), str(Path(ROOT) / "GameOptimizerPro.py")
cmds = []
real_sub, SL.subprocess.run = SL.subprocess.run, lambda cmd, **k: (cmds.append((cmd, k.get("env"))), types.SimpleNamespace(returncode=0, stdout="OK", stderr=""))[1]
open0 = SL.StartupLoader.open_to_others
try:
    ok = loader.set_autostart(True)
    c = cmds[0][0]
    check(ok and c[c.index("/RL") + 1] == "LIMITED" and c[c.index("/TR") + 1] == f'"{EXE}" "{SCRIPT}" {SL.NO_ADMIN_ARG}', "default: normal rights, no question")
    cmds.clear()
    SL.StartupLoader.open_to_others = staticmethod(lambda exe, script: [])
    ok = loader.set_autostart(True, admin=True)
    c = cmds[0][0]
    check(ok and c[c.index("/RL") + 1] == "HIGHEST" and c[c.index("/TR") + 1] == f'"{EXE}" "{SCRIPT}"', "chosen: administrator rights")
    cmds.clear()
    SL.StartupLoader.open_to_others = staticmethod(lambda exe, script: [r"C:\Tools\App"])
    for lang, word in (("de", "Andere Konten"), ("en", "other accounts")):
        I18N._current_lang = lang
        ok = loader.set_autostart(True, admin=True)
        check(ok is False and not cmds and word in loader.last_error and r"C:\Tools\App" in loader.last_error, f"others may write there: refused with the reason ({lang})")
    I18N._current_lang = "de"
    check(loader.set_autostart(True) and loader.last_error == "", "... with normal rights it still works")
    cmds.clear()
    ok = loader.set_autostart(False)
    check(ok and "/Delete" in cmds[0][0], "off: the task goes")
finally:
    SL.subprocess.run, SL.StartupLoader.open_to_others = real_sub, open0

XML = ('<?xml version="1.0" encoding="UTF-16"?>\r\n<Task><Principals><Principal>{}</Principal></Principals><Actions><Exec><Command>{}</Command>'
       '<Arguments>{}</Arguments></Exec></Actions></Task>')
HIGH = "<RunLevel>HighestAvailable</RunLevel>"


def with_task(xml, fn):
    out = []

    def fake(cmd, **kw):
        out.append((cmd, kw.get("env")))
        return types.SimpleNamespace(returncode=0, stdout=xml.encode("oem") if cmd[0] == "schtasks" else "OK", stderr="")
    SL.subprocess.run = fake
    try:
        return fn(), out
    finally:
        SL.subprocess.run = real_sub


mine = f'"{SCRIPT}" {SL.NO_ADMIN_ARG}'
check(with_task(XML.format(HIGH, EXE, f'"{SCRIPT}"'), loader.autostart_is_admin)[0] is True
      and with_task(XML.format("", EXE, mine), loader.autostart_is_admin)[0] is False, "the settings page shows which of the two it is")
check(loader._task_paths(XML.format("", EXE, mine)) is None, "a task with the argument fits too")
for args, want in ((mine, SL.NO_ADMIN_ARG), (f'"{SCRIPT}"', "")):
    done, out = with_task(XML.format("", r"C:\Gone\pythonw.exe", args), loader.repair_autostart_task)
    env = out[-1][1]
    check(done and env["GOP_TASK_EXE"] == EXE and env["GOP_TASK_SCRIPT"] == SCRIPT and env["GOP_TASK_ARGS"] == want,
          f"repaired after a change of Python, the argument stays as it was ({want or 'none'})")

mine_dir, shared = TMP / "own", TMP / "shared"
for d in (mine_dir, shared):
    d.mkdir()
    (d / "GameOptimizerPro.py").write_text("", encoding="utf-8")
    # only the own account and the system, whatever the temp folder inherits
    subprocess.run(["icacls", str(d), "/inheritance:r", "/grant", f"*{PS._own_sid()}:(OI)(CI)F", "*S-1-5-18:(OI)(CI)F",
                    "*S-1-5-32-544:(OI)(CI)F", "*S-1-5-32-545:(OI)(CI)RX"], capture_output=True, check=True)
subprocess.run(["icacls", str(shared), "/grant", "*S-1-5-11:(OI)(CI)M"], capture_output=True, check=True)
own, others = ([str(d), str(d / "GameOptimizerPro.py")] for d in (mine_dir, shared))
check(PS.others_can_write(own) == [], "own folder, others may only read: fine")
check(PS.others_can_write(others) == others, "a folder like one directly on a drive: every account may change it")
subprocess.run(["icacls", str(mine_dir), "/grant", "*S-1-5-11:(OI)(CI)(IO)M"], capture_output=True, check=True)
check(PS.others_can_write([str(mine_dir)]) == [] and PS.others_can_write([str(TMP / "gone")]) == [str(TMP / "gone")],
      "only for what is created later: not this folder; not readable: counts as open")
check(PS.others_can_write([os.environ["SystemRoot"]]) == [], "the Windows folder is closed")

# ── 5. an administrator's start ──────────────────────────────────────────────
print("an administrator's start takes over from the app without admin rights")
import GameOptimizerPro as G  # noqa: E402
NAME = f"Local\\GOP_r55_{os.getpid()}"
G.INSTANCE_NAME, G.YIELD_WAIT_S = NAME, 15.0
k = G._kernel32()
CHILD = ("import sys, time; sys.path.insert(0, {root!r}); import GameOptimizerPro as G; G.is_admin = lambda: False; G.single_instance(0); "
         "k = G._kernel32(); s = k.CreateEventW(None, False, False, G.INSTANCE_NAME + '_show'); "
         "y = k.CreateEventW(None, False, False, G.INSTANCE_NAME + '_yield') if {gives} else None; print('UP', flush=True); "
         "r = k.WaitForSingleObject(y or s, 20000); print('ASKED' if r == 0 else 'NOT', flush=True)")


def running(gives):
    p = subprocess.Popen([sys.executable, "-c", CHILD.format(root=ROOT, gives=gives)], stdout=subprocess.PIPE, text=True, cwd=ROOT,
                         env=dict(os.environ, GOP_INSTANCE_NAME=NAME))
    while p.stdout.readline().strip() != "UP":
        if p.poll() is not None:
            break
    return p


admin0 = G.is_admin
for admin, gives, want, label in ((True, True, True, "started as administrator: the other one ends, this one runs"),
                                  (False, True, False, "started without: the running one stays"),
                                  (True, False, False, "the running one is administrator already: its window is shown")):
    p = running(gives)
    G.is_admin = lambda a=admin: a
    got = G.single_instance(0)
    if admin or not gives:
        check(got is want and p.stdout.readline().strip() == "ASKED", label)
    else:
        check(got is want and p.poll() is None, label)
        p.kill()
    p.wait(20)
    p.stdout.close()
    G.release_single_instance()


class Win:
    def __init__(self):
        self.q = []

    def after(self, _ms, fn):
        self.q.append(fn)


for busy in (False, True):
    G.is_admin = lambda: False
    app = object.__new__(G.GameOptimizerApp)
    app._window, did = Win(), []
    app._shutdown, app._gpu_busy, app._show_window = lambda: did.append("end"), lambda b=busy: b, lambda: did.append("show")
    app._listen_for_show()
    ev = k.OpenEventW(0x0002, False, NAME + "_yield")
    k.SetEvent(ev)
    k.CloseHandle(ev)
    app._window.q.pop(0)()
    check(did == ([] if busy else ["end"]), "during a GPU test it stays" if busy else "the app without admin rights makes way")
    k.CloseHandle(app._show_evt)
    k.CloseHandle(app._yield_evt)
G.is_admin = lambda: True
app = object.__new__(G.GameOptimizerApp)
app._window = Win()
app._listen_for_show()
check(app._yield_evt is None, "the app with admin rights never makes way")
k.CloseHandle(app._show_evt)
G.is_admin = admin0

calls, ended = [], []
real_ct = G.ctypes
for answer, want in ((42, True), (5, False)):
    G.ctypes = types.SimpleNamespace(windll=types.SimpleNamespace(shell32=types.SimpleNamespace(
        ShellExecuteW=lambda *a, r=answer: (calls.append(a), r)[1])))
    app._shutdown = lambda: ended.append(answer)
    got = app._restart_as_admin()
    G.ctypes = real_ct
    check(got is want and (answer in ended) is want, "restart as administrator: allowed -> this one ends" if want else "refused -> the app stays")
check(calls[0][1] == "runas" and calls[0][3].endswith(G.AFTER_RESTART) and '"' in calls[0][3], "Windows asks, the new one waits for the old one")

# ── 6. presets ───────────────────────────────────────────────────────────────
print("presets")
check(all("disable_prefetch" not in p.tweak_ids for p in TP.BUILTIN_PRESETS) and "disable_prefetch" not in TP.get_all_safe_ids()
      and get0("disable_prefetch") is not None, "no proven gain: in no preset, still there for single cases")
texts = " ".join(p.desc for p in TP.BUILTIN_PRESETS) + Path("core/tweak_i18n.py").read_text(encoding="utf-8").split('"performance":')[1][:300]
check("Prefetch" not in texts, "the preset texts don't promise it either")
for name in ("README.md", "README.de.md"):
    check(r"C:\Tools" not in Path(name).read_text(encoding="utf-8"), f"{name}: no folder every account may change")

shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{len(FAILS)} failure(s)")
for f in FAILS:
    print("  -", f)
sys.exit(1 if FAILS else 0)
