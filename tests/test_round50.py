"""Round 50 — audit of build 57, every point fixed and checked here.

  * Profiles: a file that can't be written is reported (a rename deleted the old one anyway), values of the
    wrong type don't break the list, a damaged crash flag counts as a crash, a tune keeps its result.
  * Ryzen with two chiplets: presets, "All Safe", score and drift leave the power plan and the Game Bar alone;
    the health report names what AMD's core parking still needs.
  * Updates are signed: changed, missing, extra files, another build or another key -> refused, for the zip
    and for a git checkout (real repositories in a temp folder).
  * "Revert" puts back what was there before the tweak instead of Windows' default (scratch keys only).
  * Registry backup: every path a tweak writes is in it. Log file: created with the first line, old ones go.
  * Packages: a newer version that can't be downloaded does not keep the app from starting.
  * Cleaner: never through a junction (real ones in a temp folder). Services: nothing is switched off when the
    start type can't be noted. Tweaks: two retired (boot timer options, the wrong scheduler number), graphics
    card interrupts and LSO go back to exactly what they were, every revert names everything its tweak wrote.

Nothing on the real system is changed: registry work on HKCU\\Software\\GameOptimizerPro-Test50 (removed at
the end), services and power plans are stand-ins, everything else is in a temp folder. The window part
(tweak row, preset question) runs on the hidden desktop in the battery; GOP_TEST_NO_UI=1 skips it."""
import io
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import types
import zipfile
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path[:0] = [ROOT, HERE, os.path.join(ROOT, "tools")]
os.chdir(ROOT)

FAILS = []


def check(cond, label):
    print(("  ok   " if cond else "  FAIL ") + label, flush=True)
    if not cond:
        FAILS.append(label)


TMP = Path(tempfile.mkdtemp(prefix="gop_r50_"))
os.environ["LOCALAPPDATA"] = str(TMP / "LocalAppData")
from core import app_settings  # noqa: E402
app_settings.SETTINGS_FILE = TMP / "settings.json"
import core.i18n as I18N  # noqa: E402
I18N._save_lang = lambda lang: None
I18N._current_lang = "de"

import signing_test_key as KEY  # noqa: E402
import technikcheck as TC  # noqa: E402
from core import crash_recovery as CR  # noqa: E402
from core import deps, errlog, hardware as H, health_report as HR, optimization_score as OS  # noqa: E402
from core import safe_json, tweak_fit as TF, tweak_presets as TP, tweak_prior as PR, tweak_runner as TR  # noqa: E402
from core import tweaks as T, update_sign as US, updater as UP  # noqa: E402
from core.nvtune_core import ProfileManager, ProfileSaveError, TuneProfile  # noqa: E402
from core.startup_loader import StartupLoader  # noqa: E402

NO_UI = bool(os.environ.get("GOP_TEST_NO_UI"))
WIN = os.name == "nt"
TEST = r"Software\GameOptimizerPro-Test50"

# ── 1. profiles and the crash flag ───────────────────────────────────────────
print("profiles: nothing is lost when a file can't be written, wrong values don't break the list")
pm = ProfileManager(str(TMP / "profiles"))
p = TuneProfile.from_dict({"name": "A", "core_offset_mhz": "abc", "power_limit_pct": "95", "to_dict": 1, "bench": "x",
                           "curve_points": [[900, 2500], ["x", 1], [1000, float("nan")], 5], "is_stable": 1, "notes": None})
check(p.core_offset_mhz == 0 and p.power_limit_pct == 95 and callable(p.to_dict) and p.bench == {} and p.notes == ""
      and p.is_stable is True and p.curve_points[0] == [900, 2500], f"wrong types keep the default: {p.curve_points}")
check(TuneProfile.from_dict(None).name == TuneProfile().name, "no data at all: an empty profile")
pm.save(TuneProfile(name="Alt", core_offset_mhz=100))
real_write = safe_json.write
safe_json.write = lambda *a, **k: False
try:
    try:
        pm.save(TuneProfile(name="Neu"))
        raised = False
    except ProfileSaveError as e:
        raised = "Neu" in str(e)
    ok, msg = pm.rename("Alt", "Umbenannt")
finally:
    safe_json.write = real_write
check(raised, "a profile that is not on disk afterwards raises an error with its name")
check(not ok and msg and pm.load("Alt") is not None and pm.load("Alt").core_offset_mhz == 100,
      "a rename that can't write the new file keeps the old one")
ok, _m = pm.rename("Alt", "Umbenannt")
check(ok and pm.exists("Umbenannt") and not pm.exists("Alt") and pm.load("Alt").name == "Umbenannt",
      "a normal rename still works, the old name leads to the new one")

cr = CR.CrashRecovery(str(TMP))
flag = cr._crash_flag
check(cr.crashed_last_run() is None, "no flag: no crash")
cr.set_tuning_active({"name": "X", "core_offset_mhz": 120})
check(cr.crashed_last_run() == {"name": "X", "core_offset_mhz": 120}, "a step was running: its values")
flag.write_bytes(b"\0" * 64)
check(cr.crashed_last_run() == {}, "a flag full of zeros (a hard freeze does that) is a crash, not 'no crash'")
TEXT = []
fake_ab = types.SimpleNamespace(available=False)
sl = StartupLoader.__new__(StartupLoader)
sl.cr, sl.ab = cr, fake_ab
check(sl.check_and_handle_crash(on_crash_detected=TEXT.append) and "kein stabiles Profil" in TEXT[0] and not flag.exists(),
      "... the start says so, also that nothing could be loaded, and clears the flag")
