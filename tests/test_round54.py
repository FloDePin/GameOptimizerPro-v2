"""Round 54 — every way back really leads back.

An audit followed each change the app makes to its end and reproduced the cases where the way back lost
something:

  * a tweak that failed half-way: the second apply noted the already changed value as "what was before",
  * a value from before that could not be written back: the revert said OK and forgot it,
  * the sound scheme: every sound was emptied, the revert only set the scheme's name,
  * a service that hangs while stopping: its original start type was thrown away,
  * a game profile whose game moved to another folder: the user's own fullscreen flag was removed there,
  * a tune whose way back to stock Afterburner refused: the log said "GPU back to stock",
  * the autostart task kept the paths of an uninstalled Python,
  * power plans, pagefile, per-device values: noted now, so the revert knows what was there.

Registry work only under HKCU\\Software\\GameOptimizerPro-Test54 (deleted at the end); services, Afterburner,
power plans and the task scheduler are stand-ins. No window, so the suite also runs in the CI."""
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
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
from core import crash_recovery as CR, game_profiles as GP, health_report as HR, services as SV  # noqa: E402
from core import startup_loader as SL, tweak_prior as PR, tweak_runner as TR, tweaks as T  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="gop_r54_"))
HKCU = winreg.HKEY_CURRENT_USER
TEST = r"Software\GameOptimizerPro-Test54"


def wipe(p=TEST):
    try:
        with winreg.OpenKey(HKCU, p) as k:
            subs = [winreg.EnumKey(k, i) for i in range(winreg.QueryInfoKey(k)[0])]
    except OSError:
        return
    for s in subs:
        wipe(p + "\\" + s)
    winreg.DeleteKey(HKCU, p)


def setv(name, val, kind=winreg.REG_DWORD, sub=""):
    with winreg.CreateKeyEx(HKCU, TEST + ("\\" + sub if sub else "")) as k:
        winreg.SetValueEx(k, name, 0, kind, val)


def getv(name, sub=""):
    try:
        with winreg.OpenKey(HKCU, TEST + ("\\" + sub if sub else "")) as k:
            return winreg.QueryValueEx(k, name)[0]
    except FileNotFoundError:
        return None


def tweak(tid, apply, revert):
    return T.Tweak(id=tid, name=tid, desc="", category="Windows", group="x", ps_command=apply, revert_cmd=revert)


def store(run):
    f = run / "tweak_before.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


