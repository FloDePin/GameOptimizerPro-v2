r"""
GameOptimizerPro — technical check of the whole project (read-only, changes nothing)

    python tools\technikcheck.py             everything that needs no internet
    python tools\technikcheck.py --online    plus: known security holes in the packages (osv.dev),
                                             the last CI run and open dependency pull requests (gh)
    python tools\technikcheck.py --quick     without parsing every PowerShell snippet (~40 s)

One line per area, details only where something is wrong. Exit code 1 = at least one FAIL.

    syntax     every .py compiles; pyflakes, when it is installed (unused names, undefined names)
    threads    no widget is changed inside a function that runs as a thread (Tk: main thread only)
    rollback   every registry path a tweak writes is in the registry backup; every tweak without a
               revert is a known one-way action
    ids        tweak ids unique; presets, score, checks, hardware notes and translations name real ones
    language   no German text in the app that has no English version
    safety     no eval / exec / os.system / shell=True, no http:// download, no secrets or personal
               data in the files git tracks
    state      JSON state files are written through core/safe_json.py (atomic), not with open("w")
    powershell every snippet of every tweak parses, in German and in English
    signature  update.sig belongs to what is in git
"""

from __future__ import annotations

import ast
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

APP = sorted([*ROOT.glob("core/*.py"), *ROOT.glob("ui/*.py"), ROOT / "GameOptimizerPro.py", ROOT / "_stress_worker.py"])
TOOLS = sorted(ROOT.glob("tools/*.py"))
NO_REVERT = {"remove_xbox", "remove_onedrive", "remove_bloatware", "remove_m365_copilot_devhome", "clear_shader_cache",
             "flush_dns", "run_disk_cleanup", "power_balanced", "power_high", "power_cpu_max_100",
             "pagefile_system_managed", "enable_ssd_trim"}
# registry paths a tweak only reads, or that the backup covers per device (registry_backup._device_keys)
NOT_WRITTEN = (r"hklm\system\currentcontrolset\enum", r"hklm\software\microsoft\windows nt\currentversion",
               r"hkcu\software\microsoft\windows\currentversion\explorer\user shell folders",
               # the Disk Cleanup selection this app makes for its own run
               r"hklm\software\microsoft\windows\currentversion\explorer\volumecaches")

results: list[tuple[str, str, str, list]] = []


def report(area: str, problems, ok: str, warn: bool = False):
    problems = list(problems)
    state = "ok" if not problems else "WARN" if warn else "FAIL"
    results.append((state, area, ok if not problems else f"{len(problems)}", problems))
    print(f"{state:4} {area:10} {ok if not problems else str(len(problems)) + ' problem(s)'}", flush=True)
    for p in problems[:25]:
        print(f"       - {p}")
    if len(problems) > 25:
        print(f"       … {len(problems) - 25} more")


def rel(p: Path) -> str:
    return p.relative_to(ROOT).as_posix()


def trees(files) -> list[tuple[Path, str, ast.AST]]:
    out = []
    for f in files:
        text = f.read_text(encoding="utf-8-sig")
        out.append((f, text, ast.parse(text, rel(f))))
    return out


def run(cmd, **kw) -> subprocess.CompletedProcess:
    env = dict(os.environ, PYTHONIOENCODING="utf-8", **kw.pop("env", {}))
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env,
                          cwd=str(ROOT), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), **kw)


# ── syntax ───────────────────────────────────────────────────────────────────

def check_syntax() -> bool:
    bad = []
    for f in [*APP, *TOOLS, *sorted(ROOT.glob("tests/*.py"))]:
        try:
            compile(f.read_text(encoding="utf-8-sig"), rel(f), "exec", dont_inherit=True)
        except SyntaxError as e:
            bad.append(f"{rel(f)}:{e.lineno} {e.msg}")
    report("syntax", bad, "every file compiles")
    compiles = not bad
    lint = ROOT / "privat" / "tools" / "_lint"            # pip install --target … pyflakes
    env = {"PYTHONPATH": str(lint)} if lint.is_dir() else {}
    r = run([sys.executable, "-m", "pyflakes", "core", "ui", "tools", "GameOptimizerPro.py", "_stress_worker.py"], env=env)
    if "No module named pyflakes" in r.stderr:
        print("     lint       pyflakes is not installed — skipped")
    else:
        bad = []
        for ln in r.stdout.splitlines():
            m = re.match(r"(.+?):(\d+):", ln)
            src = (ROOT / m.group(1)).read_text(encoding="utf-8-sig").splitlines()[int(m.group(2)) - 1] if m else ""
            # an f-string without a placeholder is one half of a translated pair: harmless
            if m and "noqa" not in src and "f-string is missing placeholders" not in ln:
                bad.append(ln)
        report("lint", bad, "pyflakes finds nothing")
    return compiles