from core.nvtune_tuner import AutoTuner  # noqa: E402
tuner = AutoTuner.__new__(AutoTuner)
LOG = []
(TMP / "logs").mkdir(exist_ok=True)
tuner.pm, tuner._log_dir = pm, str(TMP / "logs")
tuner._log = lambda m, *a: LOG.append(m)
real_save = pm.save
pm.save = lambda prof: (_ for _ in ()).throw(ProfileSaveError("voll"))
ok = tuner._save_profile(TuneProfile(name="Ergebnis: 1", core_offset_mhz=77))
pm.save = real_save
rescue = TMP / "logs" / "rescue_Ergebnis_ 1.json"
check(ok is False and rescue.exists() and json.loads(rescue.read_text(encoding="utf-8"))["core_offset_mhz"] == 77
      and "rescue_" in LOG[0], "a tune whose profile can't be saved keeps the values in logs/ and says where")

# ── 2. Ryzen with two chiplets, little RAM ───────────────────────────────────
print("hardware: what does not suit this PC stays out of presets, score and drift")
YES = ["AMD Ryzen 9 7950X3D 16-Core Processor", "AMD Ryzen 9 7900X3D 12-Core Processor", "AMD Ryzen 9 9950X3D 16-Core Processor",
       "AMD Ryzen 9 9900X3D 12-Core Processor", "AMD Ryzen 9 9950X3D2 16-Core Processor", "AMD Ryzen 9 9950X 16-Core Processor",
       "AMD Ryzen 9 9900X 12-Core Processor", "AMD Ryzen 9 7945HX3D with Radeon Graphics", "AMD Ryzen 9 9955HX3D 16-Core Processor"]
NO = ["AMD Ryzen 7 9800X3D 8-Core Processor", "AMD Ryzen 7 7800X3D 8-Core Processor", "AMD Ryzen 5 7600X3D 6-Core Processor",
      "AMD Ryzen 9 7950X 16-Core Processor", "AMD Ryzen 9 5950X 16-Core Processor", "AMD Ryzen 7 5800X3D 8-Core Processor",
      "Intel(R) Core(TM) i9-9900X CPU @ 3.50GHz", "Intel(R) Core(TM) i9-14900K", "Unknown CPU", ""]
check(all(H.parks_cores(c) for c in YES), f"AMD parks cores on: {[c for c in YES if not H.parks_cores(c)] or 'all found'}")
check(not any(H.parks_cores(c) for c in NO), f"... not on one-chiplet, older and Intel CPUs: {[c for c in NO if H.parks_cores(c)]}")


def hw(cpu="AMD Ryzen 7 9800X3D", ram=32.0):
    return H.HardwareInfo(cpu_name=cpu, ram_total_gb=ram, is_nvidia=True, is_win11=True, os_build=26300, has_nvme=True)


DUAL, SINGLE = hw(YES[0]), hw()
CONFLICTS = {"ultimate_performance", "power_high", "disable_game_bar", "remove_xbox", "disable_bg_throttle", "disable_background_apps"}
found = {t.id for t in T.ALL_TWEAKS if TF.conflict(t.id, DUAL)}
check(found == CONFLICTS, f"two chiplets: power plans and everything that takes the Game Bar away {sorted(found ^ CONFLICTS)}")
check(not any(TF.conflict(t.id, SINGLE) for t in T.ALL_TWEAKS), "one chiplet, 32 GB: nothing speaks against any tweak")
check(TF.conflict("disable_memory_compression", hw(ram=8.0)) and not TF.conflict("disable_memory_compression", hw(ram=16.0))
      and not TF.conflict("disable_memory_compression", hw(ram=0)), "memory compression stays on below 16 GB (unknown = no objection)")
check("disable_game_bar" in OS.score_ids(SINGLE) and "disable_game_bar" not in OS.score_ids(DUAL),
      "the score doesn't count what this PC is better off without")
real_lang = I18N._current_lang
I18N._current_lang = "en"
check("two chiplets" in TF.conflict("power_high", DUAL), "the reason is there in English too")
I18N._current_lang = real_lang


class V:
    def verify_all(self, ids, expected):
        return {i: types.SimpleNamespace(error="", actual=False) for i in ids}


drifted, _sw = OS.check_applied(["ultimate_performance", "enable_game_mode"], DUAL, V())
check(drifted == ["enable_game_mode"], f"the drift dialog doesn't offer to bring the wrong power plan back: {drifted}")
drifted, _sw = OS.check_applied(["ultimate_performance", "enable_game_mode"], SINGLE, V())
check(set(drifted) == {"ultimate_performance", "enable_game_mode"}, "... on every other CPU it does")

good = {"cpu": YES[2], "plan": HR.BALANCED_PLAN, "gamebar": True, "policy": False, "gamemode": True, "vcache": True}
ln = HR._parking_line({"ccd": good})
check(ln and ln.severity == HR.OK and ln.value == "bereit", "health report: everything AMD asks for is there")
ln = HR._parking_line({"ccd": dict(good, plan="24673e4c-7810-4939-a5f8-85f2ddd31b1e", policy=True, vcache=False)})
check(ln.severity == HR.WARN and all(s in ln.note for s in ("Ausbalanciert", "Game Bar", "V-Cache")) and "Spielmodus" not in ln.note,
      f"... otherwise exactly what is missing: {ln.note}")
check(HR._parking_line({"ccd": dict(good, cpu=NO[0])}) is None and HR._parking_line({}) is None, "no line on any other CPU")
ln = HR._parking_line({"ccd": dict(good, cpu=YES[5], vcache=False)})
check(ln.severity == HR.OK, "a 9950X has no 3D cache driver and doesn't need one")
check("KB5127936" in HR._hvci_line({"hvci": {"known": True, "running": False}}).note
      and "Anti-Cheat" in HR._hvci_line({"hvci": {"known": True, "running": True}}).note, "memory integrity: anti-cheat is named")
check(not WIN or H.basic_info().cpu_name == H.cpu_name_from_registry() != "", "without WMI the CPU name comes from the registry")

