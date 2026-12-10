"""Round 53 — Python 3.14 is the Python the app offers and is tested with.

  * Python 3.12 and 3.13 only get security fixes as source code now — python.org builds no Windows installers
    for them any more. 3.14 has Windows wheels for every package the app needs. The launcher's first start
    offers 3.14 (winget, asks first), the messages of the package setup name 3.14, the CI runs on 3.14.
  * An installed 3.12 or 3.13 keeps working: the launcher still finds them, the lowest version stays 3.11.
  * Every source compiles without a warning on the running Python (3.14 warns about more, e.g. a "return"
    inside "finally").

Reads files only — nothing is installed, no window is opened, so the suite also runs in the CI."""
import os
import re
import sys
import warnings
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


def text(rel: str) -> str:
    return (Path(ROOT) / rel).read_text(encoding="utf-8")


OFFER = "3.14"

# ── launcher: what it offers, what it still finds ─────────────────────────────────────────────────
fp = text("tools/find_python.cmd")
offer = fp[fp.index("\n:offer\n"):]          # the label, not "call :offer"
check(offer.count(f"--id Python.Python.{OFFER} ") == 2 and "Python.Python.3.12" not in fp,
      f"the first start installs Python {OFFER} with winget (both tries)")
check(f"Install Python {OFFER} automatically now?" in offer and f"Python {OFFER} jetzt automatisch installieren?" in offer
      and f"Installing Python {OFFER}" in offer and "3.12" not in offer, f"the question names {OFFER} (EN and DE)")
order = re.findall(r"for %%V in \(([^)]*)\)", fp)
check(len(order) == 4 and all(o.split()[0] in ("314", "3.14") for o in order)
      and all(("312" in o or "3.12" in o) and ("313" in o or "3.13" in o) for o in order),
      "3.14 is looked for first, an installed 3.12 / 3.13 is still found")

# ── package setup: the messages name the Python to install ────────────────────────────────────────
import core.deps as deps  # noqa: E402
for lang in ("de", "en"):
    deps._lang = lambda lang=lang: lang
    msg = deps.explain("ERROR: No matching distribution found for x")
    advised = re.findall(r"(?:Bitte|Please install) Python (\d+\.\d+)", msg)      # the running one is named too
    check(advised == [OFFER], f"a package missing for this Python: install {OFFER} ({lang}): {advised}")
src = text("core/deps.py")
check(src.count(f"Python {OFFER} von python.org") == 2 and src.count(f"Python {OFFER} from") == 2
      and "Python 3.12" not in src, f"'too old' and 'no package' both name {OFFER} (DE and EN)")
check(deps.MIN_PYTHON == (3, 11), "the lowest Python stays 3.11 (an installed older one keeps running)")

# ── CI and docs say the same ──────────────────────────────────────────────────────────────────────
ci = text(".github/workflows/ci.yml")
check(re.findall(r'python-version:\s*"([^"]+)"', ci) == [OFFER, OFFER], f"both CI jobs run on Python {OFFER}")
check("python tests/test_round53.py" in ci, "this suite runs in the CI")
for rel in ("README.md", "README.de.md", "docs/FEATURES.md", "docs/FEATURES.de.md"):
    t = text(rel)
    check(OFFER in t and not re.search(r"(Python )?3\.12\b", t), f"{rel}: offers {OFFER}, no 3.12 left")
for rel in ("README.md", "README.de.md"):
    check("Python-3.11%2B" in text(rel), f"{rel}: the badge still says 3.11+")

# ── every source compiles without a warning on this Python ────────────────────────────────────────
files = [Path(ROOT) / "GameOptimizerPro.py", Path(ROOT) / "_stress_worker.py"]
for d in ("core", "ui", "tools", "tests"):
    files += sorted((Path(ROOT) / d).rglob("*.py"))
problems = []
for p in files:
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        try:
            compile(p.read_bytes(), str(p), "exec")
        except SyntaxError as e:
            problems.append(f"{p.name}: {e}")
        problems += [f"{p.name}:{x.lineno} {x.category.__name__}" for x in w]
check(not problems and len(files) > 100,
      f"{len(files)} files compile without a warning on Python {sys.version_info.major}.{sys.version_info.minor}"
      + (f" — {problems[:5]}" if problems else ""))

print(f"\n{len(FAILS)} failure(s)")
for f in FAILS:
    print("  -", f)
sys.exit(1 if FAILS else 0)