by_id = {t.id: t for t in T.ALL_TWEAKS}
REAL = types.SimpleNamespace(write=PR.write, read=PR.read, powercfg=PR._powercfg, run=PR._run, run_ps=TR.TweakRunner._run_ps)
K = f'"HKCU\\{TEST}"'
wipe()
try:
    # ── 1. a tweak that fails half-way ───────────────────────────────────────
    print("an apply that fails half-way keeps the original")
    run = TMP / "run1"
    R = TR.TweakRunner(str(run))
    REV = f"reg add {K} /v V /t REG_DWORD /d 0 /f"
    GOOD = tweak("t54", f"reg add {K} /v V /t REG_DWORD /d 1 /f", REV)
    HALF = tweak("t54", GOOD.ps_command + "; exit 1", REV)
    setv("V", 7)
    ok, _o = R.apply(HALF)
    check(not ok and getv("V") == 1 and not R.is_applied("t54") and "t54" not in store(run)
          and store(run)[PR.PENDING]["t54"] == {f"reg|HKCU\\{TEST}|V": [[4, 7], [4, 1]]}, "failed: the original waits as pending")
    R = TR.TweakRunner(str(run))                     # also after a restart of the app
    ok, _o = R.apply(GOOD)
    check(ok and store(run) == {"t54": {f"reg|HKCU\\{TEST}|V": [4, 7]}}, f"the second apply notes the real original {store(run)}")
    ok, _o = R.revert(GOOD)
    check(ok and getv("V") == 7 and store(run) == {}, f"revert: the user's own value is back ({getv('V')})")

    R.apply(HALF)
    setv("V", 5)                                     # the user sets their own value after the failed try
    R.apply(GOOD)
    R.revert(GOOD)
    check(getv("V") == 5, "changed by the user since the failed try: that value counts")
    R.apply(tweak("t54", "exit 1", REV))
    check(store(run) == {}, "a tweak that failed without changing anything leaves no note")
    calls = []
    R._run_ps = lambda cmd, timeout=60: (calls.append(cmd), setv("V", 1), (False, "Timeout after 60s"))[2]
    setv("V", 7)
    R.apply(GOOD)
    del R._run_ps
    R.apply(GOOD)
    R.revert(GOOD)
    check(calls and getv("V") == 7, "the same after a time-out")

    # ── 2. a value that can't be written back ────────────────────────────────
    print("a value that could not be put back is told and kept")
    R.apply(GOOD)

    def denied(*_a):
        raise PermissionError("denied")
    PR.write = denied
    ok, out = R.revert(GOOD)
    check(not ok and "zurückschreiben" in out and "denied" in out and R.is_applied("t54")
          and store(run)["t54"] == {f"reg|HKCU\\{TEST}|V": [4, 7]}, f"not OK, still applied, still noted: {out[:90]}")
    PR.write = REAL.write
    ok, _o = R.revert(GOOD)
    check(ok and getv("V") == 7 and not R.is_applied("t54") and store(run) == {}, "the next revert puts it back")
    setv("V", 0)                                     # the own value was Windows' default all along
    R.apply(GOOD)
    PR.write = denied
    ok, _o = R.revert(GOOD)
    PR.write = REAL.write
    check(ok and getv("V") == 0, "nothing to write back: no needless error")
    R.apply(GOOD)
    R.revert(GOOD)
    R.apply(tweak("t54", GOOD.ps_command, REV))
    raw = (run / "tweak_before.json").read_bytes()
    R._prior._data = None
    real_read = PR.safe_json.read

    def unreadable(*_a, **_k):
        raise PR.safe_json.Unreadable("locked")
    PR.safe_json.read = unreadable
    ok, out = R.revert(GOOD)
    PR.safe_json.read = real_read
    check(not ok and R.is_applied("t54") and (run / "tweak_before.json").read_bytes() == raw,
          "the notes can't be read right now: not OK either, nothing is written over them")
    R._prior._data = None
    R.revert(GOOD)

    # ── 3. drift: no longer tracked, but not reverted ────────────────────────
    print("a re-apply that failed")
    get0 = TR.get_by_id
    TR.get_by_id = lambda i: GOOD if i == "t54" else get0(i)
    setv("V", 7)
    R.apply(GOOD)
    R.forget(["t54"])                                # the drift dialog after a failed re-apply
    check(not R.is_applied("t54") and store(run)[PR.PENDING]["t54"], "the original still waits")
    R.apply(GOOD)
    R.revert(GOOD)
    check(getv("V") == 7, "applied again later and reverted: the own value is back")
    setv("V", 3)
    R.apply(GOOD)
    setv("V", 0)                                     # Windows reset it, the app applies it again
    R.apply(GOOD)
    R.revert(GOOD)
    check(getv("V") == 3, "applied again after a drift: the first original still counts")
    TR.get_by_id = get0

    # ── 4. either-or: back to the plan from before the first one ─────────────
    print("power plans and the pagefile")
    BAL, HIGH, OWN = "381b4222-f694-41f0-9685-ff5bb260df2e", "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c", "11111111-2222-3333-4444-555555555555"
    ULT = "99999999-2222-3333-4444-555555555555"
    pc = {"active": OWN, "idle": {HIGH: 600, ULT: 600, OWN: 900, BAL: 300}}

    def fake_powercfg(*a):
        if a[0] == "/getactivescheme":
            return f"GUID: {pc['active']}  (x)"
        if a[0] == "/L":
            return " ".join(pc["idle"])
        return f"min 0x00000000 max 0xffffffff AC: 0x{pc['idle'][a[1]]:08x} DC: 0x00000111" if a[0] == "/query" else ""

    def fake_run(*a):
        if a[:2] == ("powercfg", "-setactive"):
            pc["active"] = a[2]
        elif a[:2] == ("powercfg", "/SETACVALUEINDEX"):
            pc["idle"][a[2]] = int(a[5])

    def plan_ps(cmd, timeout=60):
        for tid, guid in (("ultimate_performance", ULT), ("power_high", HIGH), ("power_balanced", BAL)):
            if cmd == by_id[tid].ps_command.strip():
                pc["active"] = guid
                if guid != BAL:
                    pc["idle"][guid] = 0
                return True, ""
        if "-setactive " + BAL in cmd:
            pc["active"] = BAL
        return True, ""
    PR._powercfg, PR._run = fake_powercfg, fake_run
    run = TMP / "run2"
    R = TR.TweakRunner(str(run))
    R._run_ps = plan_ps
    R.apply(by_id["power_high"])
    R.apply(by_id["ultimate_performance"])
    check(pc["active"] == ULT and R.last_superseded == ["power_high"] and list(store(run)) == ["ultimate_performance"], "one replaces the other")
    ok, _o = R.revert(by_id["ultimate_performance"])
    check(ok and pc["active"] == OWN, "reverted: the plan from before the first one, not the one in between")
    R.apply(by_id["power_balanced"])
    ok, _o = R.revert(by_id["power_balanced"])
    check(ok and pc["active"] == OWN and not R.last_note, "Balanced has a way back now")
    pc.update(active=BAL)
    R.apply(by_id["power_balanced"])
    ok, _o = R.revert(by_id["power_balanced"])
    check(ok and pc["active"] == BAL and "kein früherer Wert" in R.last_note, f"nothing noted: said so ({R.last_note})")
    pc.update(active=HIGH, idle={HIGH: 600, BAL: 300})
    R.apply(by_id["power_high"])
    check(pc["idle"][HIGH] == 0, "(applied on the same plan: screen and sleep never)")
    R.revert(by_id["power_high"])
    check(pc["active"] == HIGH and pc["idle"][HIGH] == 600, f"the plan's own times come back {pc}")
    PR._powercfg, PR._run = REAL.powercfg, REAL.run

    page = PR.targets(by_id["pagefile_system_managed"])
    check(page == [r"reg|HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Memory Management|PagingFiles"]
          and by_id["pagefile_system_managed"].revert_cmd.strip(), "the pagefile's own size is noted")
    setv("PagingFiles", ["c:\\pagefile.sys 1024 2048", "d:\\pagefile.sys 0 0"], winreg.REG_MULTI_SZ)
    PR.EXTRA["t54p"] = [f"reg|HKCU\\{TEST}|PagingFiles"]
    R = TR.TweakRunner(str(run))
    PF = tweak("t54p", f"reg add {K} /v PagingFiles /t REG_MULTI_SZ /d '?:\\pagefile.sys' /f", "exit 0")
    R.apply(PF)
    mid = getv("PagingFiles")
    R = TR.TweakRunner(str(run))
    R.revert(PF)
    del PR.EXTRA["t54p"]
    check(mid == ["?:\\pagefile.sys"] and getv("PagingFiles") == ["c:\\pagefile.sys 1024 2048", "d:\\pagefile.sys 0 0"],
          f"two own pagefiles survive apply, app restart and revert {getv('PagingFiles')}")

    # ── 5. the other kinds of notes ──────────────────────────────────────────
    print("per device, per token")
    PR.write(f"dev|HKCU\\{TEST}\\Gone|X", [4, 1])
    check(getv("X", "Gone") is None and not any(True for _ in PR._subkeys(f"HKCU\\{TEST}\\Gone")), "a device that is gone: its key is not made again")
    PR._DX = f"HKCU\\{TEST}\\DX"
    setv("DirectXUserGlobalSettings", "VRROptimizeEnable=0;SwapEffectUpgradeEnable=0;", winreg.REG_SZ, "DX")
    was = PR.read("dx|SwapEffectUpgradeEnable")
    setv("DirectXUserGlobalSettings", "VRROptimizeEnable=1;SwapEffectUpgradeEnable=1;", winreg.REG_SZ, "DX")
    PR.write("dx|SwapEffectUpgradeEnable", was)
    check(getv("DirectXUserGlobalSettings", "DX") == "VRROptimizeEnable=1;SwapEffectUpgradeEnable=0;", "only the tweak's own switch goes back, the others stay")
    PR.write("dx|SwapEffectUpgradeEnable", None)
    check(getv("DirectXUserGlobalSettings", "DX") == "VRROptimizeEnable=1;" and PR.read("dx|SwapEffectUpgradeEnable") is None, "... also when it was not there")
    PR._TCPIP, PR._NET, PR._GPU = (f"HKCU\\{TEST}\\{n}" for n in ("Tcp", "Net", "Gpu"))
    PR._DISKS, PR._ENUM = f"HKCU\\{TEST}\\Disks", f"HKCU\\{TEST}\\Enum"
    setv("TcpAckFrequency", 2, sub=r"Tcp\{a}")
    setv("PnPCapabilities", 0, sub=r"Net\0001")
    setv("x", 0, sub=r"Net\Properties")
    setv("*RSS", "0", winreg.REG_SZ, r"Net\0001")
    setv("EnableULPS", 0, sub=r"Gpu\0000")
    setv("Count", 1, sub="Disks")
    setv("0", r"SCSI\Disk1\5", winreg.REG_SZ, "Disks")
    setv("CacheIsPowerProtected", 0, sub=r"Enum\SCSI\Disk1\5\Device Parameters\Disk")
    live = {i: {k.split("|", 1)[1].replace(f"HKCU\\{TEST}\\", ""): v for k, v in PR._read_all(PR.live_targets(by_id[i])).items()}
            for i in ("disable_nagle", "nic_power_saving", "enable_rss", "amd_disable_ulps", "disable_write_cache_flush")}
    check(live["disable_nagle"] == {r"Tcp\{a}|TcpAckFrequency": [4, 2], r"Tcp\{a}|TCPNoDelay": None}, f"Nagle: per network interface {live['disable_nagle']}")
    check(live["nic_power_saving"] == {r"Net\0001|PnPCapabilities": [4, 0]} and live["enable_rss"] == {r"Net\0001|*RSS": [1, "0"]},
          "network adapters: only the numbered keys")
    check(live["amd_disable_ulps"][r"Gpu\0000|EnableULPS"] == [4, 0]
          and live["disable_write_cache_flush"] == {r"Enum\SCSI\Disk1\5\Device Parameters\Disk|CacheIsPowerProtected": [4, 0]}, "graphics cards and drives")

    # ── 6. the sounds ────────────────────────────────────────────────────────
    print("sound scheme")
    PR._SOUNDS = f"HKCU\\{TEST}\\Schemes"
    real = by_id["disable_sound_scheme"]
    to = {r"HKCU:\AppEvents\Schemes": f"HKCU:\\{TEST}\\Schemes", r"AppEvents\Schemes\Apps": f"{TEST}\\Schemes\\Apps"}

    def moved(cmd):
        for a, b in to.items():
            cmd = cmd.replace(a, b)
        assert "AppEvents" not in cmd, cmd
        return cmd
    SND = tweak(real.id, moved(real.ps_command), moved(real.revert_cmd))
    EV = r"Schemes\Apps\.Default"

    def sounds():
        setv("", ".Own", winreg.REG_SZ, "Schemes")
        for ev, cur, std in (("Own", r"D:\own.wav", r"%SystemRoot%\media\a.wav"), ("Std", r"%SystemRoot%\media\b.wav", r"%SystemRoot%\media\b.wav"),
                             ("Silent", "", r"%SystemRoot%\media\c.wav")):
            setv("", cur, winreg.REG_EXPAND_SZ, f"{EV}\\{ev}\\.Current")
            setv("", std, winreg.REG_EXPAND_SZ, f"{EV}\\{ev}\\.Default")
        setv("", r"C:\app.wav", winreg.REG_SZ, r"Schemes\Apps\Program\Event\.Current")      # no .Default
    NAMES = [f"{EV}\\{e}\\.Current" for e in ("Own", "Std", "Silent")] + [r"Schemes\Apps\Program\Event\.Current"]
    sounds()
    first = [getv("", "Schemes")] + [getv("", n) for n in NAMES]
    R = TR.TweakRunner(str(TMP / "run3"))
    ok, _o = R.apply(SND)
    check(ok and getv("", "Schemes") == ".None" and not any(getv("", n) for n in NAMES), "applied: every sound is off")
    ok, out = R.revert(SND)
    check(ok and [getv("", "Schemes")] + [getv("", n) for n in NAMES] == first,
          f"reverted: own scheme, own sounds, and what was silent stays silent {[getv('', n) for n in NAMES]} {out[:80]}")
    R.apply(SND)
    (TMP / "run3" / "tweak_before.json").unlink()     # applied by an older version: nothing noted
    R = TR.TweakRunner(str(TMP / "run3"))
    ok, out = R.revert(SND)
    check(ok and getv("", "Schemes") == ".Default" and [getv("", n) for n in NAMES[:3]]
          == [rf"%SystemRoot%\media\{x}.wav" for x in "abc"], f"nothing noted: Windows' default sounds {[getv('', n) for n in NAMES]} {out[:80]}")

    # ── 7. nothing without a way back, or a reason ───────────────────────────
    print("every revert")
    # on/off only: what the revert writes is the only other state there is (or the tweak keeps its own copy)
    TWO_STATES = {"disable_telemetry_tasks", "disable_hibernation", "w11_classic_context_menu", "disable_audio_enhancements",
                  "disable_audio_exclusive_lock", "store_no_recommended", "disable_reserved_storage"}
    LIVE = {"disable_sound_scheme", "disable_nagle", "nic_power_saving", "enable_rss", "amd_disable_ulps", "disable_write_cache_flush"}
    blind = {t.id for t in T.ALL_TWEAKS if (t.revert_cmd or "").strip() and not PR.targets(t) and not PR._OWN_COPY.search(t.revert_cmd)}
    check(blind == TWO_STATES | LIVE, f"a tweak whose revert notes nothing is one of the known ones {sorted(blind ^ (TWO_STATES | LIVE))}")
    none = {t.id for t in T.ALL_TWEAKS if not (t.revert_cmd or "").strip()}
    check(none == {"remove_xbox", "remove_onedrive", "remove_bloatware", "remove_m365_copilot_devhome", "clear_shader_cache",
                   "flush_dns", "run_disk_cleanup", "power_cpu_max_100", "enable_ssd_trim"}, f"without a revert: only these {sorted(none)}")

    # ── 8. game profiles ─────────────────────────────────────────────────────
    print("a game that moved to another folder")
    GP.IFEO_ROOT, GP.STORE_ROOT, GP.LAYERS_ROOT = (HKCU, TEST + r"\IFEO"), (HKCU, TEST + r"\Store"), (HKCU, TEST + r"\Layers")
    A, B, F = r"C:\One\game54.exe", r"D:\Two\game54.exe", GP.FSO_FLAG
    GP._set_layer_tokens(B, [F, "HIGHDPIAWARE"])
    GP.save(A)
    GP.save(B, fso_off=False)
    check(F in GP._layer_tokens(B), "the user's own flag on the new path stays (profile without it)")
    GP.remove("game54.exe")
    check(GP._layer_tokens(B) == ["~", F, "HIGHDPIAWARE"], f"... also after the profile is removed {GP._layer_tokens(B)}")
    GP.save(A, fso_off=True)
    GP.save(B, fso_off=True)
    check(F not in GP._layer_tokens(A), "the old path has no flag of ours left")
    GP.remove("game54.exe")
    check(F in GP._layer_tokens(B), "profile with the flag: the user's own one survives")
    GP._set_layer_tokens(A, [F])
    GP._set_layer_tokens(B, [])
    GP.save(A, fso_off=True)
    GP.save(B, fso_off=True)
    GP.save(B, cpu=GP.CPU_ABOVE, fso_off=True)       # changed on the same path: nothing is noted anew
    GP.remove("game54.exe")
    check(F in GP._layer_tokens(A) and not GP._layer_tokens(B), f"our flag does not stay behind {GP._layer_tokens(A)} {GP._layer_tokens(B)}")