# ── 3. signed updates ────────────────────────────────────────────────────────
print("updates: only what the maintainer signed is installed")
check(US.PUBLIC_N.bit_length() == 3072 and US.PUBLIC_N != KEY.N, "the app trusts a 3072-bit key, not the one of the tests")
REAL_N = US.PUBLIC_N
KEY.use()
FILES = {"GameOptimizerPro.py": b"# app\r\nprint(1)\r\n", "build.json": b'{"build": 60, "date": "2026-12-04"}',
         "core/x.py": b"X = 1\n", "tools/apply_update.py": b"# installer\n", ".github/workflows/ci.yml": b"on: push\n"}
SIG = KEY.sign(FILES)
H_ = {n: US.file_hash(c) for n, c in FILES.items()}


def refused(files, sig=SIG, build=60):
    try:
        US.verify(sig, files, build)
        return ""
    except US.SignatureError as e:
        return str(e) or "refused"


check(not refused(H_), "the signed files are accepted")
check(not refused({n: US.file_hash(c.replace(b"\r\n", b"\n")) for n, c in FILES.items()}), "... with other line endings too")
check("core/x.py" in refused(dict(H_, **{"core/x.py": US.file_hash(b"X = 2\n")})), "one changed byte: refused, the file is named")
check("core/evil.py" in refused(dict(H_, **{"core/evil.py": "0"})), "an extra file: refused")
check("core/x.py" in refused({n: h for n, h in H_.items() if n != "core/x.py"}), "a missing file: refused")
check(not refused(dict(H_, **{".github/workflows/ci.yml": "0"})), "the CI's own files are not part of an installed app")
check("60" in refused(H_, build=61), "an old release under a new number: refused")
d = json.loads(SIG)
check(refused(H_, json.dumps(dict(d, build=61)), 61) and refused(H_, json.dumps(dict(d, sig="00" * 256)))
      and refused(H_, json.dumps(dict(d, sig=d["sig"][:-2]))) and refused(H_, json.dumps(dict(d, sig="zz")))
      and refused(H_, "") and refused(H_, "{}") and refused(H_, "[1]"), "changed, shortened, broken or missing signature: refused")
US.PUBLIC_N = REAL_N
check(refused(H_), "signed with another key: refused")
KEY.use()
size = (KEY.N.bit_length() + 7) // 8
data = US.payload(60, {n: h for n, h in H_.items() if US.is_signed_path(n)})
loose = b"\x00\x01" + b"\xff" * 8 + b"\x00" + US._DIGEST_INFO + __import__("hashlib").sha256(data).digest()
loose += b"\x00" * (size - len(loose))
forged = pow(int.from_bytes(loose, "big"), KEY.D, KEY.N).to_bytes(size, "big").hex()
check(not US.signature_ok(data, forged), "a block with the hash in the wrong place (Bleichenbacher's forgery) is refused")


def make_zip(files, top="repo-main/"):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for n, c in files.items():
            z.writestr(top + n, c)
    return b.getvalue()


app = TMP / "app"
(app / "logs").mkdir(parents=True)
(app / "GameOptimizerPro.py").write_text("# old\n", encoding="utf-8")
(app / "build.json").write_text('{"build": 59}', encoding="utf-8")
signed = dict(FILES, **{US.SIG_FILE: SIG.encode()})
ok, msg = UP.download_and_stage(UP.BuildInfo(60), base=app, fetch=lambda u, t: make_zip(signed))
info = UP.pending(app)
check(ok and info and info["build"] == 60, f"download: signed update staged ({msg})")
(Path(info["dir"]) / "core" / "x.py").write_text("X = 3\n", encoding="utf-8")
check(UP.pending(app) is None and not (app / "logs" / "update").exists(), "changed while it was waiting for the next start: thrown away")
ok, msg = UP.download_and_stage(UP.BuildInfo(60), base=app, fetch=lambda u, t: make_zip(dict(signed, **{"core/x.py": b"import os\n"})))
check(not ok and isinstance(msg, UP.UnsignedUpdate) and "NICHT installiert" in msg and UP.pending(app) is None
      and not (app / "logs" / "update").exists(), "a changed download is refused and leaves nothing behind")
ok, msg = UP.download_and_stage(UP.BuildInfo(60), base=app, fetch=lambda u, t: make_zip(FILES))
check(not ok and isinstance(msg, UP.UnsignedUpdate), "a download without a signature is refused")
UP.download_and_stage(UP.BuildInfo(60), base=app, fetch=lambda u, t: make_zip(signed))
outside = TMP / "elsewhere"
shutil.copytree(UP.pending(app)["dir"], outside)
(app / "logs" / "update" / "pending.json").write_text(json.dumps({"build": 60, "dir": str(outside)}), encoding="utf-8")
check(UP.pending(app) is None, "a pending update from another folder is not started")
import apply_update  # noqa: E402
check(not any(r.parts[0] == ".github" for r in apply_update.files_of(outside)) and
      any(r.as_posix() == "core/x.py" for r in apply_update.files_of(outside)), "the installer leaves .github out")

import ui.update_flow as UF  # noqa: E402
WARN = []
UF.messagebox = types.SimpleNamespace(showwarning=lambda t, m, **k: WARN.append(m))
flow = UF.UpdateFlow(types.SimpleNamespace())
res = {"state": "error", "remote": UP.BuildInfo(60), "msg": UP.unsigned_text("x")}
flow._finish(res, False, None)
flow._finish(res, False, None)
check(len(WARN) == 1, "the automatic check says it once per build, not at every start")
flow._finish(res, True, None)
flow._finish({"state": "error", "remote": UP.BuildInfo(60), "msg": "offline"}, False, None)
check(len(WARN) == 2, "... a manual check always; other errors stay in the status line")