# ── threads ──────────────────────────────────────────────────────────────────

WIDGET_CALLS = {"configure", "config", "insert", "delete", "pack", "pack_forget", "grid", "grid_forget", "place", "destroy",
                "itemconfig", "itemconfigure", "geometry", "deiconify", "withdraw", "update_idletasks", "focus_set",
                "tag_configure", "showinfo", "showwarning", "showerror", "askyesno"}
NOT_WIDGETS = {"parser", "cfg", "logging"}


def check_threads():
    bad = []
    for f, _text, tree in trees([*sorted(ROOT.glob("ui/*.py")), ROOT / "GameOptimizerPro.py"]):
        names = set()
        for n in ast.walk(tree):
            if isinstance(n, ast.Call) and getattr(n.func, "attr", getattr(n.func, "id", "")) == "Thread":
                for kw in n.keywords:
                    if kw.arg == "target":
                        names.add(getattr(kw.value, "attr", getattr(kw.value, "id", None)))
        for fn in ast.walk(tree):
            if not isinstance(fn, ast.FunctionDef) or fn.name not in names:
                continue
            stack = list(fn.body)
            while stack:
                n = stack.pop()
                if isinstance(n, (ast.FunctionDef, ast.Lambda)):
                    continue                        # nested: runs on the main thread through after()
                if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in WIDGET_CALLS:
                    src = ast.unparse(n)
                    if src.split(".")[0] not in NOT_WIDGETS:
                        bad.append(f"{rel(f)}:{n.lineno} in thread {fn.name}(): {src[:90]}")
                stack.extend(ast.iter_child_nodes(n))
    report("threads", bad, "no widget is touched inside a thread function")


# ── tweaks ───────────────────────────────────────────────────────────────────

_PATH = re.compile(r"(HKLM:?|HKCU:?|HKU:?|HKEY_LOCAL_MACHINE|HKEY_CURRENT_USER)\\+([^\"';|$)\r\n]+)", re.I)


def _norm(hive: str, path: str) -> str:
    hive = {"HKEY_LOCAL_MACHINE": "HKLM", "HKEY_CURRENT_USER": "HKCU"}.get(hive.upper(), hive.upper().rstrip(":"))
    path = re.sub(r"\s+/(v|t|d|f|ve)\b.*$", "", re.sub(r"\\+", r"\\", path), flags=re.I).strip().rstrip("\\")
    return f"{hive}\\{path}".lower()


def unbacked(tweaks) -> list[str]:
    """Registry paths written by a tweak that are in no backup."""
    from core import registry_backup as RB
    keys = [k.lower() for k in RB.BACKUP_KEYS]
    out = []
    for t in tweaks:
        for hive, path in _PATH.findall(t.ps_command or ""):
            p = _norm(hive, path)
            if any(p == k or p.startswith(k + "\\") for k in keys):
                continue
            if any(p == n or p.startswith(n + "\\") for n in NOT_WRITTEN[:1]) or p in NOT_WRITTEN or \
                    p.startswith(NOT_WRITTEN[3]):
                continue
            if p.count("\\") < 2 or "{0}" in p:
                continue                                   # only the start of a path built in the script
            out.append(f"{t.id}: {p}")
    return sorted(set(out))


_ADD = re.compile(r"""reg(?:\.exe)? add ["']([^"'$\n]+)["'] /v ("[^"$]+"|[^\s"$]+)""", re.I)
_ADD_DEL = re.compile(r"""reg(?:\.exe)? (?:add|delete) ["']([^"'$\n]+)["'] /v ("[^"$]+"|[^\s"$]+)""", re.I)
_SERVICE = re.compile(r"(?:Set-Service (?:-Name )?|sc(?:\.exe)? config )([A-Za-z][\w.-]*)", re.I)
_PROP = re.compile(r"(?:Set|New)-ItemProperty[^;\n]*? -Name ['\"]?([A-Za-z][\w ]*?)['\"]?(?= -|;|\n|$)", re.I)