finally:
    PR.write, PR._powercfg, PR._run = REAL.write, REAL.powercfg, REAL.run
    wipe()
    try:
        winreg.OpenKey(HKCU, TEST).Close()
        check(False, "scratch key deleted")
    except OSError:
        check(True, "scratch key deleted")

# ── 9. services ──────────────────────────────────────────────────────────────
print("a service that hangs while stopping")
SV.STATE_FILE = TMP / "services_state.json"
name, other = list(SV.KNOWN_SERVICES)[:2]
now = {name: (3, False), other: (2, True)}
SV._read_start = lambda n: now.get(n)


def hang(script, timeout=120):
    now[name] = (4, False)
    raise subprocess.TimeoutExpired("powershell", timeout)


SV._run_ps = hang
res = SV.disable([name, other])
check(res[name][0] and "Neustart" in res[name][1] and SV.load_state()[name]["start"] == 3, f"disabled all the same, the original stays noted {res[name]}")
check(not res[other][0] and other not in SV.load_state(), "the one that was not reached: failed, nothing noted")
check(SV.restore_target(name, SV.load_state()[name])[:2] == (3, False), "'enable' goes back to the own start type")

# ── 10. the tuner's way back to stock ────────────────────────────────────────
print("tuner: Afterburner refuses the stock values")
from core import nvtune_tuner as NT  # noqa: E402