if shutil.which("git"):
    def git(cwd, *a):
        r = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "init.defaultBranch=main",
                            "-C", str(cwd), *a], capture_output=True, text=True, encoding="utf-8")
        if r.returncode:
            raise RuntimeError(f"git {a}: {r.stderr}")
        return r.stdout.strip()

    def commit(repo, files, msg):
        for n, c in files.items():
            (repo / n).parent.mkdir(parents=True, exist_ok=True)
            (repo / n).write_bytes(c)
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", msg)
        return git(repo, "rev-parse", "HEAD")

    src, clone = TMP / "src", TMP / "clone"
    src.mkdir()
    git(src, "init", "-q")
    first = commit(src, dict(FILES, **{"build.json": b'{"build": 59}'}), "59")
    subprocess.run(["git", "clone", "-q", str(src), str(clone)], check=True, capture_output=True)
    good_sha = commit(src, signed, "60")
    ok, msg = UP.git_pull(clone)
    check(ok and git(clone, "rev-parse", "HEAD") == good_sha and UP.local_build(clone).build == 60, f"git checkout: signed commit pulled {msg[:80]}")
    commit(src, {"build.json": b'{"build": 61}', "core/x.py": b"import evil\n"}, "61")
    ok, msg = UP.git_pull(clone)
    check(not ok and isinstance(msg, UP.UnsignedUpdate) and git(clone, "rev-parse", "HEAD") == good_sha
          and (clone / "core" / "x.py").read_bytes().strip() == b"X = 1", "... an unsigned commit never reaches the folder")
    import sign_update as SU  # noqa: E402
    git(src, "reset", "-q", "--hard", good_sha)
    check(SU.index_files(src).keys() == signed.keys() and SU.check(src) == 0, "sign_update check: the index matches")
    (src / "core" / "x.py").write_bytes(b"X = 4\n")
    git(src, "add", "core/x.py")
    check(SU.check(src) == 1, "... a staged change without a new signature is reported")
    ok, msg = UP.git_pull(TMP / "src")
    check(not ok and msg and not isinstance(msg, UP.UnsignedUpdate), "a repository without an upstream: git's message, no crash")
US.PUBLIC_N = REAL_N

# ── 4. revert puts back what was there ───────────────────────────────────────
print("revert: back to the values from before the tweak")
by_id = {t.id: t for t in T.ALL_TWEAKS}
check("reg|HKCU\\Control Panel\\Mouse|MouseThreshold1" in PR.targets(by_id["disable_mouse_accel"])
      and "svc|WSearch" in PR.targets(by_id["disable_search_indexing"]) and PR.targets(by_id["ultimate_performance"]) == ["plan"]
      and any(t.endswith("|GPU Priority") for t in PR.targets(by_id["mmcss_gaming"])), "what a revert sets is read from its script")
check(not PR.targets(by_id["dns_cloudflare"]) and not PR.targets(by_id["remove_xbox"]), "tweaks with their own copy, or without a revert: nothing")
check("UserDuckingPreference /f" in by_id["disable_audio_ducking"].revert_cmd and "/d 0" not in by_id["disable_audio_ducking"].revert_cmd,
      "audio ducking: the revert removes the value (0 would mean 'mute everything else')")
check("delayed-auto" in by_id["disable_search_indexing"].revert_cmd, "Windows Search goes back to the delayed start")

if WIN:
    import winreg

    def setv(name, val, kind=winreg.REG_DWORD, sub=TEST):
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, sub) as k:
            winreg.SetValueEx(k, name, 0, kind, val)

    def getv(name, sub=TEST):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, sub) as k:
                return winreg.QueryValueEx(k, name)
        except FileNotFoundError:
            return None

    KEYN = f'"HKCU\\{TEST}"'
    tw = T.Tweak(id="t50", name="t", desc="", category="Windows", group="x", risk="safe",
                 ps_command=f'reg add {KEYN} /v A /t REG_DWORD /d 9 /f; reg add {KEYN} /v "B c" /t REG_SZ /d neu /f; '
                            f'reg add {KEYN} /v C /t REG_DWORD /d 9 /f; reg add {KEYN} /v D /t REG_DWORD /d 9 /f',
                 revert_cmd=f'reg add {KEYN} /v A /t REG_DWORD /d 2 /f; reg add {KEYN} /v "B c" /t REG_SZ /d std /f; '
                            f'reg add {KEYN} /v C /t REG_DWORD /d 2 /f; reg add {KEYN} /v D /t REG_DWORD /d 2 /f')
    try:
        setv("A", 38)
        setv("B c", "eigenes ä", winreg.REG_EXPAND_SZ)
        setv("D", 9)                                     # already what the tweak sets
        runner = TR.TweakRunner(str(TMP / "run"))
        ok, out = runner.apply(tw)
        check(ok and getv("A")[0] == 9 and getv("C")[0] == 9, f"applied {out[:80] if not ok else ''}")
        before = json.loads((TMP / "run" / "tweak_before.json").read_text(encoding="utf-8"))["t50"]
        check(set(before) == {f"reg|HKCU\\{TEST}|{n}" for n in ("A", "B c", "C")}, f"remembered: what it changed, not D {sorted(before)}")
        runner.apply(tw)                                 # again (a drift): the first state still counts
        again = TR.TweakRunner(str(TMP / "run"))         # ... also after a restart of the app
        ok, _o = again.revert(tw)
        check(ok and getv("A") == (38, winreg.REG_DWORD) and getv("B c") == ("eigenes ä", winreg.REG_EXPAND_SZ) and getv("C") is None,
              f"reverted: the own values are back, what did not exist is gone {getv('A')} {getv('B c')} {getv('C')}")
        check(getv("D")[0] == 2, "a value that already was the tweak's is switched to the default, as before")
        check("t50" not in json.loads((TMP / "run" / "tweak_before.json").read_text(encoding="utf-8")) and not again.is_applied("t50"),
              "nothing is kept after the revert")
        setv("A", 38)
        failing = T.Tweak(id="t50", name="t", desc="", category="Windows", group="x", ps_command="exit 1", revert_cmd=tw.revert_cmd)
        again.apply(failing)
        check("t50" not in json.loads((TMP / "run" / "tweak_before.json").read_text(encoding="utf-8")), "a tweak that failed leaves no memory")
    finally:
        for sub in (TEST,):
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, sub)
            except OSError:
                pass
    check(getv("A") is None, "the scratch key is gone")

