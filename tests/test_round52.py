"""Round 52 — security check: two gaps found and closed.

  * A GPU profile tuned on ANOTHER graphics card (an imported export) went into an Afterburner slot or became
    the tray default without a word. What was stable there can mean artifacts or a black screen here: the app
    now names both cards and asks first, "no" is the default. Same card (any spelling) or no card noted: no
    question.
  * An update zip that unpacks to far more than a release (a "zip bomb") is refused before anything is
    unpacked or tested — it would have filled the disk before the signature check could refuse it. A real
    release is far below the limits.

Nothing on the real system is changed: no Afterburner, no download (stand-ins), temp folders only. No window
is opened, so the suite also runs in the CI."""
import io
import os
import shutil
import subprocess
import sys
import tempfile
import types
import zipfile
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


TMP = Path(tempfile.mkdtemp(prefix="gop_r52_"))
from core import app_settings  # noqa: E402
app_settings.SETTINGS_FILE = TMP / "settings.json"
import core.i18n as I18N  # noqa: E402
I18N._save_lang = lambda lang: None
I18N._current_lang = "de"

import core.updater as UP  # noqa: E402
import ui.tab_gpu as TG  # noqa: E402
from core.nvtune_core import TuneProfile  # noqa: E402

# ── a profile from another graphics card ──────────────────────────────────────
print("a profile from another graphics card")
ASK, ANSWER = [], [False]
TG.messagebox = types.SimpleNamespace(
    askyesno=lambda t, m, **k: (ASK.append((t, m, k)), ANSWER[0])[1],
    askyesnocancel=lambda t, m, **k: (ASK.append((t, m, k)), ANSWER[0])[1],
    showinfo=lambda *a, **k: None, showwarning=lambda *a, **k: None, showerror=lambda *a, **k: None)
Tab = TG.GpuTunerTab
HERE_GPU = "NVIDIA GeForce RTX 9999"
RAN, TRAY = [], []


def page(gpu=HERE_GPU):
    pg = types.SimpleNamespace()
    pg._learned_gpu = lambda: gpu
    pg._other_gpu_ok = lambda p: Tab._other_gpu_ok(pg, p)
    pg.pm = types.SimpleNamespace(safer_version=lambda name: None, load=lambda name: None,
                                  set_tray_default=lambda p: TRAY.append(p.name))
    pg._run_ab = lambda work, done: RAN.append(work) or False
    pg.lbl_detail = types.SimpleNamespace(config=lambda **k: None)
    pg.tree = types.SimpleNamespace(selection=lambda: ["P"])
    return pg


mine = TuneProfile(name="Mine", core_offset_mhz=120, mem_offset_mhz=800, gpu_name=HERE_GPU)
other = TuneProfile(name="Fremd", core_offset_mhz=180, mem_offset_mhz=1500, gpu_name="NVIDIA GeForce RTX 1234")
unknown = TuneProfile(name="Alt", core_offset_mhz=60)

check(Tab._other_gpu_ok(page(), mine) and not ASK, "same card: no question")
check(Tab._other_gpu_ok(page(), TuneProfile(name="M", gpu_name="  nvidia geforce rtx 9999 ")) and not ASK,
      "... in any spelling")
check(Tab._other_gpu_ok(page(), unknown) and Tab._other_gpu_ok(page(""), other) and not ASK,
      "no card noted, or this card not readable: no question")
ANSWER[0] = False
check(not Tab._other_gpu_ok(page(), other) and len(ASK) == 1, "another card: asks, 'no' stops it")
t, m, k = ASK[-1]
check("RTX 1234" in m and HERE_GPU in m and "schwarzen Bildschirm" in m and k.get("default") == "no"
      and k.get("icon") == "warning", "the question names both cards and the risk; 'no' is the default")
ANSWER[0] = True
check(Tab._other_gpu_ok(page(), other), "'yes' lets it through")