def tuner(answer, sub):
    t = object.__new__(NT.AutoTuner)
    t.log, t.states = [], []
    t._stop, t._ab_lock = threading.Event(), threading.Lock()
    t.ab = types.SimpleNamespace(write_and_apply=lambda *a, **k: answer)
    t.cr = CR.CrashRecovery(str(TMP / sub))
    t.cr.set_tuning_active({"name": "__tuning__", "core_offset_mhz": 150})
    t.config = types.SimpleNamespace(ab_slot=2)
    t.monitor = types.SimpleNamespace(power_pct_to_watts=lambda p: 0)
    t._boot = lambda: None
    t._log = lambda m, lvl="info": t.log.append((lvl, m))
    t._set_state, t._progress = t.states.append, lambda p, m: t.log.append(("progress", m))
    return t


t = tuner((True, ""), "cr1")
t.abort()
check(t.cr.crashed_last_run() is None and "GPU auf Standard zurückgesetzt" in t.log[-1][1] and not any(x[0] == "error" for x in t.log), "it worked: flag gone, said so")
t = tuner((False, "Datei gesperrt"), "cr2")
t.abort()
check(t.cr.reset_failed() and t.cr.crashed_last_run()["core_offset_mhz"] == 150, "refused: the flag stays, marked, with the last step")
check("NICHT auf Standard" in t.log[-1][1] and "Vom Nutzer abgebrochen" in t.log[-1][1]
      and any(x[0] == "error" and "Datei gesperrt" in x[1] for x in t.log), f"... and the log says so: {t.log[-1][1]}")