CMDS = []
real_run = PR.subprocess.run


def fake_run(cmd, **k):
    CMDS.append(cmd)
    out = b"GUID: 11111111-2222-3333-4444-555555555555 (Hersteller)\r\n" if "/L" in cmd or "/getactivescheme" in cmd else b""
    return types.SimpleNamespace(returncode=0, stdout=out, stderr=b"")


PR.subprocess = types.SimpleNamespace(run=fake_run, SubprocessError=subprocess.SubprocessError, CREATE_NO_WINDOW=0)
try:
    plan = PR.read("plan")
    PR.write("plan", plan)
    PR.write("plan", "99999999-2222-3333-4444-555555555555")
    PR.write("svc|WSearch", "delayed-auto")
    PR.write("svc|Gibtsnicht", None)
finally:
    PR.subprocess = subprocess
sets = [c for c in CMDS if "-setactive" in c]
check(plan == "11111111-2222-3333-4444-555555555555" and sets == [["powercfg", "-setactive", plan]],
      "power plan: the one from before, and only when it still exists")
check([c for c in CMDS if c[0] == "sc.exe"] == [["sc.exe", "config", "WSearch", "start=", "delayed-auto"]],
      "service: the start type from before; one that does not exist is left alone")

# ── 5. backup coverage, log file ─────────────────────────────────────────────
print("registry backup and log file")
check(TC.unbacked(T.ALL_TWEAKS) == [], f"every registry path a tweak writes is in the backup {TC.unbacked(T.ALL_TWEAKS)[:3]}")
alien = T.Tweak(id="alien", name="", desc="", category="", group="", ps_command='reg add "HKLM\\SOFTWARE\\Neu\\Ort" /v A /t REG_DWORD /d 1 /f')
check(len(TC.unbacked([alien])) == 1, "... a new one that is missing is found")
ld = TMP / "log"
ld.mkdir()
old, young = ld / "tweaks_20200101.log", ld / f"tweaks_{time.strftime('%Y%m%d', time.localtime(time.time() - 5 * 86400))}.log"
other = ld / "tune_20200101_000000.log"
for f in (old, young, other):
    f.write_text("x", encoding="utf-8")
root_handlers = list(logging.getLogger().handlers)
lg = TR.open_log(ld)
today = ld / f"tweaks_{time.strftime('%Y%m%d')}.log"
check(not today.exists() and not old.exists() and young.exists() and other.exists(),
      "no empty file per start; files older than 30 days go, the tune logs stay")
lg.info("Zeile ä")
logging.getLogger("gop.startup").warning("Start")
logging.getLogger("fremd").warning("fremdes Paket")
text = today.read_text(encoding="utf-8")
check("Zeile ä" in text and "Start" in text and "fremd" not in text and logging.getLogger().handlers == root_handlers,
      "tweaks and start-up write into it, other packages don't")
TR.open_log(TMP / "run")
check(sum(getattr(h, "_gop_tweak_log", False) for h in logging.getLogger("gop").handlers) == 1, "one log file at a time")

# ── 6. packages ──────────────────────────────────────────────────────────────
print("packages: a newer version is no reason not to start")
deps.SETUP_LOG = TMP / "setup.log"
real = deps.missing, deps._gui_install, deps._message
TRIES, MSG = [], []
deps._gui_install = lambda specs: (TRIES.append(list(specs)), (False, "getaddrinfo failed"))[1]
deps._message = lambda t, error=True: MSG.append(t)
try:
    deps.missing = lambda path=None, absent_only=False: [] if absent_only else ["Pillow>=13.0,<14"]
    check(deps.ensure() is True and len(TRIES) == 1 and not MSG, "offline, only an older version there: tried once, the app starts")
    check(deps.ensure() is True and len(TRIES) == 1, "... the next start the same day doesn't try again")
    os.utime(deps.SETUP_LOG, (time.time() - 90000,) * 2)
    check(deps.ensure() is True and len(TRIES) == 2, "... a day later it does")
    deps.missing = lambda path=None, absent_only=False: ["Pillow>=13.0,<14"]
    check(deps.ensure() is False and len(TRIES) == 3 and "internet" in MSG[-1].lower(), "a package that is missing altogether still stops the start")
finally:
    deps.missing, deps._gui_install, deps._message = real
check(any(s[1] == "Pillow" and s[2] == "13.0" for s in deps.requirements()) and deps.MIN_PYTHON == (3, 11), "Pillow from 13.0, Python from 3.11")
finder = Path("tools/find_python.cmd").read_text(encoding="utf-8", errors="replace")
check(finder.count("315 311") == 3, "the launcher also finds Python 3.15 and 3.11")

# ── 7. one language, one place ───────────────────────────────────────────────
print("English app: no German left over")
I18N._current_lang = "en"
from core import ab_profile as AB  # noqa: E402
check(AB.pick_gpu_file(["VEN_10DE&DEV_2704&SUBSYS_00000000&REV_A1&BUS_1&DEV_0&FN_0.cfg"])[1] == "the only NVIDIA profile file", "Afterburner file")
I18N._current_lang = "de"
src = Path("core/health_report.py").read_text(encoding="utf-8")
check('_tr("Unerwartete Neustarts", "Unexpected restarts")' in src, "health report")

from core import startup_control as SC  # noqa: E402
I18N._current_lang = "en"
check([x[0] for x in SC._startup_folders()] == ["Startup folder", "Startup folder (all users)"], "startup folders")
I18N._current_lang = "de"
check([x[0] for x in SC._startup_folders()] == ["Autostart-Ordner", "Autostart-Ordner (alle Nutzer)"], "... and in German")