def not_undone(tweaks) -> list[str]:
    """Values and services a tweak's script writes that its revert script never names."""
    out = []
    for t in tweaks:
        cmd, undo = t.ps_command or "", t.revert_cmd or ""
        if not undo.strip():
            continue
        back = {(_norm(*k.split("\\", 1)), v.strip('"').lower()) for k, v in _ADD_DEL.findall(undo) if "\\" in k}
        out += [f"{t.id}: revert leaves {k}|{v.strip(chr(34))}" for k, v in _ADD.findall(cmd)
                if "\\" in k and (_norm(*k.split("\\", 1)), v.strip('"').lower()) not in back]
        services = {s.lower() for s in _SERVICE.findall(undo)}
        out += [f"{t.id}: revert leaves the service {s}" for s in _SERVICE.findall(cmd) if s.lower() not in services]
        out += [f"{t.id}: revert never names {p}" for p in _PROP.findall(cmd) if p.lower() not in undo.lower()]
    return sorted(set(out))


def check_tweaks():
    from core import optimization_score as OS, tweak_fit as TF, tweak_presets as TP, tweak_prior as PR
    from core import tweak_i18n as TI, tweaks as T
    from core.tweak_verifier import SLOW_CHECKS, VERIFY_MAP
    bad = unbacked(T.ALL_TWEAKS) + not_undone(T.ALL_TWEAKS)
    none = {t.id for t in T.ALL_TWEAKS if not (t.revert_cmd or "").strip()}
    bad += [f"{i}: has no revert (known one-way actions: technikcheck.NO_REVERT)" for i in sorted(none - NO_REVERT)]
    bad += [f"{i}: has a revert but is listed as one-way" for i in sorted(NO_REVERT - none)]
    report("rollback", bad, f"{len(T.ALL_TWEAKS)} tweaks: everything written is in the backup and in the revert")

    ids = [t.id for t in T.ALL_TWEAKS]
    known, bad = set(ids), []
    bad += [f"tweak id twice: {i}" for i in sorted({i for i in ids if ids.count(i) > 1})]

    def names(where, used):
        bad.extend(f"{where} names an unknown tweak: {i}" for i in sorted(set(used) - known))
    for p in TP.BUILTIN_PRESETS:
        names(f"preset {p.id}", p.tweak_ids)
        bad.extend(f"preset {p.id}: {i} twice" for i in {i for i in p.tweak_ids if p.tweak_ids.count(i) > 1})
    names("VERIFY_MAP", VERIFY_MAP)
    names("SLOW_CHECKS", SLOW_CHECKS)
    names("SCORE_EXCLUDE", OS.SCORE_EXCLUDE | OS.DRIFT_EXCLUDE)
    names("tweak_fit", {*TF.POWER_PLANS, *TF.NEEDS_GAME_BAR})
    names("tweak_prior", PR.EXTRA)
    names("WIN11_ONLY / PRO_ONLY", T.WIN11_ONLY | T.PRO_ONLY)
    names("EXCLUSIVE_GROUPS", [i for g in T.EXCLUSIVE_GROUPS for i in g])
    names("TWEAK_DESC_EN", TI.TWEAK_DESC_EN)
    bad += [f"{i}: no English description" for i in ids if i not in TI.TWEAK_DESC_EN]
    bad += [f"{i}: no status check" for i in ids if i not in VERIFY_MAP and i not in T.RETIRED_TWEAKS
            and i not in {"flush_dns", "clear_shader_cache", "run_disk_cleanup"}]
    bad += [f"{t.id}: unknown risk {t.risk}" for t in T.ALL_TWEAKS if t.risk not in ("safe", "moderate", "advanced")]
    report("ids", bad, f"{len(ids)} ids in presets, checks, score and translations agree")


# ── language ─────────────────────────────────────────────────────────────────

_GERMAN = re.compile(r"[äöüßÄÖÜ]|\b(nicht|keine?r?|wird|werden|wurde|bitte|und|oder|einheitlich|bereit|leer|einzige|per|"
                     r"Punkte?|Kurve|Eigenes?|Fehler\w*|Datei\w*|geladen|gespeichert|aktiviert|beenden|starten|Neustart)\b")
# bilingual data: German in one table, English in the matching one (checked under "ids" / by the tests)
BILINGUAL = {"core/tweaks.py", "core/tweak_presets.py", "core/tweak_i18n.py", "core/i18n.py", "core/bios_guide.py",
             "core/app_removal.py"}


def _context(text: str, line: int) -> str:
    """The lines around one: the language switch asks in both languages at once."""
    return "\n".join(text.splitlines()[max(0, line - 4):line + 4])


