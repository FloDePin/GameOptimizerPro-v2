"""Round 51 — one tweak can be taken back on its own.

The optimizer page only had "Revert all": whoever wanted to undo a single tweak had to undo every other one
too. Every tweak this app applied now has its own "Revert" in its row:

  * shown only for tweaks the app applied (never for what Windows or the user had set) and that have a revert,
  * asks first, makes a registry backup, runs only this tweak's revert, forgets only this one,
  * a failed revert stays applied; nothing starts while another batch runs.
  * After "Revert all" the boxes are empty: they stayed ticked, and the next "Apply selected" applied everything again.

Nothing on the real system is changed: no PowerShell script runs (stand-in), the state is in a temp folder. The
windows are invisible and, in the battery, on the hidden desktop. GOP_TEST_NO_UI=1 skips the suite."""
import json
import os
import shutil
import sys
import tempfile
import time
import types
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path[:0] = [ROOT, HERE]
os.chdir(ROOT)
if os.environ.get("GOP_TEST_NO_UI"):
    print("  (needs windows: skipped)")
    sys.exit(2)

FAILS = []


def check(cond, label):
    print(("  ok   " if cond else "  FAIL ") + label, flush=True)
    if not cond:
        FAILS.append(label)


TMP = Path(tempfile.mkdtemp(prefix="gop_r51_"))
from core import app_settings  # noqa: E402
app_settings.SETTINGS_FILE = TMP / "settings.json"
import core.i18n as I18N  # noqa: E402
I18N._save_lang = lambda lang: None
I18N._current_lang = "de"

import customtkinter as ctk  # noqa: E402
import ui.tab_optimizer as TO  # noqa: E402
from core import tweak_runner as TR  # noqa: E402
from core.tweaks import ALL_TWEAKS, get_by_id  # noqa: E402

RAN, FAIL_FOR, BACKUPS, ASK, INFO = [], set(), [], [], []
YES = [True]


def fake_ps(command, timeout=60):
    tid = next((t.id for t in ALL_TWEAKS if (t.revert_cmd or "").strip() == command), "?" + command[:40])
    RAN.append(tid)
    return (False, "Zugriff verweigert") if tid in FAIL_FOR else (True, "ok")


TR.TweakRunner._run_ps = staticmethod(fake_ps)
TR.TweakRunner.backup_registry = lambda self, label="Backup": BACKUPS.append(label)
TO.messagebox = types.SimpleNamespace(askyesno=lambda t, m, **k: (ASK.append(m), YES[0])[1],
                                      showinfo=lambda t, m="", **k: INFO.append(m),
                                      showwarning=lambda *a, **k: None, showerror=lambda *a, **k: None)
TO.game_profiles = types.SimpleNamespace(list_profiles=lambda: [], GameProfileError=OSError, is_running=lambda *a: False)
cls = next(c for n, c in vars(TO).items() if isinstance(c, type) and hasattr(c, "_apply_preset"))
cls._live_verify = lambda self: self._update_dots()          # no look at the real system

ONE, TWO, BAD = "show_file_extensions", "disable_mouse_accel", "disable_write_cache_flush"
NOREV = "flush_dns"
LOGS = TMP / "logs"
LOGS.mkdir()
run = TR.TweakRunner(str(LOGS))
for i in (ONE, TWO, BAD, NOREV):
    run._applied[i] = "2026-01-01T00:00:00"
run._save_state()

win = ctk.CTk()
win.attributes("-alpha", 0.0)
win.geometry("1100x720")


def loop_until(cond, secs=10.0):
    """The real main loop (worker threads hand over with after()) until cond() or the time is up."""
    end = time.time() + secs

    def tick():
        if cond() or time.time() > end:
            win.quit()
        else:
            win.after(30, tick)
    win.after(30, tick)
    win.mainloop()
    return cond()


start = time.time()
loop_until(lambda: time.time() > start + 0.1)
import inspect  # noqa: E402
kw = {n: None for n, q in list(inspect.signature(cls.__init__).parameters.items())[4:] if q.default is inspect.Parameter.empty}
page = cls(win, run, None, **kw)
page.pack(fill="both", expand=True)
page._show_section("windows")
page.set_all_groups("windows", True)
win.update()


def shown(tid):
    w = page._revert_links.get(tid)
    return bool(w is not None and w.winfo_manager())


def saved():
    return set(json.loads((LOGS / "applied_tweaks.json").read_text(encoding="utf-8")))