# ── 7b. cleaner, services, 3DMark, network ───────────────────────────────────
print("cleaner: what a junction shows is not in the folder")
from core import network_test as NT, services as SV, system_cleaner as CL, threedmark as TM  # noqa: E402
box, outside, moved = TMP / "Temp", TMP / "Wichtig", TMP / "ZielTemp"
for d in (box / "alt" / "leer", outside / "sub", moved):
    d.mkdir(parents=True)
for f in (box / "a.tmp", box / "alt" / "b.tmp", outside / "foto.jpg", outside / "sub" / "brief.txt", moved / "c.tmp"):
    f.write_bytes(b"x" * 10)
if WIN:
    for link, target in ((box / "alt" / "link", outside), (TMP / "moved" / "Temp", moved)):
        link.parent.mkdir(exist_ok=True)
        subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True, creationflags=0x08000000)
    check((box / "alt" / "link" / "foto.jpg").exists(), "a real junction in the temp folder")
tg = [CL.CleanTarget(label="t", path=str(box), exists=True)]
CL.scan(tg)
check((tg[0].file_count, tg[0].bytes) == (2, 20), f"scan: only the two files that are really there ({tg[0].file_count}, {tg[0].bytes})")
res = CL.clean(tg)
check(res.files_deleted == 2 and (outside / "foto.jpg").exists() and (outside / "sub" / "brief.txt").exists(),
      f"clean: the files behind the junction are untouched ({res.files_deleted})")
check(box.is_dir() and not (box / "alt" / "leer").exists() and not (box / "a.tmp").exists(), "... empty folders are gone, the temp folder stays")
if WIN:
    res = CL.clean([CL.CleanTarget(label="t", path=str(TMP / "moved" / "Temp"), exists=True)])
    check(res.files_deleted == 1 and moved.is_dir(), "a temp folder that is a junction itself is cleaned")
check("os.walk" not in Path("core/system_cleaner.py").read_text(encoding="utf-8").replace("os.walk follows", ""), "no os.walk left there")

print("services: nothing is switched off without a note of how it was")
RAN = []
keep = SV._run_ps, SV._read_start, SV.STATE_FILE, safe_json.write
SV._run_ps = lambda script, timeout=120: (RAN.append(script), "\n".join(f"{n}|OK|" for n in ("SysMain", "WSearch") if f"'{n}'" in script))[1]
SV._read_start = lambda name: (2, True)
SV.STATE_FILE = TMP / "svc_state.json"
try:
    safe_json.write = lambda *a, **k: False
    r = SV.disable(["SysMain"])
    check(not RAN and r["SysMain"][0] is False and "nichts geändert" in r["SysMain"][1], f"the note can't be written: nothing is changed {r}")
    safe_json.write = keep[3]
    r = SV.disable(["SysMain"])
    check(len(RAN) == 1 and r["SysMain"][0] and SV.load_state()["SysMain"]["start"] == 2, "otherwise noted and switched off")
    safe_json.write = lambda *a, **k: False
    r = SV.disable(["SysMain"])
    check(len(RAN) == 2 and r["SysMain"][0], "already noted: no new note needed")
finally:
    SV._run_ps, SV._read_start, SV.STATE_FILE, safe_json.write = keep

real_docs = TM._documents
TM._documents = lambda: str(TMP / "OneDrive" / "Dokumente")
dirs = TM.result_dirs()
check(str(TMP / "OneDrive" / "Dokumente" / "3DMark") in dirs and len(dirs) == 3, "3DMark results are also found when Documents was moved")
TM._documents = lambda: os.path.join(os.environ.get("USERPROFILE") or os.path.expanduser("~"), "Documents")
check(len(TM.result_dirs()) == 2, "... and looked up once when it was not")
TM._documents = real_docs
check("RouteMetric + $_.InterfaceMetric" in Path(NT.__file__).read_text(encoding="utf-8"), "gateway: both metrics count, as in Windows")

# ── 7c. tweaks: honest, and back to exactly what it was ──────────────────────
print("tweaks: two retired, complete reverts")
check(TC.not_undone(T.ALL_TWEAKS) == [], f"every revert names everything its tweak wrote {TC.not_undone(T.ALL_TWEAKS)[:3]}")
half = T.Tweak(id="half", name="", desc="", category="", group="",
               ps_command='reg add "HKLM\\SOFTWARE\\A" /v X /t REG_DWORD /d 1 /f\nreg add "HKLM\\SOFTWARE\\B" /v X /t REG_DWORD /d 1 /f\n'
                          'Set-Service Foo -StartupType Disabled\nSet-ItemProperty $p -Name Bar -Value 1',
               revert_cmd='reg delete "HKLM\\SOFTWARE\\A" /v X /f')
check(len(TC.not_undone([half])) == 3, f"... the same value in another key, a service and a property are found {TC.not_undone([half])}")
in_presets = {i for p in TP.BUILTIN_PRESETS for i in p.tweak_ids} | set(TP.get_all_safe_ids())
for gone in ("disable_hpet", "cpu_priority_games"):
    check(T.get_by_id(gone) is None and gone in T.RETIRED_TWEAKS and gone not in in_presets, f"{gone}: retired, with a clean-up")
check(not {"disable_fullscreen_opt", "disable_lso", "amd_disable_ulps"} & in_presets
      and not {"disable_fullscreen_opt", "disable_lso", "amd_disable_ulps"} & set(OS.score_ids(hw())),
      "what only helps in single cases is in no preset and not in the score")


def ps(script):
    r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=0x08000000)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


