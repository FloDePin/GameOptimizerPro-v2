"""
GameOptimizerPro — Diagnose page
Measure, don't guess:
  • Health Report    — 30 days of what Windows already recorded (read-only)
  • Remnant Scan     — leftovers of other tweak tools (read-only)
  • Interrupts       — MSI or line interrupt per PCI device, priority, cores (read-only)
  • NVIDIA           — do G-Sync, V-Sync and the frame rate limit in the driver fit the monitor?
                       Read-only until the user presses "Set to fit"; only shown with an NVIDIA driver

Threading: worker threads write results straight into the thread-safe LogView
(queue-backed). All other widget updates go through a main-thread pump queue —
never after() from a worker (raises RuntimeError on Python 3.14).
"""

import queue
import threading
import tkinter as tk
from tkinter import messagebox

import customtkinter as ctk

from core import display_info, health_report, interrupts, nv_driver, remnant_detector
from ui.components import LogView, Page, Table, WrapLabel, button
from ui.theme import (ACC, AMBER, APP_BG, BORDER, CARD_BG, CARD_BG2, DIM, F_MONO, F_S, GREEN,
                      F_BB, INPUT_BG, TEXT, TEXT2, ctk_font, icon_image, mix, on_color, tr)

HEALTH_COLOR = GREEN
REMN_COLOR   = AMBER
IRQ_COLOR    = ACC
NV_COLOR     = GREEN


