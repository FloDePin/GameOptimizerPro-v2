"""
GameOptimizerPro Settings page
- Start with Windows, startup GPU profile
- Afterburner setup checker
- Restore point, registry backup
- System cleaner + Deep Clean
- About
"""

import os
import tkinter as tk
from tkinter import messagebox

import customtkinter as ctk

from core import registry_backup, restore_point, system_cleaner
from ui.components import (Card, CheckBox, Page, ResponsiveGrid, WrapLabel, button, run_async)
from ui.theme import (ACC, AMBER, CARD_BG, CARD_BG2, DIM, ERR, F_BB, F_MONO, F_S, F_XS, GREEN,
                      SLATE, TEXT, TEXT2, VIOLET, ctk_font, icon_image, on_color, tr)


class SettingsTab(Page):
    def __init__(self, parent, ab, monitor, startup_loader, **kw):
        super().__init__(parent, tr("Einstellungen", "Settings"),
                         tr("Start, Afterburner-Einrichtung, Sicherungen und Aufräumen",
                            "Start-up, Afterburner setup, backups and clean-up"),
                         color=SLATE, **kw)
        self.ab             = ab
        self.monitor        = monitor
        self.startup_loader = startup_loader
        self._canvas = self.body._parent_canvas        # the scrolling canvas of the page
        self._build()

    def _build(self):
        from core import app_settings
        b = self.body
        pad = dict(fill="x", padx=10, pady=(0, 14))

        # ── Start ─────────────────────────────────────────────────────────────
        st = Card(b, tr("Start", "Start-up"), accent=SLATE)
        st.pack(**pad)
        self.v_autostart = tk.BooleanVar(value=False)
        self.sw_autostart = ctk.CTkSwitch(
            st.body, text=tr("Mit Windows starten (ohne Abfrage beim Anmelden)",
                             "Start with Windows (no prompt at sign-in)"),
            variable=self.v_autostart, command=self._toggle_autostart, font=ctk_font(13),
            progress_color=ACC, state="disabled")
        self.sw_autostart.pack(anchor="w", pady=4)
        self.v_autostart_admin = tk.BooleanVar(value=False)
        self.sw_autostart_admin = ctk.CTkSwitch(
            st.body, text=tr("… mit Administratorrechten", "… with administrator rights"),
            variable=self.v_autostart_admin, command=self._toggle_autostart_admin, font=ctk_font(13),
            progress_color=AMBER, state="disabled")
        self.sw_autostart_admin.pack(anchor="w", padx=(26, 0), pady=(0, 2))
        WrapLabel(st.body, text=tr(
            "Ohne Administratorrechte laufen Anzeige, Tray und GPU-Wächter. Für Tweaks, Tunes und GPU-Profile unten "
            "links auf „Ohne Admin-Rechte“ klicken: Die App startet dann als Administrator neu.",
            "Without administrator rights the monitoring, the tray and the GPU watchdog run. For tweaks, tunes and GPU "
            "profiles click 'Not elevated' at the bottom left: the app then restarts as administrator."),
            font=F_XS, fg=DIM, bg=CARD_BG, justify="left", anchor="w").pack(fill="x", padx=(26, 0), pady=(0, 6))
        self._load_autostart()

        self.v_load_startup = tk.BooleanVar(value=bool(app_settings.get("load_startup_profile", True)))
        self.sw_load_startup = ctk.CTkSwitch(
            st.body, text=tr("Tray-Standard-GPU-Profil beim Start automatisch laden",
                             "Load the tray-default GPU profile at start-up"),
            variable=self.v_load_startup, font=ctk_font(13), progress_color=ACC,
            command=lambda: app_settings.set("load_startup_profile", bool(self.v_load_startup.get())))
        self.sw_load_startup.pack(anchor="w", pady=4)

        self.v_check_updates = tk.BooleanVar(value=bool(app_settings.get("check_updates", True)))
        self.sw_check_updates = ctk.CTkSwitch(
            st.body, text=tr("Beim Start auf Updates prüfen (neue Versionen von GitHub laden)",
                             "Check for updates at start-up (download new versions from GitHub)"),
            variable=self.v_check_updates, font=ctk_font(13), progress_color=ACC,
            command=lambda: app_settings.set("check_updates", bool(self.v_check_updates.get())))
        self.sw_check_updates.pack(anchor="w", pady=4)

        self.v_close_to_tray = tk.BooleanVar(value=bool(app_settings.get("close_to_tray", True)))
        self.sw_close_to_tray = ctk.CTkSwitch(
            st.body, text=tr("Beim Schließen im Infobereich (Tray) weiterlaufen — aus: das X beendet die App",
                             "Keep running in the tray when closed — off: the X quits the app"),
            variable=self.v_close_to_tray, font=ctk_font(13), progress_color=ACC,
            command=lambda: app_settings.set("close_to_tray", bool(self.v_close_to_tray.get())))
        self.sw_close_to_tray.pack(anchor="w", pady=4)
        row = tk.Frame(st.body, bg=CARD_BG)
        row.pack(fill="x", pady=(8, 0))
        button(row, tr("Startup-Profil jetzt laden", "Load startup profile now"), self._load_startup_now,
               height=30, image=icon_image("refresh", TEXT, 14), compound="left").pack(side="left")
        from core import updater
        self.btn_update = button(row, tr("Jetzt auf Updates prüfen", "Check for updates now"),
                                 self._check_updates_now, height=30,
                                 image=icon_image("refresh", TEXT, 14), compound="left")
        self.btn_update.pack(side="left", padx=(8, 0))
        lb = updater.local_build()
        self.lbl_update = WrapLabel(
            st.body, text=(tr(f"Installiert: v2.1 (Build {lb.build}", f"Installed: v2.1 (build {lb.build}")
                           + (f", {lb.date})" if lb.date else ")")) if lb.build else
            tr("Installiert: v2.1 (ohne Build-Nummer)", "Installed: v2.1 (no build number)"),
            font=F_S, fg=DIM, bg=CARD_BG)
        self.lbl_update.pack(fill="x", pady=(6, 0))
        self.lbl_startup_result = WrapLabel(st.body, text="", font=F_MONO, fg=DIM, bg=CARD_BG)
        self.lbl_startup_result.pack(fill="x", pady=(2, 0))

        # ── Afterburner setup ─────────────────────────────────────────────────
        abc = Card(b, tr("Afterburner-Einrichtung", "Afterburner setup"),
                   subtitle=tr("Was der GPU-Tuner braucht — ✗-Zeilen sagen, wo du es einschaltest.",
                               "What the GPU tuner needs — ✗ rows tell you where to switch it on."),
                   accent=ACC)
        abc.pack(**pad)
        button(abc.actions, tr("Setup prüfen", "Check setup"), self._run_setup_check, kind="ghost",
               height=28, image=icon_image("refresh", TEXT2, 14), compound="left").pack(side="right")
        self.setup_frame = tk.Frame(abc.body, bg=CARD_BG)
        self.setup_frame.pack(fill="x")

        # ── Safety: restore point + registry backup ───────────────────────────
        duo = ResponsiveGrid(b, min_width=360, max_cols=2, gap=14)
        duo.pack(**pad)
        rp = Card(duo, tr("Wiederherstellungspunkt", "Restore point"), accent=GREEN)
        duo.add(rp)
        WrapLabel(rp.body, text=tr(
            "Erstellt einen Windows-Wiederherstellungspunkt als Sicherheitsnetz — am besten VOR dem "
            "Anwenden von Tweaks. Braucht Admin-Rechte und aktivierten Computerschutz; Windows erlaubt "
            "standardmäßig höchstens einen Punkt pro 24 h.",
            "Creates a Windows restore point as a safety net — best BEFORE applying tweaks. Needs admin "
            "rights and System Protection; by default Windows allows one point per 24 h."),
            font=F_XS, fg=DIM, bg=CARD_BG).pack(fill="x")
        self.btn_restore = button(rp.body, tr("Wiederherstellungspunkt erstellen", "Create restore point"),
                                  self._create_restore_point, kind="primary", color=GREEN, height=30,
                                  image=icon_image("shield", on_color(GREEN), 14), compound="left")
        self.btn_restore.pack(anchor="w", pady=(10, 0))
        self.lbl_restore = WrapLabel(rp.body, text="", font=F_MONO, fg=DIM, bg=CARD_BG)
        self.lbl_restore.pack(fill="x", pady=(6, 0))

        rb = Card(duo, "Registry-Backup", accent=VIOLET)
        duo.add(rb)
        WrapLabel(rb.body, text=tr(
            "Exportiert alle Registry-Zweige, die die Tweaks anfassen können, als .reg-Dateien — zum "
            "Zurückspielen genügt ein Doppelklick. Vor jedem Stapel-Apply und jedem Revert-All passiert "
            "das automatisch; hier kannst du zusätzlich jederzeit von Hand sichern.",
            "Exports every registry branch the tweaks can touch as .reg files — double-click to restore. "
            "This happens automatically before every batch apply and revert-all; here you can back up "
            "by hand at any time."), font=F_XS, fg=DIM, bg=CARD_BG).pack(fill="x")
        rbb = tk.Frame(rb.body, bg=CARD_BG)
        rbb.pack(fill="x", pady=(10, 0))
        self.btn_regbackup = button(rbb, tr("Registry sichern", "Back up registry"),
                                    self._create_registry_backup, kind="primary", color=VIOLET, height=30,
                                    image=icon_image("save", on_color(VIOLET), 14), compound="left")
        self.btn_regbackup.pack(side="left", padx=(0, 6))
        button(rbb, tr("Ordner öffnen", "Open folder"), self._open_backup_folder, height=30,
               image=icon_image("folder", TEXT, 14), compound="left").pack(side="left")
        self.lbl_regbackup = WrapLabel(rb.body, text="", font=F_MONO, fg=DIM, bg=CARD_BG)
        self.lbl_regbackup.pack(fill="x", pady=(6, 0))

        # ── System cleaner ────────────────────────────────────────────────────
        cl = Card(b, "System Cleaner & Deep Clean", accent=AMBER)
        cl.pack(**pad)
        WrapLabel(cl.body, text=tr(
            "Immer: Benutzer-Temp, Windows-Temp, CrashDumps — nur Dateien, die älter als 24 Stunden sind "
            "(frische Temp-Dateien laufender Programme bleiben). Optional (Deep Clean): die angehakten "
            "Ziele unten. Niemals Dokumente oder Browserprofile (Passwörter, Verlauf, Lesezeichen). "
            "Dateien in Benutzung werden übersprungen und zählen nicht als freigegeben.",
            "Always: user temp, Windows temp, crash dumps — only files older than 24 hours (fresh temp "
            "files of running programs stay). Optional (Deep Clean): the ticked targets below. Never "
            "documents or browser profiles (passwords, history, bookmarks). Files in use are skipped "
            "and not counted as freed."), font=F_XS, fg=DIM, bg=CARD_BG).pack(fill="x", pady=(0, 8))
        self._deep_vars: dict[str, tk.BooleanVar] = {}
        for key, (_label, _desc, confirm) in system_cleaner.DEEP_GROUPS.items():
            label, desc = system_cleaner.group_text(key)
            row = tk.Frame(cl.body, bg=CARD_BG)
            row.pack(fill="x", pady=3)
            v = tk.BooleanVar(value=False)
            self._deep_vars[key] = v
            CheckBox(row, v, accent=AMBER, bg=CARD_BG).pack(side="left", anchor="n", padx=(0, 8))
            txt = tk.Frame(row, bg=CARD_BG)
            txt.pack(side="left", fill="x", expand=True)
            tk.Label(txt, text=label, font=F_BB, fg=AMBER if confirm else TEXT, bg=CARD_BG,
                     anchor="w").pack(fill="x")
            WrapLabel(txt, text=desc, font=F_XS, fg=DIM, bg=CARD_BG).pack(fill="x")
        cb = tk.Frame(cl.body, bg=CARD_BG)
        cb.pack(fill="x", pady=(10, 0))
        button(cb, tr("Scannen", "Scan"), self._cleaner_scan, height=30,
               image=icon_image("search", TEXT, 14), compound="left").pack(side="left", padx=(0, 6))
        self.btn_clean = button(cb, tr("Bereinigen", "Clean"), self._cleaner_clean, kind="primary",
                                color=AMBER, height=30)
        self.btn_clean.pack(side="left")
        self.lbl_cleaner = tk.Label(cl.body, text=tr("Noch nicht gescannt.", "Not scanned yet."), font=F_MONO, fg=DIM,
                                    bg=CARD_BG, justify="left", anchor="w")
        self.lbl_cleaner.pack(fill="x", pady=(8, 0))

        # ── About ─────────────────────────────────────────────────────────────
        about = Card(b, tr("Über", "About"), accent=SLATE)
        about.pack(fill="x", padx=10, pady=(0, 10))
        tk.Label(about.body, text="GameOptimizerPro v2.1 — by FloDePin", font=F_BB, fg=TEXT,
                 bg=CARD_BG, anchor="w").pack(fill="x")
        WrapLabel(about.body, text=tr(
            "All-in-one Windows- & GPU-Optimizer · GPU-Tuner (NVML + MAHM + Afterburner) · "
            "Oberfläche: CustomTkinter",
            "All-in-one Windows & GPU optimizer · GPU tuner (NVML + MAHM + Afterburner) · "
            "UI: CustomTkinter"), font=F_XS, fg=DIM, bg=CARD_BG).pack(fill="x")

        # Run setup check on init
        self.after(200, self._run_setup_check)

    def _on_wheel(self, e):
        if self._canvas.yview() != (0.0, 1.0):
            self._canvas.yview_scroll(int(-1 * (e.delta / 120)) * 20, "units")

    # ── Start ─────────────────────────────────────────────────────────────────

    def _load_autostart(self):
        sl = self.startup_loader
        if not sl:
            return

        def read():
            on = sl.is_autostart_enabled() is True
            return on, on and getattr(sl, "autostart_is_admin", lambda: False)() is True
        run_async(self, read, self._show_autostart)

    def _show_autostart(self, state):
        on, admin = state if isinstance(state, tuple) else (False, False)
        self.v_autostart.set(on)
        self.v_autostart_admin.set(admin)
        self.sw_autostart.configure(state="normal")
        self.sw_autostart_admin.configure(state="normal" if on else "disabled")

    def _toggle_autostart(self):
        self._set_autostart(bool(self.v_autostart.get()), False)

    def _toggle_autostart_admin(self):
        admin = bool(self.v_autostart_admin.get())
        if admin and not messagebox.askyesno(
                tr("Mit Administratorrechten starten?", "Start with administrator rights?"),
                tr("Die App startet dann bei jeder Anmeldung mit Administratorrechten, ohne dass Windows fragt.\n\n"
                   "Der Nachteil: Ein Schadprogramm in deinem Konto könnte die Dateien der App oder von Python ändern und "
                   "bekäme so bei der nächsten Anmeldung ebenfalls Administratorrechte.\n\n"
                   "Nötig ist das nur, wenn beim Start ein GPU-Profil geladen oder Tweaks geprüft werden sollen. "
                   "Trotzdem einschalten?",
                   "The app then starts with administrator rights at every sign-in, without Windows asking.\n\n"
                   "The downside: malware in your account could change the files of the app or of Python and would get "
                   "administrator rights at the next sign-in as well.\n\n"
                   "It is only needed to load a GPU profile or to check the tweaks at start-up. Switch it on anyway?"),
                icon="warning", default="no", parent=self):
            self.v_autostart_admin.set(False)
            return
        self._set_autostart(True, admin)

    def _set_autostart(self, want: bool, admin: bool):
        sl = self.startup_loader
        if not sl:
            return
        for sw in (self.sw_autostart, self.sw_autostart_admin):
            sw.configure(state="disabled")

        def done(ok):
            if ok is not True:
                messagebox.showerror("Autostart", getattr(sl, "last_error", "") or tr(
                    "Konnte den Autostart nicht einrichten.\n"
                    "Stelle sicher, dass GameOptimizerPro als Administrator läuft.",
                    "Could not set up the autostart.\nMake sure GameOptimizerPro runs as administrator."))
            self._load_autostart()                # what Windows really has now
        run_async(self, (lambda: sl.set_autostart(True, admin=True)) if admin else (lambda: sl.set_autostart(want)), done)

    def _check_updates_now(self):
        """Same flow as at start-up, but it also says "up to date" / "offline"."""
        from ui.update_flow import UpdateFlow
        top = self.winfo_toplevel()
        flow = getattr(top, "update_flow", None)
        if flow is None:
            flow = top.update_flow = UpdateFlow(top)
        colors = {"info": DIM, "success": GREEN, "warning": AMBER, "error": ERR}

        def status(text, kind="info"):
            try:
                self.lbl_update.config(text=text, fg=colors.get(kind, DIM))
            except tk.TclError:
                pass
        flow.start(manual=True, on_status=status)

    def _load_startup_now(self):
        if not self.startup_loader:
            return
        self.lbl_startup_result.config(text=tr("Lade Profil über Afterburner …", "Loading the profile through Afterburner …"), fg=DIM)

        def done(res):
            ok, msg = res if isinstance(res, tuple) else (False, str(res))
            self.lbl_startup_result.config(text=msg, fg=GREEN if ok else AMBER)
        run_async(self, self.startup_loader.load_startup_profile, done)

    # ── Safety ────────────────────────────────────────────────────────────────

    def _create_restore_point(self):
        self.btn_restore.configure(state="disabled")
        self.lbl_restore.config(text="Erstelle Wiederherstellungspunkt … (kann bis zu 1 Min dauern)", fg=DIM)

        def done(res):
            ok, msg = res if isinstance(res, tuple) else (False, str(res))
            self.lbl_restore.config(text=msg, fg=GREEN if ok else AMBER)
            self.btn_restore.configure(state="normal")
        run_async(self, lambda: restore_point.create("GameOptimizerPro Tweaks"), done)

    def _create_registry_backup(self):
        self.btn_regbackup.configure(state="disabled")
        self.lbl_regbackup.config(text=tr("Sichere Registry-Zweige … (kann einen Moment dauern)", "Backing up registry branches … (can take a moment)"), fg=DIM)

        def done(res):
            if isinstance(res, Exception):
                self.lbl_regbackup.config(text=str(res), fg=AMBER)
            else:
                self.lbl_regbackup.config(text=res.summary(), fg=GREEN if res.ok else AMBER)
            self.btn_regbackup.configure(state="normal")
        run_async(self, lambda: registry_backup.create("Manual"), done)

    def _open_backup_folder(self):
        import subprocess as sp
        root = registry_backup.backup_root()
        try:
            os.makedirs(root, exist_ok=True)
            sp.Popen(["explorer.exe", root])
        except Exception as e:
            messagebox.showerror(tr("Fehler", "Error"), tr(f"Backup-Ordner konnte nicht geöffnet werden:\n{e}", f"The backup folder could not be opened:\n{e}"))

    # ── Cleaner ───────────────────────────────────────────────────────────────

    def _cleaner_targets(self):
        keys = [k for k, v in self._deep_vars.items() if v.get()]
        return (system_cleaner.get_targets()
                + system_cleaner.get_deep_targets([k for k in keys if k != "recyclebin"]),
                "recyclebin" in keys)

    def _cleaner_scan(self):
        self.lbl_cleaner.config(text=tr("Scanne …", "Scanning …"), fg=DIM)
        targets, with_bin = self._cleaner_targets()

        def work():
            system_cleaner.scan(targets)
            tf = sum(t.file_count for t in targets)
            tb = sum(t.bytes for t in targets)
            groups: dict[str, list] = {}
            for t in targets:
                if t.exists and t.file_count:
                    g = system_cleaner.group_text(t.key)[0] if t.key in system_cleaner.DEEP_GROUPS else t.label
                    acc = groups.setdefault(g, [0, 0])
                    acc[0] += t.file_count
                    acc[1] += t.bytes
            if with_bin:
                n, size = system_cleaner.recycle_bin_info()
                if n:
                    groups[tr("Papierkorb", "Recycle Bin")] = [n, size]
                    tf += n
                    tb += size
            lines = [tr(f"Gefunden: {tf} Dateien, {system_cleaner.human_size(tb)}", f"Found: {tf} files, {system_cleaner.human_size(tb)}")]
            for g, (n, size) in groups.items():
                lines.append(tr(f"   • {g}: {n} Dateien, {system_cleaner.human_size(size)}", f"   • {g}: {n} files, {system_cleaner.human_size(size)}"))
            return "\n".join(lines), (GREEN if tf else DIM)

        def done(res):
            if isinstance(res, Exception):
                self.lbl_cleaner.config(text=tr(f"Scan fehlgeschlagen: {res}", f"Scan failed: {res}"), fg=AMBER)
            else:
                self.lbl_cleaner.config(text=res[0], fg=res[1])
        run_async(self, work, done)

    def _cleaner_clean(self):
        targets, with_bin = self._cleaner_targets()
        deep = sorted({system_cleaner.group_text(t.key)[0] for t in targets if t.key})
        extra = ("\n\nDeep Clean: " + ", ".join(deep)) if deep else ""
        if not messagebox.askyesno(
            tr("Bereinigen", "Clean"),
            tr("Jetzt bereinigen?\n\nImmer: Temp-/Dump-Ordner. Dateien, die gerade in Benutzung "
            "sind, werden übersprungen.", "Clean now?\n\nAlways: temp / dump folders. Files in use right now are skipped.") + extra):
            return
        if with_bin and not messagebox.askyesno(
            tr("Papierkorb leeren", "Empty the Recycle Bin"),
            tr("Der Papierkorb ALLER Laufwerke wird endgültig geleert.\n\n"
            "Gelöschte Dateien sind danach nicht mehr wiederherstellbar. Fortfahren?", "The Recycle Bin of ALL drives is emptied for good.\n\nDeleted files can't be restored afterwards. Continue?"),
            icon="warning"):
            with_bin = False
        self.lbl_cleaner.config(text=tr("Bereinige …", "Cleaning …"), fg=DIM)
        self.btn_clean.configure(state="disabled")

        def work():
            res = system_cleaner.clean(targets)
            freed = res.bytes_freed
            bin_note = ""
            if with_bin:
                ok, size = system_cleaner.empty_recycle_bin()
                freed += size
                bin_note = (tr("   + Papierkorb geleert", "   + Recycle Bin emptied") if ok else tr("   (Papierkorb: nicht möglich)", "   (Recycle Bin: not possible)"))
            msg = (tr(f"✓ {res.files_deleted} Dateien gelöscht, "
                   f"{system_cleaner.human_size(freed)} freigegeben{bin_note}", f"✓ {res.files_deleted} files deleted, {system_cleaner.human_size(freed)} freed{bin_note}"))
            if res.errors:
                msg += tr(f"   ({res.errors} in Benutzung übersprungen)", f"   ({res.errors} skipped, in use)")
            return msg

        def done(msg):
            self.lbl_cleaner.config(text=str(msg), fg=AMBER if isinstance(msg, Exception) else GREEN)
            self.btn_clean.configure(state="normal")
        run_async(self, work, done)

    # ── Afterburner setup check ───────────────────────────────────────────────

    def _run_setup_check(self):
        for w in self.setup_frame.winfo_children():
            w.destroy()

        checks = []

        checks.append((
            tr("MSI Afterburner installiert", "MSI Afterburner installed"),
            self.ab.available,
            self.ab.exe or tr("Nicht gefunden — https://www.msi.com/Landing/afterburner", "Not found — https://www.msi.com/Landing/afterburner")
        ))

        checks.append((
            "NVML (nvidia-ml-py)",
            self.monitor.nvml.available,
            "OK" if self.monitor.nvml.available else "pip install nvidia-ml-py"
        ))

        mahm = self.monitor.mahm.available
        checks.append((
            tr("MAHM Shared Memory (Afterburner-Monitoring)", "MAHM shared memory (Afterburner monitoring)"),
            mahm,
            tr("✓ Afterburner-Monitoring wird gelesen", "✓ Afterburner monitoring is read") if mahm else
            tr("Afterburner starten und im Tray lassen", "Start Afterburner and leave it in the tray")
        ))

        try:
            ab_cfg = self.ab.check_ab_setup() if self.ab.available else {}
        except Exception:
            ab_cfg = {}
        no_cfg = tr("Afterburner einmal starten (legt Profiles\\MSIAfterburner.cfg an)", "Start Afterburner once (creates Profiles\\MSIAfterburner.cfg)")
        checks.append((
            "AB: Unlock Voltage Control",
            ab_cfg.get("voltage_control", False),
            "✓" if ab_cfg.get("voltage_control") else
            (no_cfg if not ab_cfg.get("cfg_found") else
             tr("AB → Einstellungen → Allgemein → Spannungssteuerung freischalten",
                "AB → Settings → General → Unlock voltage control"))
        ))
        checks.append((
            "AB: Unlock Voltage Monitoring",
            ab_cfg.get("voltage_monitoring", False),
            "✓" if ab_cfg.get("voltage_monitoring") else
            (no_cfg if not ab_cfg.get("cfg_found") else
             tr("AB → Einstellungen → Allgemein → Spannungsüberwachung freischalten",
                "AB → Settings → General → Unlock voltage monitoring"))
        ))
        # Ground truth: does Afterburner's monitoring export a voltage right now?
        # (4.6.6 keeps no graph list in its cfg until the page is changed.)
        volt = mahm and self.monitor.mahm.read().gpu_voltage_mv > 0
        if not mahm and ab_cfg.get("voltage_graph") is not None:
            volt = bool(ab_cfg.get("voltage_graph"))
        checks.append((
            tr("AB: Graph 'GPU-Spannung' aktiv", "AB: graph 'GPU voltage' on"),
            volt,
            tr("✓ Spannung wird geliefert", "✓ voltage is delivered") if volt else
            tr("AB → Einstellungen → Überwachung → Haken bei 'GPU-Spannung' (für V/F-Tuning)", "AB → Settings → Monitoring → tick 'GPU voltage' (for V/F tuning)")
        ))

        # Without these two, a reboot starts the card at stock clocks unless
        # GameOptimizerPro itself starts with Windows (it then loads the profile).
        checks.append((
            tr("AB: startet mit Windows", "AB: starts with Windows"),
            ab_cfg.get("start_with_windows", False),
            tr("✓ (dann kann GameOptimizerPro nach dem Tunen geschlossen bleiben)", "✓ (then GameOptimizerPro can stay closed after tuning)")
            if ab_cfg.get("start_with_windows") else
            (no_cfg if not ab_cfg.get("cfg_found") else
             tr("AB → Einstellungen → Allgemein → „Mit Windows starten“ (+ „Minimiert starten“) — sonst "
             "läuft die Karte nach einem Neustart auf Standard, bis du GameOptimizerPro öffnest", "AB → Settings → General → \u201cStart with Windows\u201d (+ \u201cStart minimized\u201d) — otherwise the card runs at stock after a restart until you open GameOptimizerPro"))
        ))
        try:
            apply_on = self.ab.startup_apply_enabled() if self.ab.available else None
        except Exception:
            apply_on = None
        checks.append((
            tr("AB: Übertaktung beim Systemstart anwenden", "AB: apply overclocking at system startup"),
            bool(apply_on),
            tr("✓ Afterburner setzt dein Profil beim Start selbst", "✓ Afterburner applies your profile at start-up itself") if apply_on else
            (tr("Profildatei der Karte nicht gefunden", "The card's profile file not found") if apply_on is None else
             tr("Profil laden (GPU-Tuner → Profile → Anwenden), dann im Afterburner-Hauptfenster das "
             "Windows-Symbol „Startup“ einschalten", "Load the profile (GPU Tuner → Profiles → Apply), then turn on the Windows icon \u201cStartup\u201d in Afterburner's main window"))
        ))

        if self.ab.available:
            gpu_cfg, why = self.ab.find_gpu_profile()
        else:
            gpu_cfg, why = None, tr("Afterburner nicht installiert", "Afterburner not installed")
        checks.append((
            tr("AB: Profildatei der Grafikkarte", "AB: the graphics card's profile file"),
            bool(gpu_cfg),
            os.path.basename(gpu_cfg) if gpu_cfg else why
        ))

        try:
            import ctypes
            admin = bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:
            admin = False
        checks.append((
            tr("Administrator-Rechte", "Administrator rights"),
            admin,
            tr("✓ Admin-Rechte vorhanden", "✓ running as administrator") if admin else
            tr("GameOptimizerPro.bat verwenden — fragt automatisch per UAC nach Admin",
               "Use GameOptimizerPro.bat — it asks for admin rights through UAC")
        ))

        try:
            import pystray, PIL      # noqa: F401
            tray_ok = True
        except ImportError:
            tray_ok = False
        checks.append((
            tr("Systemtray (pystray + Pillow)", "System tray (pystray + Pillow)"),
            tray_ok,
            "✓" if tray_ok else "pip install pystray Pillow"
        ))

        for i, (label, ok, detail) in enumerate(checks):
            bg = CARD_BG2 if i % 2 == 0 else CARD_BG
            row = tk.Frame(self.setup_frame, bg=bg)
            row.pack(fill="x")
            tk.Label(row, text="✓" if ok else "✗", font=("Segoe UI Semibold", 11),
                     fg=GREEN if ok else ERR, bg=bg, width=3).pack(side="left", padx=(6, 4), pady=5)
            tk.Label(row, text=label, font=F_S, fg=TEXT, bg=bg, width=44, anchor="w"
                     ).pack(side="left", pady=5)
            WrapLabel(row, text=detail, font=F_XS, fg=DIM if ok else AMBER, bg=bg
                      ).pack(side="left", fill="x", expand=True, padx=8, pady=5)
