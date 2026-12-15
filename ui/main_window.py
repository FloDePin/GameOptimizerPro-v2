"""
GameOptimizerPro — Main Window (CustomTkinter)
Sidebar navigation on the left, the page on the right, status bar at the
bottom. Only the dashboard is built at start-up, so the window is up at once;
the other pages are built in the background while the user doesn't click or
type, and stay stacked in the content area — switching raises one (packing a
page in and out re-mapped every widget: 35–90 ms per click, a first visit up
to 450 ms).
"""

import threading
import time
import tkinter as tk
import traceback
from datetime import datetime
from pathlib import Path
from tkinter import messagebox

import customtkinter as ctk

from core.hardware     import HardwareInfo
from core.nvtune_core  import GpuMonitor, AfterburnerController, ProfileManager
from core.nvtune_tuner import AutoTuner
from core.tweak_runner import TweakRunner
from ui import theme
from ui.theme import (ACC, AMBER, APP_BG, BORDER, CARD_BG, DIM, ERR, F_MONO, F_S, F_XS, GREEN,
                      HEADER_BG, HOVER, MUTED, PAGE_COLORS, RED, SIDEBAR_BG, TEXT, TEXT2, WHITE,
                      ctk_font, icon_image, tint, tr)
from ui.components import HoverTip, WrapLabel

APP_NAME    = "GameOptimizerPro"
APP_VERSION = "v2.1"

BASE = Path(__file__).resolve().parent.parent

# Sidebar: (key, German label, English label)
TAB_DEFS = [
    ("dashboard", "Dashboard",          "Dashboard"),
    ("optimizer", "Optimizer",          "Optimizer"),
    ("gpu",       "GPU-Tuner",          "GPU Tuner"),
    ("stress",    "Stresstest",         "Stress Test"),
    ("compare",   "Profilvergleich",    "Compare"),
    ("bios",      "BIOS-Guide",         "BIOS Guide"),
    ("diagnose",  "Diagnose",           "Diagnose"),
    ("startup",   "Autostart",          "Startup Apps"),
    ("services",  "Dienste",            "Services"),
    ("apps",      "Apps",               "Apps"),
    ("settings",  "Einstellungen",      "Settings"),
]
TAB_COLORS = dict(PAGE_COLORS, startup=ACC, services=AMBER, apps=GREEN)
PREBUILD = ("optimizer", "gpu")          # built first in the background, then the rest
PREBUILD_IDLE_S = 1.5                    # ... only when there was no click / key for this long


def _short_gpu(name: str) -> str:
    for p in ("NVIDIA GeForce ", "NVIDIA ", "AMD Radeon ", "AMD ", "Intel(R) "):
        if name.startswith(p):
            return name[len(p):]
    return name


def _short_cpu(name: str) -> str:
    out = name.replace("(R)", "").replace("(TM)", "").replace(" CPU", "")
    for cut in (" Processor", " with Radeon"):
        i = out.find(cut)
        if i > 0:
            out = out[:i]
    for w in (" 4-Core", " 6-Core", " 8-Core", " 12-Core", " 16-Core", " 24-Core", " 32-Core"):
        out = out.replace(w, "")
    return " ".join(out.split())