t = tuner((False, "x"), "cr3")
t._curve_fail("Endtest nicht bestanden (Hitze) — KEIN Profil gespeichert, GPU auf Standard")
check(not any("gespeichert, GPU auf Standard" in x[1] for x in t.log) and t.states[-1] == NT.TunerState.ERROR, "a failed tune claims nothing it did not do")
t.cr.save_last_applied({"name": "Alltag"})
check(t.cr.crashed_last_run() is None, "a profile that Afterburner took puts it right: flag gone")
t.cr.set_tuning_active({"name": "__tuning__"})
t.cr.save_last_applied({"name": "Alltag"})
check(t.cr.crashed_last_run() is not None, "... never the flag of a running tune")
src = Path("core/nvtune_tuner.py").read_text(encoding="utf-8")
check(len(re.findall(r"self\._safe_reset\(\)", src)) == 1, "every end of a tune goes through the checked way")

told = []
AB = types.SimpleNamespace(available=True, write_and_apply=lambda s, p: (False, "x"), reset_to_stock=lambda s: (told.append("stock") or True, ""))
for lang, word in (("de", "Standardwerten"), ("en", "stock now")):
    I18N._current_lang = lang
    cr = CR.CrashRecovery(str(TMP / "cr2"))
    cr.set_reset_failed()
    SL.StartupLoader(str(TMP), AB, None, cr).check_and_handle_crash(told.append)
    check(told[-2] == "stock" and word in told[-1] and "bsturz" not in told[-1] and "crash" not in told[-1] and cr.crashed_last_run() is None,
          f"next app start ({lang}): back to stock, not called a crash")