class DiagnoseTab(Page):
    def __init__(self, parent, busy=None, **kw):
        super().__init__(parent, "Diagnose",
                         tr("Messen statt raten: Windows-Fehlerprotokoll, Reste anderer Tweak-Tools, "
                            "Interrupts und NVIDIA-Treiber — geändert wird nur auf Knopfdruck",
                            "Measure, don't guess: the Windows error log, leftovers of other tweak tools, "
                            "interrupts and the NVIDIA driver — nothing changes unless you press a button"),
                         color=ACC, scroll=False, **kw)
        self._busy = busy or (lambda: False)     # a GPU test of the app is running
        self._nv = nv_driver.available()
        self._nv_rep = None
        self._nv_run = 0                         # only the newest reading writes into the log
        self._ui_q: queue.Queue = queue.Queue()
        self._build()
        self._pump_id = self.after(150, self._pump)

    def destroy(self):
        try:
            if self._pump_id:
                self.after_cancel(self._pump_id)
        except Exception:
            pass
        self._pump_id = None
        super().destroy()

    # cross-thread → main-thread UI updates (after() from a worker raises on 3.14)
    def _on_main(self, fn):
        self._ui_q.put(fn)

    def _pump(self):
        try:
            while True:
                fn = self._ui_q.get_nowait()
                try:
                    fn()
                except Exception:
                    pass
        except queue.Empty:
            pass
        try:
            self._pump_id = self.after(150, self._pump)
        except (tk.TclError, RuntimeError):
            self._pump_id = None

    def _build(self):
        bar = tk.Frame(self.body, bg=APP_BG)
        bar.pack(fill="x", pady=(0, 10))
        self._view_keys = {"Health-Report": "health", "Remnant-Scan": "remn", "Interrupts": "irq"}
        views = [("health", self._build_health), ("remn", self._build_remnants), ("irq", self._build_irq)]
        if self._nv:
            self._view_keys["NVIDIA"] = "nv"
            views.append(("nv", self._build_nv))
        self.seg = ctk.CTkSegmentedButton(bar, values=list(self._view_keys), height=32,
                                          font=ctk_font(12), selected_color=mix(CARD_BG2, ACC, 0.45),
                                          selected_hover_color=mix(CARD_BG2, ACC, 0.6),
                                          command=lambda v: self._show_view(self._view_keys[v]))
        self.seg.pack(side="left")
        holder = tk.Frame(self.body, bg=APP_BG)
        holder.pack(fill="both", expand=True)
        self._views = {}
        for key, builder in views:
            card = ctk.CTkFrame(holder, fg_color=CARD_BG, corner_radius=12, border_width=1,
                                border_color=BORDER)
            inner = tk.Frame(card, bg=CARD_BG)
            inner.pack(fill="both", expand=True, padx=16, pady=14)
            builder(inner)
            self._views[key] = card
        self._show_view("health")

    def _show_view(self, key):
        for k, f in self._views.items():
            if k != key:
                f.pack_forget()
        self._views[key].pack(fill="both", expand=True)
        self.seg.set(next(lbl for lbl, k in self._view_keys.items() if k == key))
        if key == "nv" and self._nv_rep is None:
            self._run_nv()

    def show_nvidia(self):
        """From the dashboard: the NVIDIA view, freshly read."""
        if self._nv:
            self._nv_rep = None
            self._show_view("nv")

    @staticmethod
    def _head(p, title, color, text):
        tk.Label(p, text=title, font=("Segoe UI Semibold", 12), fg=color, bg=CARD_BG,
                 anchor="w").pack(fill="x")
        WrapLabel(p, text=text, font=F_S, fg=TEXT2, bg=CARD_BG).pack(fill="x", pady=(2, 10))

    @staticmethod
    def _logbox(p, height=10):
        box = ctk.CTkFrame(p, fg_color=INPUT_BG, corner_radius=10, border_width=1, border_color=BORDER)
        box.pack(fill="both", expand=True, pady=(10, 0))
        log = LogView(box, height=height)
        log.pack(fill="both", expand=True, padx=6, pady=6)
        return log

    # ── Health Report ─────────────────────────────────────────────────────────
    def _build_health(self, p):
        self._head(p, tr("PC-Health-Report — letzte 30 Tage", "PC health report — last 30 days"),
                   HEALTH_COLOR, tr(
            "Liest nur, was Windows ohnehin protokolliert hat: Hardwarefehler (WHEA), Bluescreens, "
            "unerwartete Neustarts, GPU-Timeouts, Datenträgerfehler und App-Abstürze — dazu, ob die "
            "Speicherintegrität und BitLocker an sind. Es wird nichts geändert.",
            "Reads only what Windows recorded anyway: hardware errors (WHEA), blue screens, unexpected "
            "restarts, GPU timeouts, disk errors and app crashes — plus whether memory integrity and "
            "BitLocker are on. Nothing is changed."))
        self.btn_health = button(p, tr("Report erstellen", "Create report"), self._run_health,
                                 kind="primary", color=HEALTH_COLOR, height=32,
                                 image=icon_image("diagnose", on_color(HEALTH_COLOR), 14), compound="left")
        self.btn_health.pack(anchor="w")
        self.health_log = self._logbox(p)

    def _run_health(self):
        self.btn_health.configure(state="disabled")
        self.health_log.clear()
        self.health_log.append(tr("Lese Windows-Ereignisprotokoll … (kann einige Sekunden dauern)", "Reading the Windows event log … (can take a few seconds)"), "header")

        def work():
            rep = health_report.generate()
            if not rep.ok:
                self.health_log.append(f"✗ {rep.error}", "error")
            else:
                crit = any(getattr(i, "severity", "") == health_report.CRITICAL for i in (rep.items or []))
                self.health_log.append(rep.summary,
                                       "error" if crit else "success" if "✓" in rep.summary else "warning")
                for it in rep.items:
                    lvl = {"ok": "info", "warn": "warning", "critical": "error"}[it.severity]
                    when = tr(f"  (zuletzt: {it.last})", f"  (last: {it.last})") if it.last else ""
                    self.health_log.append(f"{it.label}: {it.count}{when}", lvl)
                    if it.count > 0:
                        self.health_log.append(f"    → {it.note}", lvl)
                for s in (rep.status or []):
                    lvl = {"ok": "info", "warn": "warning", "critical": "error"}[s.severity]
                    self.health_log.append(f"{s.label}: {s.value}", lvl)
                    self.health_log.append(f"    → {s.note}", lvl)
            self._on_main(lambda: self.btn_health.configure(state="normal"))
        threading.Thread(target=work, daemon=True).start()

    # ── Remnant Scan ────────────────────────────────────────────────────────────
    def _build_remnants(self, p):
        self._head(p, tr("Remnant-Scan — Reste anderer Tweak-Tools", "Remnant scan — leftovers of other tools"),
                   REMN_COLOR, tr(
            "Sucht nur lesend nach Überbleibseln fremder Optimierungs-Tools (WinRing0/inpout-Treiber, "
            "ISLC, TimerResolution-Autostarts, Fremd-Energiepläne, Razer Cortex). Es wird nichts "
            "entfernt — nur gemeldet.",
            "Looks (read-only) for leftovers of other optimisation tools (WinRing0/inpout drivers, "
            "ISLC, TimerResolution autostarts, foreign power plans, Razer Cortex). Nothing is removed "
            "— only reported."))
        self.btn_remn = button(p, tr("Scan starten", "Start scan"), self._run_remnants, kind="primary",
                               color=REMN_COLOR, height=32,
                               image=icon_image("search", on_color(REMN_COLOR), 14), compound="left")
        self.btn_remn.pack(anchor="w")
        self.remn_log = self._logbox(p)

    def _run_remnants(self):
        self.btn_remn.configure(state="disabled")
        self.remn_log.clear()
        self.remn_log.append(tr("Scanne nach Fremd-Tweak-Resten …", "Scanning for leftovers of third-party tweak tools …"), "header")

        def work():
            res = remnant_detector.scan()
            if not res.ok:
                self.remn_log.append(f"✗ {res.error}", "error")
            else:
                self.remn_log.append(res.summary,
                                     "warning" if any(i.present for i in res.items) else "success")
                for it in res.items:
                    if it.present:
                        self.remn_log.append(f"⚠ {it.label}: {it.detail}", "warning")
                        self.remn_log.append(f"    → {it.advice}", "info")
                    else:
                        self.remn_log.append(tr(f"✓ {it.label}: nichts gefunden", f"✓ {it.label}: nothing found"), "info")
            self._on_main(lambda: self.btn_remn.configure(state="normal"))
        threading.Thread(target=work, daemon=True).start()

    # ── Interrupts ──────────────────────────────────────────────────────────────
    def _build_irq(self, p):
        self._head(p, tr("Interrupts — MSI oder Leitung, je Gerät", "Interrupts — MSI or line, per device"),
                   IRQ_COLOR, tr(
            "Zeigt für jedes PCI-Gerät, ob es wirklich mit MSI (Message Signaled Interrupts) läuft oder "
            "noch mit dem alten Leitungs-Interrupt — gelesen aus dem, was Windows dem Gerät zugeteilt "
            "hat, nicht nur aus der Registry. Dazu Priorität und Kern-Zuordnung. Es wird nichts geändert.",
            "Shows for every PCI device whether it really runs with MSI (Message Signaled Interrupts) or "
            "still with the old line interrupt — read from what Windows allocated to the device, not "
            "only from the registry. Plus priority and core assignment. Nothing is changed."))
        bar = tk.Frame(p, bg=CARD_BG)
        bar.pack(fill="x")
        self.btn_irq = button(bar, tr("Geräte lesen", "Read devices"), self._run_irq, kind="primary",
                              color=IRQ_COLOR, height=32,
                              image=icon_image("search", on_color(IRQ_COLOR), 14), compound="left")
        self.btn_irq.pack(side="left")
        self.lbl_irq = tk.Label(bar, text="", font=F_MONO, fg=DIM, bg=CARD_BG, anchor="w")
        self.lbl_irq.pack(side="left", padx=12)
        tbl = Table(p, [("dev", tr("Gerät", "Device"), 290, "w"), ("kind", tr("Typ", "Type"), 80, "w"),
                        ("mode", tr("Modus", "Mode"), 120, "w"), ("msg", tr("Meldungen", "Messages"), 80, "center"),
                        ("prio", tr("Priorität", "Priority"), 80, "center"),
                        ("cores", tr("Kerne", "Cores"), 170, "w")], height=8, selectmode="browse")
        tbl.pack(fill="both", expand=True, pady=(10, 0))
        self.irq_tree = tbl.tree
        self.irq_tree.tag_configure("msi", foreground=GREEN)
        self.irq_tree.tag_configure("line", foreground=AMBER)
        self.irq_log = self._logbox(p, height=5)

    def _run_irq(self):
        self.btn_irq.configure(state="disabled")
        self.lbl_irq.configure(text=tr("Lese Geräte …", "Reading devices …"), fg=DIM)
        self.irq_log.clear()

        def work():
            res = interrupts.scan()

            def show():
                self.btn_irq.configure(state="normal")
                for row in self.irq_tree.get_children():
                    self.irq_tree.delete(row)
                if not res.ok:
                    self.lbl_irq.configure(text=f"✗ {res.error}", fg=AMBER)
                    return
                line = sum(1 for d in res.devices if d.mode == "line")
                self.lbl_irq.configure(text=interrupts.summary(res.devices), fg=GREEN if not line else AMBER)
                for d in res.devices:
                    self.irq_tree.insert("", "end", values=(
                        d.name, interrupts.kind_label(d.kind), interrupts.mode_text(d), d.messages,
                        interrupts.priority_text(d.priority), interrupts.cores_text(d)), tags=(d.mode,))
                said = False
                for d in res.devices:
                    for lvl, txt in interrupts.notes(d):
                        self.irq_log.append(f"{d.name}: {txt}", lvl)
                        said = True
                if not said:
                    self.irq_log.append(tr("✓ Nichts Auffälliges.", "✓ Nothing unusual."), "success")
            self._on_main(show)
        threading.Thread(target=work, daemon=True).start()

    # ── NVIDIA driver ───────────────────────────────────────────────────────────
    def _build_nv(self, p):
        self._head(p, tr("NVIDIA-Treiber — passt er zum Monitor?", "NVIDIA driver — does it fit the monitor?"),
                   NV_COLOR, tr(
            "Vergleicht G-Sync, V-Sync und FPS-Limit im Treiber mit der Bildwiederholrate des Hauptmonitors. Es sind "
            "dieselben Werte wie in der NVIDIA App. Bringt keine FPS: Es geht um ein Bild ohne Risse und um weniger "
            "Verzögerung.",
            "Compares G-Sync, V-Sync and the frame rate limit in the driver with the main monitor's refresh rate. They "
            "are the same values as in the NVIDIA app. No FPS gain: it is about a picture without tearing and less "
            "delay."))
        bar = tk.Frame(p, bg=CARD_BG)
        bar.pack(fill="x")
        self.btn_nv = button(bar, tr("Neu prüfen", "Check again"), self._run_nv, kind="primary", color=NV_COLOR,
                             height=32, image=icon_image("search", on_color(NV_COLOR), 14), compound="left")
        self.btn_nv.pack(side="left")
        self.btn_nv_set = button(bar, tr("Passend einstellen", "Set to fit"), self._nv_set, height=32)
        self.btn_nv_set.pack(side="left", padx=(8, 0))
        self.btn_nv_undo = button(bar, tr("Zurücksetzen", "Put back"), self._nv_undo, height=32)
        self.btn_nv_undo.pack(side="left", padx=(8, 0))
        self.lbl_nv = tk.Label(bar, text="", font=F_MONO, fg=DIM, bg=CARD_BG, anchor="w")
        self.lbl_nv.pack(side="left", padx=12)
        self._nv_rows = tk.Frame(p, bg=CARD_BG)
        self._nv_rows.pack(fill="x", pady=(12, 0))
        self.nv_log = self._logbox(p, height=5)
        self._nv_buttons(False)

    def _nv_buttons(self, on: bool):
        rep = self._nv_rep
        self.btn_nv.configure(state="normal" if on else "disabled")
        self.btn_nv_set.configure(state="normal" if on and rep and rep.changes else "disabled")
        self.btn_nv_undo.configure(state="normal" if on and rep and rep.can_undo else "disabled")

    def _run_nv(self, then: str = "", level: str = "info"):
        """Read and show; then = the result of a change, for the log."""
        self._nv_buttons(False)
        self.lbl_nv.configure(text=tr("Lese Treiber …", "Reading the driver …"), fg=DIM)
        self.nv_log.clear()
        if then:
            self.nv_log.append(then, level)
        self._nv_run += 1
        run = self._nv_run

        def work():
            shown = display_info.displays()             # the main monitor comes first
            if not shown:
                rep = nv_driver.Report(error=tr("Kein Monitor erkannt.", "No monitor found."))
            else:
                rep = nv_driver.check(shown[0].device, shown[0].current_hz)
            self._on_main(lambda: self._show_nv(rep))
            if not rep.ok:
                return
            full = nv_driver.check(shown[0].device, shown[0].current_hz, programs=True)      # a few seconds
            if run != self._nv_run:
                return
            if full.programs:
                self.nv_log.append(tr("Programme mit eigenen Werten (dort gilt nicht die globale Einstellung):",
                                      "Programs with values of their own (the global setting doesn't count there):"), "header")
                for name, text in full.programs:
                    self.nv_log.append(f"  {name}: {text}", "info")
            else:
                self.nv_log.append(tr("Kein Programm hat eigene Werte: Überall gilt die globale Einstellung.",
                                      "No program has values of its own: the global setting counts everywhere."), "info")
        threading.Thread(target=work, daemon=True).start()

    def _show_nv(self, rep):
        self._nv_rep = rep
        for w in self._nv_rows.winfo_children():
            w.destroy()
        colors = {nv_driver.OK: GREEN, nv_driver.HINT: AMBER, nv_driver.INFO: DIM}
        for ln in rep.lines:
            row = tk.Frame(self._nv_rows, bg=CARD_BG)
            row.pack(fill="x", pady=2)
            tk.Label(row, text={"ok": "✓", "hint": "⚠"}.get(ln.level, "•"), font=F_BB, fg=colors[ln.level], bg=CARD_BG,
                     width=2).pack(side="left", anchor="n")
            tk.Label(row, text=ln.label, font=F_BB, fg=TEXT, bg=CARD_BG, width=28, anchor="nw").pack(side="left", anchor="n")
            WrapLabel(row, text=ln.value + (f" — {ln.note}" if ln.note else ""), font=F_S,
                      fg=AMBER if ln.level == nv_driver.HINT else TEXT2, bg=CARD_BG).pack(side="left", fill="x", expand=True)
        if not rep.ok:
            self.lbl_nv.configure(text=f"✗ {rep.error}", fg=AMBER)
        elif rep.hints:
            n = len(rep.hints)
            self.lbl_nv.configure(text=tr(f"{n} Hinweis{'e' if n > 1 else ''} bei {rep.hz} Hz", f"{n} hint{'s' if n > 1 else ''} at {rep.hz} Hz"), fg=AMBER)
        elif rep.gsync == "on":
            self.lbl_nv.configure(text=tr(f"✓ passt zu {rep.hz} Hz", f"✓ fits {rep.hz} Hz"), fg=GREEN)
        else:
            self.lbl_nv.configure(text=tr("nichts einzustellen", "nothing to set up"), fg=DIM)
        self._nv_buttons(True)

    def _nv_blocked(self) -> bool:
        if not self._busy():
            return False
        messagebox.showinfo("NVIDIA", tr("Gerade läuft ein GPU-Test der App. Danach noch einmal.",
                                         "A GPU test of the app is running. Try again afterwards."), parent=self)
        return True

    def _nv_set(self):
        rep = self._nv_rep
        if not rep or not rep.changes or self._nv_blocked():
            return
        if not messagebox.askyesno(tr("Passend einstellen", "Set to fit"), tr(
                "In den globalen Einstellungen des NVIDIA-Treibers ändern?\n\n", "Change the NVIDIA driver's global settings?\n\n")
                + "\n".join(f"  • {c.text}" for c in rep.changes) + tr(
                "\n\nDie Werte von vorher werden gemerkt, „Zurücksetzen“ holt sie wieder. V-Sync in den Spielen bleibt aus.",
                "\n\nThe values from before are noted, \"Put back\" brings them back. V-Sync in the games stays off."),
                parent=self):
            return
        self._nv_change(lambda: nv_driver.apply(rep.changes))

    def _nv_undo(self):
        if self._nv_blocked():
            return
        self._nv_change(nv_driver.undo)

    def _nv_change(self, change):
        self._nv_buttons(False)

        def work():
            try:
                ok, msg = change()
            except Exception as e:
                ok, msg = False, str(e)
            self._on_main(lambda: self._run_nv(msg, "success" if ok else "error"))
        threading.Thread(target=work, daemon=True).start()