if WIN:
    def drop(sub):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, sub) as k:
                kids = [winreg.EnumKey(k, i) for i in range(winreg.QueryInfoKey(k)[0])]
        except OSError:
            return
        for c in kids:
            drop(sub + "\\" + c)
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, sub)

    from core.tweak_verifier import VERIFY_MAP
    ENUM, STORE = TEST + "\\Enum", TEST + "\\Store"
    MSI = "\\Device Parameters\\Interrupt Management\\MessageSignaledInterruptProperties"
    STUB = ("function Get-CimInstance { [pscustomobject]@{PNPDeviceID='PCI\\A\\1';Name='Karte A'}; [pscustomobject]@{PNPDeviceID='PCI\\B\\2';Name='Karte B'}; "
            "[pscustomobject]@{PNPDeviceID='PCI\\C\\3';Name='Karte C'}; [pscustomobject]@{PNPDeviceID='ROOT\\D\\4';Name='Virtuell'} }; ")

    def scratch(cmd):
        return (cmd.replace("::LocalMachine", "::CurrentUser").replace("SYSTEM\\CurrentControlSet\\Enum", ENUM)
                .replace("SOFTWARE\\GameOptimizerPro", STORE).replace("HKLM:", "HKCU:"))

    def msi():
        return [getv("MSISupported", ENUM + "\\" + d + MSI) for d in ("PCI\\A\\1", "PCI\\B\\2", "PCI\\C\\3", "ROOT\\D\\4")]

    t = T.get_by_id("enable_msi_mode")
    try:
        setv("MSISupported", 1, sub=ENUM + "\\PCI\\A\\1" + MSI)             # set by the driver
        setv("MSISupported", 0, sub=ENUM + "\\PCI\\B\\2" + MSI)
        on = lambda: ps(STUB + scratch(VERIFY_MAP["enable_msi_mode"]))[1].strip()  # noqa: E731
        check(on() == "0", "interrupts: one card without it -> not active")
        rc, out = ps(STUB + scratch(t.ps_command))
        check(rc == 0 and [v and v[0] for v in msi()] == [1, 1, 1, None] and on() == "1", f"every graphics card, no virtual one {msi()} {out[:120]}")
        ps(STUB + scratch(t.ps_command))                                        # again: the first state still counts
        rc, out = ps(STUB + scratch(t.revert_cmd))
        check(rc == 0 and [v and v[0] for v in msi()] == [1, 0, None, None], f"back: the driver's own value stays, the rest as before {msi()} {out[:120]}")
        rc, out = ps(STUB + scratch(t.revert_cmd))
        check(rc == 0 and [v and v[0] for v in msi()] == [1, 0, None, None] and out.strip(), "a second revert changes nothing and says why")

        t = T.get_by_id("disable_lso")
        LSO = ("$global:log=@(); function Get-NetAdapter { [pscustomobject]@{Name='LAN';Status='Up';InterfaceGuid='{1}'}; "
               "[pscustomobject]@{Name='WLAN';Status='Up';InterfaceGuid='{2}'}; [pscustomobject]@{Name='Aus';Status='Disabled';InterfaceGuid='{3}'} }; "
               "function Get-NetAdapterLso { param($Name) if($Name -eq 'LAN'){ [pscustomobject]@{IPv4Enabled=$true;IPv6Enabled=$true} } "
               "else { [pscustomobject]@{IPv4Enabled=$false;IPv6Enabled=$false} } }; "
               "function Disable-NetAdapterLso { param($Name) [Console]::WriteLine('off '+$Name) }; "
               "function Enable-NetAdapterLso { param($Name) [Console]::WriteLine('on '+$Name) }; "
               "function Set-NetAdapterLso { param($Name,$IPv4Enabled,$IPv6Enabled) [Console]::WriteLine('set '+$Name) }; ")
        rc, out = ps(LSO + scratch(t.ps_command))
        check(rc == 0 and out.split("\n")[0].strip() == "off LAN" and getv("LSO|{1}", STORE + "\\NicOrig")[0] == "1|1"
              and getv("LSO|{2}", STORE + "\\NicOrig")[0] == "0|0", f"LSO: noted per adapter, switched off {out!r}")
        rc, out = ps(LSO + scratch(t.revert_cmd))
        check(rc == 0 and out.split() == ["on", "LAN"] and getv("LSO|{1}", STORE + "\\NicOrig") is None, f"back on only where it was on {out!r}")
        rc, out = ps(LSO + scratch(t.revert_cmd))
        check(out.split() == ["on", "LAN", "on", "WLAN"], f"applied by an older version (no note): on for every connected adapter {out!r}")

        sched = T.RETIRED_TWEAKS["cpu_priority_games"][2].replace("HKLM:\\SYSTEM\\CurrentControlSet\\Control\\PriorityControl", "HKCU:\\" + TEST)
        got = []
        for v in (26, 38):
            setv("Win32PrioritySeparation", v)
            ps(sched)
            got.append(getv("Win32PrioritySeparation")[0])
        check(got == [2, 38], f"scheduler value: 26 goes back to Windows' default, anything else is not ours {got}")
        boot = ("function bcdedit { [Console]::WriteLine(($args -join ' ')); $global:LASTEXITCODE=0; if($args[0] -eq '/enum'){ 'OUT' } }; "
                + T.RETIRED_TWEAKS["disable_hpet"][2])
        rc, out = ps(boot.replace("'OUT'", "'path  \\Windows'"))
        check(rc == 0 and "/deletevalue useplatformtick" in out and "/deletevalue disabledynamictick" in out, "boot options: both removed")
        check(ps(boot.replace("'OUT'", "'disabledynamictick   Yes'"))[0] == 1, "... still there: reported, stays on the list")

        gm = T.get_by_id("enable_game_mode")
        local = lambda c: c.replace("HKCU\\Software\\Microsoft\\GameBar", "HKCU\\" + TEST).replace(  # noqa: E731
            "HKCU:\\Software\\Microsoft\\GameBar", "HKCU:\\" + TEST)
        ps(local(gm.ps_command))
        a = getv("AutoGameModeEnabled")
        ps(local(gm.revert_cmd))
        check(a[0] == 1 and getv("AutoGameModeEnabled") is None and ps(local(VERIFY_MAP["enable_game_mode"]))[1].strip() == "1",
              "game mode: revert goes back to Windows' default, which is on")
        setv("AutoGameModeEnabled", 0)
        check(ps(local(VERIFY_MAP["enable_game_mode"]))[1].strip() == "0", "... switched off by hand: not active")

        tele = T.get_by_id("disable_telemetry")
        own = types.SimpleNamespace(id="disable_telemetry", timeout_s=60, name="t", ps_command="", revert_cmd="")
        for at in ("ps_command", "revert_cmd"):
            setattr(own, at, "function Set-Service {}; function Stop-Service {}; function Start-Service {}; " + getattr(tele, at)
                    .replace("HKLM\\SOFTWARE\\Policies\\Microsoft\\Windows\\DataCollection", "HKCU\\" + TEST + "\\P1")
                    .replace("HKLM\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Policies\\DataCollection", "HKCU\\" + TEST + "\\P2"))
        own.revert_cmd = own.revert_cmd.replace("Set-Service DiagTrack", "Set-Service -x DiagTrack").replace("Set-Service dmwapp", "Set-Service -x dmwapp")
        setv("AllowTelemetry", 1, sub=TEST + "\\P1")
        run = TR.TweakRunner(str(TMP / "tele"))
        run.apply(own)
        mid = getv("AllowTelemetry", TEST + "\\P1"), getv("AllowTelemetry", TEST + "\\P2")
        ok, out = run.revert(own)
        check(ok and mid[0][0] == mid[1][0] == 0 and getv("AllowTelemetry", TEST + "\\P1")[0] == 1 and getv("AllowTelemetry", TEST + "\\P2") is None,
              f"telemetry: both policies back — the one that was there with its own value {out[:100]}")
    finally:
        drop(TEST)
    check(getv("AutoGameModeEnabled") is None, "the scratch keys are gone")