I18N._current_lang = "de"

# ── 11. the autostart task ───────────────────────────────────────────────────
print("autostart after a change of Python")
loader = SL.StartupLoader(str(TMP), None, None, None)
EXE, SCRIPT = loader._gui_python(), str(Path(ROOT) / "GameOptimizerPro.py")
XML = '<?xml version="1.0" encoding="UTF-16"?>\r\n<Task><Actions><Exec><Command>{}</Command><Arguments>"{}"</Arguments></Exec></Actions></Task>'


def task(exe, script, enc="oem"):
    return loader._task_paths(XML.format(exe.replace("&", "&amp;"), script.replace("&", "&amp;")).encode(enc))


check(task(EXE, SCRIPT) is None and task(f'"{EXE.upper()}"', SCRIPT) is None, "it fits: left alone")
check(task(r"C:\Gone\Python312\pythonw.exe", SCRIPT) == (EXE, SCRIPT) and task(r"C:\Gone\pythonw.exe", SCRIPT, "utf-16") == (EXE, SCRIPT),
      "the Python is gone: the running one is entered")
check(task(sys.executable, r"C:\Old & gone\GameOptimizerPro.py") == (EXE, SCRIPT), "the app folder moved: the new one is entered")
copy = TMP / "Kopie & zwei"
copy.mkdir()
(copy / "GameOptimizerPro.py").write_text("", encoding="utf-8")
check(task(sys.executable, str(copy / "GameOptimizerPro.py")) is None, "another copy of the app that works keeps its autostart")
check(loader._task_paths(b"<Task></Task>") is None, "an unknown task is not touched")
seen = []