def idle():
    return not page._batch_running


print("the button is there where it makes sense")
no_rev = {t.id for t in ALL_TWEAKS if not (t.revert_cmd or "").strip()}
check(set(page._revert_links) == set(page._vars) - no_rev and NOREV not in page._revert_links, "every tweak with a revert has one, one-time actions don't")
check({i for i in page._revert_links if shown(i)} == {ONE, TWO, BAD}, "shown only for what this app applied")
page._verify_states = {i: True for i in page._vars}
page._update_dots()
check({i for i in page._revert_links if shown(i)} == {ONE, TWO, BAD}, "... not for what is active without the app")
w = page._revert_links[ONE]
check("Zurücksetzen" in w.cget("text") and str(w.cget("cursor")) == "hand2" and w.bind("<Button-1>"), "it can be clicked and says what it does")

row = next(r for kind, r, t in page._rows["windows"] if kind == "row" and t.id == ONE)
x, y = w.winfo_rootx() - row.winfo_rootx(), w.winfo_rooty() - row.winfo_rooty()
check(w.winfo_ismapped() and w.winfo_width() > 40 and 0 <= x and x + w.winfo_width() <= row.winfo_width()
      and 0 <= y and y + w.winfo_height() <= row.winfo_height(), "it fits into its row")

print("one tweak, nothing else")
YES[0] = False
page._revert_single(get_by_id(ONE))
check(idle() and not RAN and not BACKUPS and run.is_applied(ONE) and "Alle anderen Tweaks bleiben" in ASK[-1], "it asks first; 'no' changes nothing")
YES[0] = True
win.update()
w.event_generate("<Button-1>")
check(loop_until(lambda: idle() and not shown(ONE)), "a click reverts it and the button is gone")
check(RAN == [ONE] and BACKUPS == ["PreRevert"], f"only its own script ran, after a registry backup {RAN} {BACKUPS}")
check(saved() == {TWO, BAD, NOREV} and not page._vars[ONE].get(), "only this one is forgotten, its box is empty")
check(page._vars[TWO].get() and shown(TWO), "the others are as they were")
page._revert_single(get_by_id(ONE))
check(RAN == [ONE], "a second click on a tweak that is gone does nothing")

print("when it does not work, or something else is running")
FAIL_FOR.add(BAD)
page._revert_single(get_by_id(BAD))
check(("Neustart" in ASK[-1]) == bool(get_by_id(BAD).requires_reboot), "the question names the restart when one is needed")
check(loop_until(idle) and run.is_applied(BAD) and BAD in saved() and page._vars[BAD].get() and shown(BAD), "a failed revert stays applied and can be tried again")
n_ask, n_run = len(ASK), len(RAN)
page._batch_running = True
page._revert_single(get_by_id(TWO))
check(len(ASK) == n_ask and len(RAN) == n_run and INFO and "Bitte warten" in INFO[-1], "nothing starts while another batch runs")
page._batch_running = False

run._applied["remove_copilot"] = "2026-01-01T00:00:00"
YES[0] = False
page._revert_single(get_by_id("remove_copilot"))
check("Entfernte Apps kommen dadurch nicht zurück" in ASK[-1], "an app removal: the question says that the app does not come back")
del run._applied["remove_copilot"]
YES[0] = True

print("revert all")
page._revert_all()
check(loop_until(lambda: idle() and not page._vars[TWO].get()), "the boxes are empty afterwards")
check(saved() == {BAD, NOREV} and page._vars[BAD].get(), "what could not be reverted stays ticked and noted")
page._vars[BAD].set(False)
page._apply_selected()
check("Keine neuen Tweaks" in INFO[-1], "'apply selected' right after it has nothing to apply again")

I18N._current_lang = "en"
page.destroy()
page = cls(win, run, None, **kw)
check(all("Revert" in x.cget("text") for x in page._revert_links.values()), "English app: 'Revert'")
page._revert_single(get_by_id(BAD))
check("Every other tweak stays" in ASK[-1] and "Zurück" not in ASK[-1] and loop_until(idle), "... and an English question")
page.destroy()
win.destroy()

import logging  # noqa: E402
for h in list(logging.getLogger("gop").handlers):
    h.close()
    logging.getLogger("gop").removeHandler(h)
shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{len(FAILS)} failure(s)")
for f in FAILS:
    print("  -", f)
sys.exit(1 if FAILS else 0)