def check_language():
    bad = []
    for f, _text, tree in trees(APP):
        if rel(f) in BILINGUAL or rel(f) == "_stress_worker.py":
            continue
        skip, labels = set(), []
        for n in ast.walk(tree):
            if isinstance(n, (ast.FunctionDef, ast.ClassDef, ast.Module)) and n.body and \
                    isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant):
                skip.add(id(n.body[0].value))                          # docstring
            # tr(de, en) and its relatives, (de, en) pairs, {"de": …, "en": …}, "de if lang == 'de' else en",
            # regular expressions and comparisons with Windows' own German output
            names = ast.unparse(n.func) if isinstance(n, ast.Call) else ""
            if isinstance(n, ast.Call) and (names.split(".")[-1] in ("tr", "_tr", "_t", "t", "L", "T", "startswith", "endswith")
                                            or names.startswith("re.")):
                skip.update(id(c) for c in ast.walk(n))
            if isinstance(n, (ast.IfExp, ast.If)) and re.search(r"\bde\b|lang", ast.unparse(n.test)):
                skip.update(id(c) for b in (n.body if isinstance(n, ast.If) else [n]) for c in ast.walk(b))
            if (isinstance(n, ast.Assign) and ast.unparse(n.targets[0]).endswith("_de")) or names.endswith("_de.append"):
                skip.update(id(c) for c in ast.walk(n))
            if isinstance(n, (ast.Tuple, ast.List)) and len(n.elts) > 1 and isinstance(n.elts[1], ast.Call) \
                    and ast.unparse(n.elts[1].func).startswith("os.path"):
                for e in n.elts[1:]:                                       # ("label", os.path.join(…)): no pair
                    skip.update(id(c) for c in ast.walk(e))
                if isinstance(n.elts[0], ast.Constant) and isinstance(n.elts[0].value, str):
                    labels.append((n.elts[0].value, n.lineno))
                continue
            if isinstance(n, (ast.Tuple, ast.List, ast.Dict, ast.Set, ast.Compare)):
                skip.update(id(c) for c in ast.walk(n))
        for n in ast.walk(tree):
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in skip and _GERMAN.search(n.value) \
                    and " " in n.value.strip() and "Switch language" not in _context(_text, n.lineno):
                bad.append(f"{rel(f)}:{n.lineno} {n.value.strip()[:80]!r}")
        bad += [f"{rel(f)}:{ln} {s!r}" for s, ln in labels if _GERMAN.search(s) or re.search(r"[Oo]rdner|Nutzer|Autostart", s)]
    report("language", sorted(set(bad)), "no German-only text in the app", warn=True)


# ── safety ───────────────────────────────────────────────────────────────────

_SECRET = re.compile(r"-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----\s*\n[A-Za-z0-9+/=]{20}|\bgh[pousr]_[A-Za-z0-9]{30,}|"
                     r"\bgithub_pat_\w{30,}|\bsk-[A-Za-z0-9_-]{30,}|\bAKIA[0-9A-Z]{16}\b|\bxox[bap]-[A-Za-z0-9-]{20,}")


def personal_words() -> list[str]:
    """What must not be in a public file: this PC's user name, its name and the mail addresses git knows
    (apart from the one the public commits carry anyway)."""
    out = [os.environ.get("USERNAME", ""), os.environ.get("COMPUTERNAME", "")]
    mail = run(["git", "config", "--get", "user.email"]).stdout.strip()
    out += [mail]
    return [w for w in out if len(w) >= 4 and w.lower() not in ("user", "admin", "administrator", "runneradmin", "runner")]