def fake_sub(cmd, **kw):
    seen.append((cmd, kw.get("env")))
    xml = XML.format(r"C:\Gone\pythonw.exe", SCRIPT).encode("oem")
    return types.SimpleNamespace(returncode=0, stdout=xml if cmd[0] == "schtasks" else "OK", stderr="")


real_sub = SL.subprocess.run
SL.subprocess.run = fake_sub
done = loader.repair_autostart_task()
SL.subprocess.run = real_sub
ps, env = seen[-1]
check(done and env["GOP_TASK_EXE"] == EXE and env["GOP_TASK_SCRIPT"] == SCRIPT and EXE not in ps[-1]
      and "Set-ScheduledTask" in ps[-1] and "PT0S" in ps[-1], "repaired in place, the paths never become part of the script")

# ── 12. small ones ───────────────────────────────────────────────────────────
print("package bound, texts, report")
bound = next(x for x in Path("requirements.txt").read_text().splitlines() if x.startswith("customtkinter"))
check(f'"install", "{bound}"]' in Path("GameOptimizerPro.py").read_text(encoding="utf-8"), f"the emergency install uses the same bounds ({bound})")
from core import tweak_presets as TP  # noqa: E402
from core.tweak_i18n import TWEAK_DESC_EN  # noqa: E402
check("Ehrlich" in by_id["disable_prefetch"].desc and "Honestly" in TWEAK_DESC_EN["disable_prefetch"]
      and "disable_prefetch" not in TP._TIER_HARD, "SysMain: the text names the downside (DE and EN), in no tier")


def lines(boot, tpm):
    return {s.key: s for s in HR._boot_lines({"boot": boot}, tpm)}


for lang in ("de", "en"):
    I18N._current_lang = lang
    x = lines({"secure": 1, "certs": "Updated", "error": ""}, "2.0")
    check(x["secureboot"].severity == HR.OK and "TPM 2.0" in x["secureboot"].value and x["sbcerts"].severity == HR.OK, f"all there: fine ({lang})")
    x = lines({"secure": 0, "certs": "NotStarted", "error": ""}, "")
    check(x["secureboot"].severity == HR.WARN and "sbcerts" not in x, f"Secure Boot off, no TPM: a hint, no certificate line ({lang})")
    x = lines({"secure": 1, "certs": "InProgress", "error": "0"}, "1.2")
    check(x["secureboot"].severity == HR.WARN and x["sbcerts"].severity == HR.OK, f"TPM 1.2; certificates on their way ({lang})")
    check(lines({"secure": 1, "certs": "InProgress", "error": "2147942750"}, "2.0")["sbcerts"].severity == HR.WARN, f"an error is shown ({lang})")
I18N._current_lang = "de"
check(not lines({"secure": -1, "certs": ""}, None) and not HR._boot_lines(None, None), "nothing known: no line")
check(HR.tpm_version() in ("2.0", "1.2", "", None), f"the TPM is read without admin rights ({HR.tpm_version()!r})")

for h in list(logging.getLogger("gop").handlers):
    h.close()
shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{len(FAILS)} failure(s)")
for f in FAILS:
    print("  -", f)
sys.exit(1 if FAILS else 0)