ASK.clear()
ANSWER[0] = False
Tab._export_to_slot(page(), other, 2, "x")
check(len(ASK) == 1 and not RAN, "into an Afterburner slot: 'no' writes nothing, no second question")
ANSWER[0] = True
Tab._export_to_slot(page(), other, 2, "x")
check(len(ASK) == 3 and len(RAN) == 1, "'yes' goes on to the usual question and writes")
ASK.clear()
RAN.clear()
Tab._export_to_slot(page(), mine, 2, "x")
check(len(ASK) == 1 and len(RAN) == 1, "own profile: only the usual question, as before")

ASK.clear()
pg = page()
pg.pm.load = lambda name: other
ANSWER[0] = False
Tab._set_tray_default(pg)
check(len(ASK) == 1 and not TRAY, "tray default: 'no' leaves it")
ANSWER[0] = True
Tab._set_tray_default(pg)
check(TRAY == ["Fremd"], "... 'yes' sets it")

I18N._current_lang = "en"
ASK.clear()
ANSWER[0] = False
Tab._other_gpu_ok(page(), other)
check("black screen" in ASK[-1][1] and "Bildschirm" not in ASK[-1][1], "English app: an English question")
I18N._current_lang = "de"

# ── an update zip that unpacks to too much ───────────────────────────────────
print("an update zip that unpacks to too much")


def make_zip(files: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in files.items():
            zf.writestr(name, data)
    return buf.getvalue()


app = TMP / "app"
app.mkdir()
TESTED = []
real_testzip = zipfile.ZipFile.testzip
zipfile.ZipFile.testzip = lambda self: TESTED.append(1) or real_testzip(self)

big = make_zip({"r/GameOptimizerPro.py": b"", "r/tools/apply_update.py": b"", "r/zeros.bin": b"\0" * 4000})
check(len(big) < 1000, "the test zip is small, its content is not")
old = UP.MAX_UNPACKED_BYTES
UP.MAX_UNPACKED_BYTES = 3000
ok, msg = UP.download_and_stage(UP.BuildInfo(70), base=app, fetch=lambda u, t: big)
UP.MAX_UNPACKED_BYTES = old
check(not ok and "zu viel" in msg and not TESTED and not (app / "logs" / "update" / "new").exists(),
      "too much unpacked: refused before anything is tested or unpacked")

many = make_zip({f"r/f{i}.txt": b"" for i in range(UP.MAX_FILES + 1)})
ok, msg = UP.download_and_stage(UP.BuildInfo(70), base=app, fetch=lambda u, t: many)
check(not ok and "zu viel" in msg and not (app / "logs" / "update" / "new").exists(), "too many files: refused")

normal = make_zip({"r/build.json": b'{"build": 70}', "r/zeros.bin": b"\0" * 4000})
TESTED.clear()
ok, msg = UP.download_and_stage(UP.BuildInfo(70), base=app, fetch=lambda u, t: normal)
check(not ok and "unvollständig" in msg and TESTED, "a normal zip passes the limit (stops later: no program files)")
zipfile.ZipFile.testzip = real_testzip

try:
    rel = subprocess.run(["git", "archive", "--format=zip", "HEAD"], capture_output=True, timeout=60).stdout
except (OSError, subprocess.SubprocessError):
    rel = b""
if rel:
    with zipfile.ZipFile(io.BytesIO(rel)) as zf:
        n, size = len(zf.infolist()), sum(i.file_size for i in zf.infolist())
        try:
            UP._check_size(zf)
            fine = True
        except ValueError:
            fine = False
    check(fine and n * 5 < UP.MAX_FILES and size * 20 < UP.MAX_UNPACKED_BYTES,
          f"this release ({n} files, {size // 1024} KB) is far below the limits")
else:
    print("  (no git here: release size not checked)")

shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{len(FAILS)} failure(s)")
for f in FAILS:
    print("  -", f)
sys.exit(1 if FAILS else 0)