class GameOptimizerWindow(ctk.CTk):
    def __init__(
        self,
        hw:      HardwareInfo,
        monitor: GpuMonitor,
        ab:      AfterburnerController,
        pm:      ProfileManager,
        tuner:   AutoTuner,
        runner:  TweakRunner,
        startup_loader=None,
    ):
        super().__init__()
        self.hw             = hw
        self.monitor        = monitor
        self.ab             = ab
        self.pm             = pm
        self.tuner          = tuner
        self.runner         = runner
        self.startup_loader = startup_loader

        self._active_tab    = ""
        self._tab_frames:   dict[str, tk.Widget] = {}
        self._tab_btns:     dict[str, ctk.CTkButton] = {}
        self._tab_bars:     dict[str, tk.Frame] = {}
        self._geo_job       = None

        self._setup_window()
        self._build_layout()
        self._build_header()
        self._build_tab_bar()
        self._build_hw_bar()
        self._build_content()
        self._build_status_bar()
        self._stale_pages: set = set()
        self._show_tab("dashboard")
        if getattr(self.hw, "wmi_pending", False):
            self.after(1000, self._poll_late_hw)
        self._start_updater()
        # v1: did a Windows update undo tweaks applied earlier? (after start-up)
        self.after(4000, self._start_drift_check)
        self.after(2500, self._check_foreign_admin)
        self._last_input = time.monotonic()
        for seq in ("<ButtonPress>", "<KeyPress>", "<MouseWheel>"):
            self.bind_all(seq, self._note_input, add="+")
        self._prebuild_id = self.after(1500, self._prebuild_next)

    # ── Window ────────────────────────────────────────────────────────────────

    def _setup_window(self):
        self.title(f"{APP_NAME} {APP_VERSION} — by FloDePin")
        icon = theme.app_icon_path()
        if icon:
            try:
                self.iconbitmap(icon)
            except tk.TclError:
                pass
        theme.setup(self)
        self.minsize(1000, 700)
        self._restore_geometry()
        # A <Configure> binding on the window fires for EVERY widget inside it (the
        # toplevel is in each widget's bindtags): CustomTkinter's own size
        # bookkeeping plus the position saver ran ~2600 times per page layout —
        # about 0.4 s for the optimizer page, and again on every resize. A private
        # bindtag delivers only the window's own events.
        self.unbind("<Configure>")
        self.bindtags(("GOPWindowOnly",) + tuple(self.bindtags()))
        self.bind_class("GOPWindowOnly", "<Configure>", self._update_dimensions_event, add="+")
        self.bind_class("GOPWindowOnly", "<Configure>", self._on_configure, add="+")
        for i, (key, *_x) in enumerate(TAB_DEFS[:9], 1):
            self.bind(f"<Control-Key-{i}>", lambda e, k=key: self._show_tab(k))

    def _restore_geometry(self):
        """Last size/position — only if that spot is still on a connected monitor."""
        w, h, x, y = 1260, 860, None, None
        try:
            from core import app_settings
            g = app_settings.get("window") or {}
            w = max(1000, int(g.get("w", w)))
            h = max(700, int(g.get("h", h)))
            if "x" in g and "y" in g and self._on_screen(int(g["x"]) + 60, int(g["y"]) + 20):
                x, y = int(g["x"]), int(g["y"])
        except Exception:
            pass
        if x is None:
            sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
            w, h = min(w, sw - 40), min(h, sh - 80)
            x, y = max(0, (sw - w) // 2), max(0, (sh - h) // 2 - 20)
        self.geometry(f"{w}x{h}+{x}+{y}")

    @staticmethod
    def _on_screen(x: int, y: int) -> bool:
        try:
            import ctypes
            from ctypes import wintypes
            pt = wintypes.POINT(x, y)
            return bool(ctypes.windll.user32.MonitorFromPoint(pt, 0))   # 0 = DEFAULTTONULL
        except Exception:
            return False

    def _on_configure(self, e):
        if e.widget is not self:
            return
        if self._geo_job is not None:
            try:
                self.after_cancel(self._geo_job)
            except tk.TclError:
                pass
        self._geo_job = self.after(1200, self._save_geometry)

    def _save_geometry(self):
        self._geo_job = None
        try:
            if self.state() != "normal":
                return
            from core import app_settings
            app_settings.set("window", {"w": self.winfo_width(), "h": self.winfo_height(),
                                        "x": self.winfo_x(), "y": self.winfo_y()})
        except Exception:
            pass

    def _build_layout(self):
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self._sidebar = tk.Frame(self, bg=SIDEBAR_BG, width=224)
        self._sidebar.grid(row=0, column=0, sticky="ns")
        self._sidebar.pack_propagate(False)
        tk.Frame(self, bg=BORDER, width=1).grid(row=0, column=0, sticky="nse")
        self._content = tk.Frame(self, bg=APP_BG)
        self._content.grid(row=0, column=1, sticky="nsew")

    # ── Sidebar: brand ────────────────────────────────────────────────────────

    def _build_header(self):
        brand = tk.Frame(self._sidebar, bg=SIDEBAR_BG)
        brand.pack(fill="x", padx=16, pady=(16, 12))
        self._brand = brand
        logo = ctk.CTkFrame(brand, width=36, height=36, corner_radius=10, fg_color=tint(RED, SIDEBAR_BG, 0.22))
        logo.pack(side="left")
        logo.pack_propagate(False)
        theme.icon_label(logo, "bolt", ACC, 15, bg=tint(RED, SIDEBAR_BG, 0.22)).place(relx=0.5, rely=0.5, anchor="center")
        names = tk.Frame(brand, bg=SIDEBAR_BG)
        names.pack(side="left", padx=(9, 0))
        row = tk.Frame(names, bg=SIDEBAR_BG)
        row.pack(anchor="w")
        tk.Label(row, text="GameOptimizer", font=("Segoe UI Semibold", 11), fg=TEXT, bg=SIDEBAR_BG,
                 bd=0, padx=0).pack(side="left")
        tk.Label(row, text="Pro", font=("Segoe UI Semibold", 11), fg=RED, bg=SIDEBAR_BG,
                 bd=0, padx=0).pack(side="left")
        tk.Label(names, text=f"{APP_VERSION} · by FloDePin", font=F_XS, fg=DIM, bg=SIDEBAR_BG).pack(anchor="w")

    # ── Sidebar: navigation ───────────────────────────────────────────────────

    def _build_tab_bar(self):
        nav = tk.Frame(self._sidebar, bg=SIDEBAR_BG)
        nav.pack(fill="x", padx=(0, 12))
        self._nav = nav
        for key, de, en in TAB_DEFS:
            row = tk.Frame(nav, bg=SIDEBAR_BG)
            row.pack(fill="x", pady=1)
            bar = tk.Frame(row, bg=SIDEBAR_BG, width=3)
            bar.pack(side="left", fill="y", padx=(0, 9))
            btn = ctk.CTkButton(row, text=tr(de, en), anchor="w", height=34, corner_radius=9,
                                image=icon_image(key, DIM, 18), compound="left",
                                fg_color="transparent", hover_color=HOVER, text_color=TEXT2,
                                font=ctk_font(13), command=lambda k=key: self._show_tab(k))
            btn.pack(side="left", fill="x", expand=True)
            self._tab_btns[key] = btn
            self._tab_bars[key] = bar

    def _style_nav(self, prev: str | None = None):
        """Highlight the active page's button. With `prev` only the two buttons
        that change are redrawn (each CTkButton redraw costs ~0.8 ms)."""
        keys = [k for k in (prev, self._active_tab) if k in self._tab_btns] if prev is not None \
            else list(self._tab_btns)
        for key in keys:
            btn = self._tab_btns[key]
            color = TAB_COLORS.get(key, ACC)
            active = key == self._active_tab
            btn.configure(fg_color=tint(color, SIDEBAR_BG, 0.16) if active else "transparent",
                          text_color=WHITE if active else TEXT2,
                          image=icon_image(key, color if active else DIM, 18),
                          font=ctk_font(13, "bold" if active else "normal"))
            self._tab_bars[key].configure(bg=color if active else SIDEBAR_BG)

    # ── Sidebar: system + indicators ─────────────────────────────────────────

    def _hw_lines(self):
        hw = self.hw
        vram = round(hw.gpu_vram_mb / 1024) if hw.gpu_vram_mb >= 512 else 0
        return [
            (_short_gpu(hw.gpu_name) + (f" · {vram} GB" if vram else ""), TEXT),
            (_short_cpu(hw.cpu_name), TEXT2),
            (f"{hw.ram_total_gb:.0f} GB {hw.ram_type or 'RAM'}"
             + (" · NVMe" if hw.has_nvme else ""), TEXT2),
            (f"{'Windows 11' if hw.is_win11 else 'Windows 10' if hw.is_win10 else 'Windows'}"
             f" · Build {hw.os_build}", DIM),
        ]

    # ── Hardware detection that came in late (round 49) ───────────────────────
    # The start goes on without WMI after a few seconds (core.hardware.detect_safe); the full result is
    # copied into self.hw later. Pages built before then filtered with the reduced info — no NVIDIA,
    # AMD or NVMe tweaks in the list, "Unknown" on the dashboard — until the next start. Now they are
    # rebuilt: a hidden one at once, the visible one when it is opened next (never during an apply).
    HW_PAGES = ("optimizer", "dashboard", "bios")

    def _poll_late_hw(self):
        if getattr(self.hw, "wmi_pending", False):
            try:
                self.after(1000, self._poll_late_hw)
            except tk.TclError:
                pass
            return
        if getattr(self.hw, "wmi_arrived", False):
            self._hw_arrived()

    def _hw_arrived(self):
        try:
            for lbl, (text, col) in zip(self._hw_labels, self._hw_lines()):
                lbl.configure(text=text, fg=col)
        except (AttributeError, tk.TclError):
            pass
        self._stale_pages.update(k for k in self.HW_PAGES if k in self._tab_frames)
        for key in list(self._stale_pages):
            if self._drop_stale(key) and key == self._active_tab:
                self._show_tab(key)           # the visible one again, built with the full info
        self.set_status(tr("Hardware-Erkennung nachgereicht (WMI war langsam) — die Seiten zeigen jetzt alles.",
                           "Hardware detection came in late (WMI was slow) — the pages show everything now."))

    def _drop_stale(self, key: str) -> bool:
        """Rebuild a page built with the reduced hardware info — not while it is busy."""
        page = self._tab_frames.get(key)
        if page is None:
            self._stale_pages.discard(key)
            return True
        if getattr(page, "_batch_running", False):
            return False
        # ticked boxes not applied yet are the user's pending choice: a rebuild would lose them
        runner, vars_ = getattr(page, "runner", None), getattr(page, "_vars", None)
        if runner is not None and vars_:
            try:
                if any(v.get() != runner.is_applied(tid) for tid, v in vars_.items()):
                    return False
            except Exception:
                return False
        try:
            if hasattr(page, "on_hide"):
                page.on_hide()
        except Exception:
            pass
        if hasattr(page, "_running"):
            page._running = False             # the dashboard's sensor thread ends with its page
        self._tab_frames.pop(key, None)
        self._stale_pages.discard(key)
        try:
            page.destroy()
        except tk.TclError:
            pass
        return True

    def _build_hw_bar(self):
        foot = tk.Frame(self._sidebar, bg=SIDEBAR_BG)
        foot.pack(side="bottom", fill="x", padx=14, pady=(8, 12))
        self._foot = foot

        card = ctk.CTkFrame(foot, fg_color=CARD_BG, corner_radius=10, border_width=1, border_color=BORDER)
        card.pack(fill="x")
        self._hw_card = card
        inner = tk.Frame(card, bg=CARD_BG)
        inner.pack(fill="x", padx=12, pady=10)
        tk.Label(inner, text=tr("SYSTEM", "SYSTEM"), font=("Segoe UI Semibold", 7), fg=MUTED,
                 bg=CARD_BG).pack(anchor="w", pady=(0, 3))
        self._hw_labels = []
        for text, col in self._hw_lines():
            lbl = WrapLabel(inner, text=text, font=F_XS, fg=col, bg=CARD_BG, pad=2)
            lbl.pack(fill="x")
            self._hw_labels.append(lbl)

        ind = tk.Frame(foot, bg=SIDEBAR_BG)
        ind.pack(fill="x", pady=(10, 0))
        self._hw_ind = ind
        self.lbl_ab   = tk.Label(ind, text="● AB",   font=F_XS, fg=DIM, bg=SIDEBAR_BG)
        self.lbl_nvml = tk.Label(ind, text="● NVML", font=F_XS, fg=DIM, bg=SIDEBAR_BG)
        self.lbl_mahm = tk.Label(ind, text="● MAHM", font=F_XS, fg=DIM, bg=SIDEBAR_BG)
        for w in (self.lbl_ab, self.lbl_nvml, self.lbl_mahm):
            w.pack(side="left", padx=(0, 8))
        # What the dot says right now — pointing at it explains the colour (the
        # user asked why MAHM turned blue during the tune).
        self._ind_state = {"ab": "", "nvml": "", "mahm": ""}
        for key, w in (("ab", self.lbl_ab), ("nvml", self.lbl_nvml), ("mahm", self.lbl_mahm)):
            HoverTip(w, lambda k=key: self._indicator_text(k), click=False)

        bottom = tk.Frame(foot, bg=SIDEBAR_BG)
        bottom.pack(fill="x", pady=(8, 0))
        self.lbl_time = tk.Label(bottom, text="", font=F_MONO, fg=DIM, bg=SIDEBAR_BG)
        self.lbl_time.pack(side="left")
        from core.i18n import current_lang
        # Shows the language you can switch TO, so the action is clear
        self.btn_lang = ctk.CTkButton(bottom, text="DE" if current_lang() == "en" else "EN",
                                      image=icon_image("globe", TEXT2, 14), compound="left",
                                      width=64, height=26, corner_radius=8, font=ctk_font(12, "bold"),
                                      fg_color=CARD_BG, hover_color=HOVER, text_color=TEXT2,
                                      command=self._toggle_lang)
        self.btn_lang.pack(side="right")
        self._refresh_indicators()
        self._sidebar.bind("<Configure>", self._fit_sidebar, add="+")

    def _fit_sidebar(self, _e=None):
        """Hide the system card when the sidebar is too low for everything —
        otherwise the clock / language row at the bottom is cut off."""
        card = self._hw_card
        need = (self._brand.winfo_reqheight() + self._nav.winfo_reqheight()
                + self._foot.winfo_reqheight() + 16 + 12 + 8 + 12)
        if card.winfo_manager():
            if need > self._sidebar.winfo_height():
                card.pack_forget()
        elif need + card.winfo_reqheight() <= self._sidebar.winfo_height():
            card.pack(fill="x", before=self._hw_ind)

    # ── Pages ─────────────────────────────────────────────────────────────────

    def _build_content(self):
        """Pages are created on first use (see _ensure_page)."""
        self._page_factories = {
            "dashboard": self._make_dashboard, "optimizer": self._make_optimizer,
            "gpu": self._make_gpu, "stress": self._make_stress, "compare": self._make_compare,
            "bios": self._make_bios, "diagnose": self._make_diagnose,
            "startup": self._make_startup, "services": self._make_services,
            "apps": self._make_apps, "settings": self._make_settings,
        }

    def _make_dashboard(self, parent):
        from ui.tab_dashboard import DashboardTab
        return DashboardTab(parent, self.hw, self.monitor, open_nv=self._open_nvidia)

    def _make_optimizer(self, parent):
        from ui.tab_optimizer import OptimizerTab
        return OptimizerTab(parent, self.runner, self.hw, profiles_dir=str(BASE / "profiles"),
                            logs_dir=str(BASE / "logs"))

    def _make_gpu(self, parent):
        from ui.tab_gpu import GpuTunerTab
        return GpuTunerTab(parent, self.monitor, self.ab, self.pm, self.tuner)

    def _make_stress(self, parent):
        from ui.tab_stress import StressTab
        return StressTab(parent, self.monitor, ab=self.ab, pm=self.pm, tuner=self.tuner)

    def _make_compare(self, parent):
        from ui.tab_compare import CompareTab
        return CompareTab(parent, self.pm, ab=self.ab)

    def _make_bios(self, parent):
        from ui.tab_bios import BiosGuideTab
        return BiosGuideTab(parent, self.hw)

    def _make_diagnose(self, parent):
        from ui.tab_diagnose import DiagnoseTab
        return DiagnoseTab(parent, busy=self._gpu_load_running)

    def _open_nvidia(self):
        self._show_tab("diagnose")
        page = self._tab_frames.get("diagnose")
        if page is not None:
            page.show_nvidia()

    def _gpu_load_running(self) -> bool:
        """A tune, a stress test or a benchmark of the app — not the moment to change the driver's settings."""
        from core import gpu_watchdog
        return bool(self.tuner.is_running or gpu_watchdog.own_load_active())

    def _make_startup(self, parent):
        from ui.startup_manager import StartupManagerPage
        return StartupManagerPage(parent)

    def _make_services(self, parent):
        from ui.services_manager import ServicesManagerPage
        return ServicesManagerPage(parent)

    def _make_apps(self, parent):
        from ui.apps_page import AppsPage
        return AppsPage(parent)

    def _make_settings(self, parent):
        from ui.tab_settings import SettingsTab
        return SettingsTab(parent, self.ab, self.monitor, self.startup_loader)

    def _note_input(self, _e=None):
        self._last_input = time.monotonic()

    def _prebuild_next(self):
        """Build the next page in the background — never while the user is
        clicking or typing (a build blocks the window for 0.1–0.4 s)."""
        self._prebuild_id = None
        order = list(PREBUILD) + [k for k, *_x in TAB_DEFS if k not in PREBUILD]
        todo = [k for k in order if k not in self._tab_frames]
        if not todo:
            return
        try:
            if time.monotonic() - self._last_input < PREBUILD_IDLE_S:
                self._prebuild_id = self.after(700, self._prebuild_next)
                return
            self._ensure_page(todo[0])
            self._prebuild_id = self.after(500, self._prebuild_next)
        except tk.TclError:
            pass                              # window closed

    def _ensure_page(self, key: str):
        page = self._tab_frames.get(key)
        if page is not None:
            return page
        try:
            page = self._page_factories[key](self._content)
        except Exception:
            # A broken page must not take the whole window down.
            page = tk.Frame(self._content, bg=APP_BG)
            tk.Label(page, text=tr("Diese Seite konnte nicht geladen werden:",
                                   "This page could not be loaded:"),
                     font=("Segoe UI Semibold", 12), fg=ERR, bg=APP_BG).pack(anchor="w", padx=24, pady=(24, 6))
            WrapLabel(page, text=traceback.format_exc()[-1500:], font=F_MONO, fg=TEXT2,
                      bg=APP_BG).pack(fill="x", padx=24)
        # Only the visible page is mapped. A page built in the background is laid out
        # once (mapped below the active one), then unmapped: showing it later at the
        # same size costs no layout. With every page mapped (stacked) a maximize or
        # restore re-laid out ~3000 widgets: 0.7–1.3 s of a frozen window; hidden
        # pages unmapped halve even the visible page's resize (measured).
        page.place(x=0, y=0, relwidth=1, relheight=1)
        if key != self._active_tab:
            page.lower()
            self.after(60, self._park, key)
        self._tab_frames[key] = page
        return page

    def _park(self, key: str):
        """Unmap a page that isn't shown (it keeps its widgets and its layout)."""
        page = self._tab_frames.get(key)
        if page is not None and key != self._active_tab:
            try:
                page.place_forget()
            except tk.TclError:
                pass

    def _show_tab(self, key: str):
        if key not in self._page_factories:
            return
        if key in getattr(self, "_stale_pages", ()) and key != self._active_tab:
            self._drop_stale(key)             # built before the hardware detection came in
        prev = self._active_tab
        self._active_tab = key                # before the build: a new page isn't lowered
        page = self._ensure_page(key)
        old = self._tab_frames.get(prev)
        if old is not None and old is not page and hasattr(old, "on_hide"):
            try:
                old.on_hide()
            except Exception:
                pass
        page.place(x=0, y=0, relwidth=1, relheight=1)
        page.tkraise()
        if old is not None and old is not page:
            self._park(prev)
        try:
            page.focus_set()                  # keys must not go to an entry on a hidden page
        except tk.TclError:
            pass
        if hasattr(page, "on_show"):
            try:
                page.on_show()
            except Exception:
                pass
        self._style_nav(prev)

    # ── Status bar ────────────────────────────────────────────────────────────

    def set_status(self, text: str):
        try:
            self.lbl_status.config(text=text)
        except Exception:
            pass

    def _build_status_bar(self):
        bar = tk.Frame(self, bg=HEADER_BG, height=32)
        bar.grid(row=1, column=0, columnspan=2, sticky="ew")
        bar.pack_propagate(False)
        tk.Frame(bar, bg=BORDER, height=1).pack(side="top", fill="x")
        try:
            import ctypes
            admin = bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:
            admin = False
        self.lbl_admin = tk.Label(
            bar, text=("● Admin" if admin else tr("● Ohne Admin-Rechte — neu starten", "● Not elevated — restart")),
            font=F_XS, fg=GREEN if admin else AMBER, bg=HEADER_BG, cursor="" if admin else "hand2")
        self.lbl_admin.pack(side="left", padx=(14, 10))
        if not admin:
            self.lbl_admin.bind("<Button-1>", lambda _e: self._ask_admin_restart())
        ctk.CTkButton(bar, text=tr("Log-Ordner", "Log folder"), image=icon_image("folder", TEXT2, 14),
                      compound="left", height=24, width=0, corner_radius=7, font=ctk_font(12),
                      fg_color="transparent", hover_color=HOVER, text_color=TEXT2,
                      command=self._open_log).pack(side="right", padx=(0, 10), pady=3)
        self.lbl_status = tk.Label(
            bar, text=tr("Bereit.", "Ready."), font=F_S, fg=DIM, bg=HEADER_BG, anchor="w")
        self.lbl_status.pack(side="left", fill="x", expand=True)

    def _ask_admin_restart(self):
        """The app restarts as administrator (Windows asks); request_admin: set by the app around the window."""
        fn = getattr(self, "request_admin", None)
        if callable(fn) and fn() is not True:
            self.set_status(tr("Nicht neu gestartet — Windows hat die Administratorrechte nicht erteilt.",
                               "Not restarted — Windows did not grant administrator rights."))

    # ── Drift check (v1: baseline) ────────────────────────────────────────────

    def _start_drift_check(self):
        """Tweaks the app applied that are not (fully) active any more — e.g.
        reset by a Windows feature update, or a newer tweak version sets more
        than the one applied back then. Needs admin to re-apply, so it only
        runs elevated; failed checks never count as drift."""
        try:
            import ctypes
            if not ctypes.windll.shell32.IsUserAnAdmin():
                return
        except Exception:
            return
        # Windows updated since the last (elevated) start? The dialog names it — the most likely
        # reason when tweaks are suddenly off.
        build_change = None
        try:
            from core import app_settings
            from core.hardware import windows_build
            now, last = windows_build(), app_settings.get("last_windows_build", "")
            if now and now != last and app_settings.set("last_windows_build", now) and last:
                build_change = (last, now)
        except Exception:
            pass
        applied = list(self.runner._applied.keys())
        if not applied:
            return
        # round 49: retired tweaks that are still applied — offered in the same dialog (before, only
        # "Revert all" cleaned them up, and that reverted everything else too)
        try:
            leftovers = self.runner.retired_applied()
        except Exception:
            leftovers = []

        def work():
            try:
                from core import optimization_score
                drifted, switched = optimization_score.check_applied(applied, self.hw)
            except Exception:
                drifted, switched = [], []
            try:
                if switched:
                    self.after(0, lambda: self._adopt_switched(switched))
                if drifted or leftovers:
                    self.after(0, lambda: self._ask_drift(drifted, build_change, leftovers))
            except Exception:
                pass
        threading.Thread(target=work, daemon=True).start()

    def _check_foreign_admin(self):
        """Round 49: elevated under another account than the signed-in one? Then the per-user tweaks go
        into that account's profile — said once at the start (nothing is blocked: machine-wide tweaks
        still work)."""
        try:
            import ctypes
            if not ctypes.windll.shell32.IsUserAnAdmin():
                return
        except Exception:
            return

        def work():
            from core.app_launch import foreign_admin
            user = foreign_admin()
            if not user:
                return
            try:
                import psutil
                me = psutil.Process().username()
            except Exception:
                me = "?"

            def say():
                self.set_status(tr(f"Läuft als {me}, angemeldet ist {user} — Benutzer-Tweaks gehen an {me}.",
                                   f"Running as {me}, signed in is {user} — per-user tweaks go to {me}."))
                messagebox.showwarning("GameOptimizerPro", tr(
                    f"GameOptimizerPro läuft als Administrator „{me}“, angemeldet ist aber „{user}“ (die "
                    "Windows-Abfrage hat nach dem Kennwort eines anderen Kontos gefragt).\n\n"
                    f"Tweaks für den Benutzer — Taskleiste, Maus, Explorer, Datenschutz-Schalter, Spiel-"
                    f"Einstellungen — landen dann im Profil von „{me}“, nicht bei „{user}“. Tweaks für den "
                    f"ganzen PC wirken normal.\n\nBesser: „{user}“ zum Administrator machen (Einstellungen → "
                    f"Konten) und die App als „{user}“ starten.",
                    f"GameOptimizerPro runs as administrator '{me}', but '{user}' is signed in (the Windows "
                    "prompt asked for another account's password).\n\n"
                    f"Per-user tweaks — taskbar, mouse, Explorer, privacy switches, game settings — then go "
                    f"into the profile of '{me}', not '{user}'. Tweaks for the whole PC work as usual.\n\n"
                    f"Better: make '{user}' an administrator (Settings → Accounts) and start the app as "
                    f"'{user}'."), parent=self)
            try:
                self.after(0, say)
            except Exception:
                pass
        threading.Thread(target=work, daemon=True).start()

    def _adopt_switched(self, switched: list):
        """Another choice of an either-or group is active (e.g. DNS changed by
        hand): take it over quietly instead of offering to switch it back."""
        from core.tweaks import get_by_id
        from core.tweak_i18n import tweak_name
        from core.i18n import current_lang
        opt = self._tab_frames.get("optimizer")
        names = []
        for old, new in switched:
            self.runner.adopt(old, new)
            vars_ = getattr(opt, "_vars", {})
            if opt is not None:
                opt._bulk = True
            try:
                if old in vars_:
                    vars_[old].set(False)
                if new in vars_:
                    vars_[new].set(True)
            finally:
                if opt is not None:
                    opt._bulk = False
            t = get_by_id(new)
            names.append(tweak_name(t, current_lang()) if t else new)
        self.set_status(tr("Übernommen (aktuell aktive Wahl): ", "Taken over (the choice active now): ") + ", ".join(names))

    def _ask_drift(self, drifted: list, build_change=None, leftovers=()):
        """One decision per tweak (ticked = apply again, unticked = stop asking).
        build_change: (old, new) Windows build when Windows was updated since the last start.
        leftovers: retired tweak ids still applied (ticked = clean up, unticked = keep, stop asking)."""
        from core.tweaks import RETIRED_TWEAKS, get_by_id
        from core.tweak_i18n import tweak_name
        from core.i18n import current_lang
        from ui.drift_dialog import DriftDialog
        items = [(t.id, tweak_name(t, current_lang()))
                 for t in (get_by_id(i) for i in drifted) if t]
        left = [(tid, tr(RETIRED_TWEAKS[tid][0], RETIRED_TWEAKS[tid][1]))
                for tid in leftovers if tid in RETIRED_TWEAKS]
        if items or left:
            self._drift_dialog = DriftDialog(self, items, on_done=self._handle_drift,
                                             build_change=build_change, leftovers=left)

    def _handle_drift(self, reapply: list, drop: list, clean=(), keep=()):
        from core.tweaks import get_by_id
        from core.tweak_i18n import tweak_name
        from core.i18n import current_lang
        opt = self._tab_frames.get("optimizer")

        def recheck():
            # the optimizer's status dots and preset counts from the state now (they showed the
            # check made before the dialog)
            fn = getattr(opt, "_live_verify", None)
            if callable(fn):
                try:
                    fn()
                except Exception:
                    pass
        if drop:
            self.runner.forget(drop)
            for tid in drop:
                var = getattr(opt, "_vars", {}).get(tid)
                if var is not None:
                    var.set(False)
            self.set_status(tr(f"{len(drop)} Tweak(s) als nicht angewendet markiert.", f"{len(drop)} tweak(s) marked as not applied."))
        if keep:                      # retired ones the user keeps: their values stay, no more questions
            self.runner.forget(list(keep))
        if clean:
            self._clean_leftovers(list(clean), then_reapply=reapply)
            return
        tweaks = [t for t in (get_by_id(i) for i in reapply) if t]
        if not tweaks:
            if drop or keep:
                recheck()
            return
        self.set_status(tr(f"Wende {len(tweaks)} Tweak(s) erneut an …", f"Applying {len(tweaks)} tweak(s) again …"))

        def work():
            self.runner.backup_registry("PreDriftReapply")
            failed, failed_ids = [], []
            for t in tweaks:
                ok, out = self.runner.apply(t)
                if not ok:
                    failed.append(f"{tweak_name(t, current_lang())}: {out[:160]}")
                    failed_ids.append(t.id)
            # A tweak that could not be applied is not in effect: stop tracking
            # it, otherwise this dialog asked again at every start.
            if failed_ids:
                self.runner.forget(failed_ids)        # under the runner's lock (worker thread)
            n_ok = len(tweaks) - len(failed)

            def done():
                self.set_status(tr(f"{n_ok}/{len(tweaks)} Tweak(s) erneut angewendet.", f"{n_ok}/{len(tweaks)} tweak(s) applied again."))
                msg = tr(f"{n_ok} von {len(tweaks)} Tweak(s) erneut angewendet.", f"{n_ok} of {len(tweaks)} tweak(s) applied again.")
                if any(t.requires_reboot for t in tweaks):
                    msg += tr("\nEinige wirken erst nach einem Neustart.", "\nSome take effect only after a restart.")
                if failed:
                    msg += (tr("\n\nFehlgeschlagen (als nicht angewendet markiert — keine "
                            "erneute Nachfrage):\n", "\n\nFailed (marked as not applied — not asked again):\n") + "\n".join(failed))
                    opt = self._tab_frames.get("optimizer")
                    for tid in failed_ids:
                        var = getattr(opt, "_vars", {}).get(tid)
                        if var is not None:
                            var.set(False)
                recheck()
                (messagebox.showwarning if failed else messagebox.showinfo)(
                    "GameOptimizerPro", msg, parent=self)
            try:
                self.after(0, done)
            except Exception:
                pass
        threading.Thread(target=work, daemon=True).start()

    def _clean_leftovers(self, ids: list, then_reapply=()):
        """Round 49: remove what retired tweaks left behind (only their own values), then go on with the
        drift re-apply. Registry backup first; a clean-up that fails stays tracked (offered again)."""
        from core.tweaks import RETIRED_TWEAKS
        self.set_status(tr(f"Räume Reste von {len(ids)} ausgemusterten Tweak(s) auf …",
                           f"Cleaning up leftovers of {len(ids)} retired tweak(s) …"))

        def work():
            self.runner.backup_registry("PreLeftoverCleanup")
            failed = []
            for tid in ids:
                ok, out = self.runner.clean_retired(tid)
                if not ok:
                    de, en, _c = RETIRED_TWEAKS.get(tid, (tid, tid, ""))
                    failed.append(f"{tr(de, en)}: {out[:160]}")

            def done():
                n_ok = len(ids) - len(failed)
                self.set_status(tr(f"Reste von {n_ok}/{len(ids)} ausgemusterten Tweak(s) entfernt.",
                                   f"Leftovers of {n_ok}/{len(ids)} retired tweak(s) removed."))
                opt = self._tab_frames.get("optimizer")
                fn = getattr(opt, "_refresh_leftovers", None)
                if callable(fn):
                    try:
                        fn()
                    except Exception:
                        pass
                if failed:
                    messagebox.showwarning("GameOptimizerPro", tr(
                        "Nicht aufgeräumt (wird beim nächsten Start wieder angeboten):\n",
                        "Not cleaned up (offered again at the next start):\n") + "\n".join(failed), parent=self)
                self._handle_drift(list(then_reapply), [])
            try:
                self.after(0, done)
            except Exception:
                pass
        threading.Thread(target=work, daemon=True).start()

    def _open_startup_mgr(self):
        """Autostart entries (was a separate window, now a page)."""
        self._show_tab("startup")

    def _open_services(self):
        """Services manager (v1 parity) — a page, links to services.msc."""
        self._show_tab("services")

    def _open_log(self):
        import subprocess as sp
        log_dir = BASE / "logs"
        try:
            sp.Popen(["explorer.exe", str(log_dir)])
        except Exception as e:
            messagebox.showerror(tr("Fehler", "Error"), tr(f"Log-Ordner konnte nicht geöffnet werden:\n{e}", f"The log folder could not be opened:\n{e}"))

    # ── Updater ───────────────────────────────────────────────────────────────

    INDICATOR_TEXT = {
        ("ab", "ok"): ("MSI Afterburner gefunden — darüber setzt der GPU-Tuner Takt, Speicher und "
                       "Kurve.",
                       "MSI Afterburner found — the GPU tuner sets clock, memory and curve through it."),
        ("ab", "off"): ("MSI Afterburner nicht gefunden — der GPU-Tuner braucht es (kostenlos von MSI).",
                        "MSI Afterburner not found — the GPU tuner needs it (free from MSI)."),
        ("nvml", "ok"): ("NVML (NVIDIA-Treiber): Temperatur, Takt, Leistung und Power-Limit werden "
                         "gelesen.",
                         "NVML (NVIDIA driver): temperature, clock, power and power limit are read."),
        ("nvml", "off"): ("NVML nicht verfügbar — keine NVIDIA-Karte erkannt oder Treiberproblem.",
                          "NVML not available — no NVIDIA card found or a driver problem."),
        ("mahm", "ok"): ("MAHM (Afterburner-Monitoring) liefert die GPU-Spannung.",
                         "MAHM (Afterburner monitoring) delivers the GPU voltage."),
        ("mahm", "restart"): ("Blau: Afterburner startet gerade absichtlich neu — so übernimmt es jeden "
                              "Testschritt des Tuners. Für diese paar Sekunden gibt es keine "
                              "Spannungswerte, danach wird der Punkt wieder grün.",
                              "Blue: Afterburner is restarting on purpose — that is how it takes over "
                              "every test step of the tuner. No voltage for those few seconds, then the "
                              "dot turns green again."),
        ("mahm", "off"): ("Keine MAHM-Daten: Afterburner läuft nicht, oder im Afterburner-Monitoring "
                          "ist „Spannung“ ausgeschaltet. Ohne Spannung schätzt der Tuner sie über den "
                          "Takt.",
                          "No MAHM data: Afterburner isn't running, or 'Voltage' is off in Afterburner's "
                          "monitoring. Without it the tuner estimates the voltage from the clock."),
    }

    def _indicator_text(self, key: str) -> str:
        de, en = self.INDICATOR_TEXT.get((key, self._ind_state.get(key, "")), ("", ""))
        return tr(de, en)

    def _refresh_indicators(self):
        def put(key, lbl, name, ok, bad_col, bad="off"):
            lbl.config(text=f"● {name}", fg=GREEN if ok else bad_col)
            self._ind_state[key] = "ok" if ok else bad
        put("ab", self.lbl_ab, "AB", self.ab.available, ERR)
        put("nvml", self.lbl_nvml, "NVML", self.monitor.nvml.available, AMBER)
        # Blue while the tuner restarts Afterburner on purpose (every step) — the
        # orange warning looked like a monitoring failure.
        mahm = self.monitor.mahm
        restarting = bool(getattr(mahm, "restarting", False))
        put("mahm", self.lbl_mahm, "MAHM", mahm.available, ACC if restarting else AMBER,
            "restart" if restarting else "off")

    def _start_updater(self):
        # Runs entirely on the main thread. Tk is not thread-safe, and after()
        # from a worker thread raises "main thread is not in main loop" on
        # Python 3.14 when it fires before mainloop() has started — which is
        # exactly when a thread launched from __init__ does. A self-rescheduling
        # after() avoids threads.
        def tick():
            try:
                self.lbl_time.config(text=datetime.now().strftime("%H:%M:%S"))
                self._refresh_indicators()
            except tk.TclError:
                return   # window destroyed → stop the poller cleanly
            # every second: the clock shows seconds, and a 5-s poll showed an
            # Afterburner restart late or not at all
            self._tick_id = self.after(1000, tick)
        self._tick_id = self.after(1000, tick)

    def _toggle_lang(self):
        """
        Switch language and restart the app so every label is rebuilt cleanly.
        The new language is saved to disk and loaded on the next start.
        """
        from core.i18n import current_lang, set_lang

        new = "de" if current_lang() == "en" else "en"
        lang_name = "Deutsch" if new == "de" else "English"
        proceed = messagebox.askyesno(
            "Sprache wechseln / Change language",
            f"Sprache auf {lang_name} umstellen?\n"
            f"Die App wird dafür kurz neu gestartet.\n\n"
            f"Switch language to {lang_name}?\n"
            f"The app will restart briefly.",
            parent=self
        )
        if not proceed:
            return

        set_lang(new)   # persists to disk

        # The app's own exit (GameOptimizerPro._shutdown): a running Auto-Tune is reset
        # to stock first, the tray icon is removed, and the new instance waits for this
        # one to be gone (--after-restart). Before, the new one was started without it
        # next to a still-running instance (single-instance lock) and the tray icon of
        # the old one stayed behind.
        exit_fn = getattr(self, "request_exit", None)
        if callable(exit_fn):
            exit_fn(relaunch=True)
            return

        # A window without the app around it: close and relaunch here.
        # A running Auto-Tune must not be killed mid-step by os._exit below —
        # that left the GPU on an untested overclock. Reset to stock first.
        try:
            if self.tuner.is_running:
                self.tuner.abort()
        except Exception:
            pass
        try:
            self.monitor.close()
        except Exception:
            pass

        import os
        import subprocess
        try:
            from core.app_launch import gui_python      # pythonw: no console window
            subprocess.Popen([gui_python(), str(BASE / "GameOptimizerPro.py"), "--after-restart"],
                             cwd=str(BASE))
        except Exception:
            pass
        os._exit(0)

    def destroy(self):
        for attr in ("_tick_id", "_geo_job", "_prebuild_id"):
            try:
                if getattr(self, attr, None):
                    self.after_cancel(getattr(self, attr))
            except Exception:
                pass
            setattr(self, attr, None)
        for page in list(self._tab_frames.values()):
            if hasattr(page, "stop"):
                try:
                    page.stop()
                except Exception:
                    pass
        super().destroy()

    def on_close(self):
        self.monitor.close()
        self.destroy()


# Backward compatibility alias
GameOptimizerProWindow = GameOptimizerWindow