# ── 8. the optimizer page ────────────────────────────────────────────────────
if NO_UI:
    print("  (window part skipped: GOP_TEST_NO_UI)")
else:
    print("optimizer page: the reason is shown, presets leave it out, by hand it asks")
    import customtkinter as ctk
    import ui.tab_optimizer as TO
    ASK, INFO = [], []
    TO.messagebox = types.SimpleNamespace(askyesno=lambda t, m, **k: (ASK.append(m), False)[1],
                                          showinfo=lambda t, m="", **k: INFO.append(m),
                                          showwarning=lambda *a, **k: None, showerror=lambda *a, **k: None)
    TO.OptimizerTab._live_verify = lambda self: None
    cls = next(c for n, c in vars(TO).items() if isinstance(c, type) and hasattr(c, "_apply_preset"))
    cls._live_verify = lambda self: None
    win = ctk.CTk()
    win.attributes("-alpha", 0.0)
    win.geometry("1100x720")

    def build(hwinfo):
        run = TR.TweakRunner(str(TMP / f"ui{len(os.listdir(TMP))}"))
        import inspect
        kw = {n: None for n, q in list(inspect.signature(cls.__init__).parameters.items())[4:] if q.default is inspect.Parameter.empty}
        page = cls(win, run, hwinfo, **kw)
        page.pack(fill="both", expand=True)
        win.update()
        return page

    def texts(w):
        out = []
        for c in w.winfo_children():
            try:
                out.append(str(c.cget("text")))
            except Exception:
                pass
            out += texts(c)
        return out

    page = build(DUAL)
    shown = {t.id: "\n".join(texts(row)) for key in page._rows for kind, row, t in page._rows[key] if kind == "row"}
    if not shown:
        for key in ("windows", "gaming", "network", "audio"):
            page._show_section(key)
            win.update()
        shown = {t.id: "\n".join(texts(row)) for key in page._rows for kind, row, t in page._rows[key] if kind == "row"}
    marked = {i for i, s in shown.items() if "nicht für diesen PC" in s}
    check(marked == CONFLICTS and "zwei Chiplets" in shown["power_high"], f"badge and reason on exactly these rows {sorted(marked ^ CONFLICTS)}")
    page._apply_preset(TP.get_preset("gaming"))
    q = ASK[-1]
    check("Bleibt auf diesem PC weg" in q and "zwei Chiplets" in q and re.search(r"\n(\d+) Tweak", q), "the preset question names what stays out and why")
    n_dual = int(re.search(r"\n(\d+) Tweak", q).group(1))
    page._deselect_all()
    page._vars["power_high"].set(True)
    page._apply_selected()
    check("nicht empfohlen" in ASK[-1] and "Ausbalanciert" in ASK[-1], "applied by hand: the question warns")
    page._select_all()
    check(not any(page._vars[i].get() for i in CONFLICTS if i in page._vars), "'select all' leaves them out")
    page.destroy()
    page = build(SINGLE)
    page._apply_preset(TP.get_preset("gaming"))
    n_single = int(re.search(r"\n(\d+) Tweak", ASK[-1]).group(1))
    check("Bleibt auf diesem PC weg" not in ASK[-1] and n_single == n_dual + 2, f"on every other CPU the preset is complete ({n_dual} / {n_single})")
    page.after(30, lambda: ASK.append("job of a page that is gone"))
    ERR = []
    win.report_callback_exception = lambda *a: ERR.append(str(a[1]))
    page.destroy()
    end = time.time() + 0.4
    while time.time() < end:
        win.update()
        time.sleep(0.01)
    check(not ERR and "gone" not in ASK[-1], f"a page that is closed takes its timers with it {ERR[:2]}")
    win.destroy()

logging.getLogger("gop").handlers.clear()
shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{len(FAILS)} failure(s)")
for f in FAILS:
    print("  -", f)
sys.exit(1 if FAILS else 0)