def check_safety():
    bad = []
    for f, _text, tree in trees([*APP, *TOOLS]):
        for n in ast.walk(tree):
            if not isinstance(n, ast.Call):
                continue
            name = ast.unparse(n.func)
            if name in ("eval", "exec", "os.system", "os.popen", "pickle.load", "pickle.loads", "marshal.loads"):
                bad.append(f"{rel(f)}:{n.lineno} {name}()")
            if any(k.arg == "shell" and getattr(k.value, "value", None) is True for k in n.keywords):
                bad.append(f"{rel(f)}:{n.lineno} shell=True")
        for n in ast.walk(tree):
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and re.match(r"http://(?!localhost|127\.)\w", n.value):
                bad.append(f"{rel(f)}:{n.lineno} {n.value[:70]}")
    words = [w.lower() for w in personal_words()]
    # what is in git and what would be added to it
    tracked = [p for p in run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"]).stdout.split("\0") if p]
    for p in tracked:
        try:
            data = (ROOT / p).read_bytes()
        except OSError:
            continue
        if b"\0" in data[:4096]:
            continue
        text = data.decode("utf-8", "replace")
        if _SECRET.search(text):
            bad.append(f"{p}: looks like a secret key / token")
        low = text.lower()
        bad += [f"{p}: contains '{w}' (personal)" for w in words if re.search(rf"(?<![a-z0-9]){re.escape(w)}(?![a-z0-9])", low)]
    report("safety", bad, f"no unsafe calls, no secrets or personal data in {len(tracked)} public files")


# ── state files ──────────────────────────────────────────────────────────────

def check_state():
    bad = []
    for f, _text, tree in trees(APP):
        if f.name == "safe_json.py":
            continue
        for n in ast.walk(tree):
            if isinstance(n, ast.Call):
                src = ast.unparse(n)
                if (src.startswith("json.dump(") or (".write_text(json.dumps(" in src and src.index(".write_text(") < 60)):
                    bad.append(f"{rel(f)}:{n.lineno} {src[:90]}")
    # the marker of a downloaded update is thrown away with its folder; exports go to a file the user picks
    allowed = ("core/updater.py", "core/export_import.py")
    report("state", [b for b in bad if not b.startswith(allowed)], "state files go through safe_json", warn=True)


# ── powershell, signature, online ────────────────────────────────────────────

def check_powershell():
    r = run([sys.executable, "tests/ps_parse_all.py"], timeout=900)               # in both languages
    bad = []
    if r.returncode:
        bad = [ln.strip() for ln in (r.stdout + r.stderr).splitlines() if "FAIL" in ln or "Error" in ln] or \
            [f"exit code {r.returncode}"]
    report("powershell", bad, "every snippet parses (German and English)")


def check_signature():
    r = run([sys.executable, "tools/sign_update.py", "check"])
    dirty = run(["git", "status", "--porcelain"]).stdout.strip()
    report("signature", [r.stdout.strip() or r.stderr.strip()] if r.returncode else [],
           "update.sig belongs to git's files", warn=bool(dirty))          # unfinished work: signed at the commit


def _osv(pairs) -> list[str]:
    import urllib.request
    body = json.dumps({"queries": [{"package": {"name": p, "ecosystem": "PyPI"}, "version": v} for p, v in pairs]}).encode()
    req = urllib.request.Request("https://api.osv.dev/v1/querybatch", body, {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:                                          # noqa: S310
        res = json.load(r)["results"]
    return [f"{p} {v}: {', '.join(x['id'] for x in q['vulns'][:6])}" for (p, v), q in zip(pairs, res) if q.get("vulns")]


def check_online():
    from core import deps
    pairs = []
    for _spec, dist, minver in deps.requirements():
        have = deps._installed_version(dist)
        pairs += [(dist, v) for v in dict.fromkeys((minver, have)) if v]
    try:
        report("packages", _osv(pairs), f"osv.dev knows no hole in {len(pairs)} versions (lowest allowed and installed)")
    except Exception as e:
        report("packages", [f"osv.dev not reachable: {e}"], "", warn=True)
    try:
        r = run(["gh", "run", "list", "--branch", "main", "--limit", "1", "--json", "conclusion,status,headSha"], timeout=40)
        last = json.loads(r.stdout or "[]")
        head = run(["git", "rev-parse", "origin/main"]).stdout.strip()
        bad = [] if last and last[0]["conclusion"] == "success" and last[0]["headSha"] == head else \
            [f"last CI run: {last[0] if last else 'none'}"]
        report("ci", bad, "the last CI run on main is green", warn=bool(last) and last[0]["status"] != "completed")
        prs = json.loads(run(["gh", "pr", "list", "--json", "number,title"], timeout=40).stdout or "[]")
        report("prs", [f"#{p['number']} {p['title']}" for p in prs], "no open pull requests", warn=True)
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        report("ci", [f"gh not usable: {e}"], "", warn=True)


def main(argv) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if not check_syntax():
        return 1
    check_threads()
    check_tweaks()
    check_language()
    check_safety()
    check_state()
    if "--quick" not in argv:
        check_powershell()
    check_signature()
    if "--online" in argv:
        check_online()
    n = {s: sum(1 for r in results if r[0] == s) for s in ("ok", "WARN", "FAIL")}
    print(f"\n{n['ok']} ok, {n['WARN']} warning(s), {n['FAIL']} failed")
    return 1 if n["FAIL"] else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
