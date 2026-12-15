<div align="center">

# ⚡ GameOptimizerPro v2.1

**Windows-Gaming-Optimierer mit einem GPU-Auto-Tuner, der die V/F-Kurve deiner Grafikkarte Punkt für Punkt vermisst — dazu 109 umkehrbare Windows-Tweaks, Spiel-Profile, ein BIOS-Guide und Stresstests.**

[![Version](https://img.shields.io/badge/version-2.1-d9480f?style=flat-square)](https://github.com/FloDePin/GameOptimizerPro-v2/releases)
[![CI](https://github.com/FloDePin/GameOptimizerPro-v2/actions/workflows/ci.yml/badge.svg)](https://github.com/FloDePin/GameOptimizerPro-v2/actions/workflows/ci.yml)
[![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4?style=flat-square&logo=windows)](https://www.microsoft.com/windows)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white)](https://python.org)
[![License](https://img.shields.io/badge/license-MIT-2da44e?style=flat-square)](LICENSE)

🇬🇧 [English](README.md) | 🇩🇪 **Deutsch**

<img src="docs/img/compare.png" alt="Profilvergleich: vier getunte Profile gegen Standard, Leistungs- und Effizienz-Balken" width="860">

<sub>Die Bilder zeigen die englische Oberfläche (Standardsprache); auf Deutsch umschalten per `EN/DE` in der Seitenleiste.</sub>

</div>

## Was die App macht

| | |
|---|---|
| 🎮 **GPU-Auto-Tuner** | Misst jeden Spannungspunkt einzeln und baut eine eigene V/F-Kurve — Ziele *Max. Leistung*, *Ausgewogen*, *Effizienz*. Dazu ein Schnell-Modus (Offset + Power-Limit). |
| ✅ **Geprüft, nicht geraten** | Jeder Schritt läuft mit dem Video-Encoder daneben (wie beim Aufnehmen oder Streamen); gespeichert wird nur, was FurMark, eine Rechenprüfung, einen Spiel-Endtest mit Lastwechseln und einen Härtetest (3D + Video-Encoder + Rechnen gleichzeitig) bestanden hat. Ein Wächter zeichnet Takt und Spannung auf, solange die App läuft, erkennt einen GPU-Hänger im Spiel binnen Sekunden und entschärft nur die betroffenen Kurvenpunkte — der nächste Tune hält dort mehr Abstand. |
| 📊 **Profilvergleich** | Jedes Profil gegen Standard im selben Benchmark: Punkte, Watt, Punkte pro Watt, Volllast am Power-Limit — die V/F-Kurven im Diagramm und ein geführter 3DMark-Vergleich auf der Stresstest-Seite. |
| 🛠 **109 Windows-Tweaks** | Mit Live-Prüfung (● aktiv · ◑ angewendet · ○ inaktiv), Presets von *Minimal* bis *Hard*, Registry-Backup vor jeder Änderung, *Zurücksetzen* für einen einzelnen Tweak oder alle — deine vorherigen Einstellungen kommen zurück. Dazu die Seite **Apps**: Store-Apps gezielt entfernen, Launcher, Spiel-Laufzeiten und Werkzeuge per winget installieren. |
| 🎯 **Spiel-Profile** | Pro Spiel-`.exe`: höhere CPU- und Datenträger-Priorität, auf Wunsch ohne Vollbildoptimierungen — Windows setzt das bei jedem Start selbst, ohne Hintergrundprozess. Läuft das Spiel, zeigt der Status, welche Priorität es wirklich bekommen hat. |
| 🖥 **BIOS-Guide** | 16 Plattformen (ab Intel 8. Gen / Ryzen 1000) mit Menüpfaden für ASUS, MSI, Gigabyte und ASRock; Live-Status nur dort, wo Windows ihn wirklich kennt. |
| 🩺 **Stresstest & Diagnose** | Ein Härtetest wie Spielen mit Aufnahme / Stream (3D, NVENC-Encoder, Rechnen und Speicher gleichzeitig), interner Stresstest, FurMark 1/2 und 3DMark mit Aufzeichnung, Gesundheitsbericht der letzten 30 Tage (inkl. Secure Boot, TPM, Speicherintegrität und BitLocker), Interrupt-Ansicht (MSI oder Leitungs-Interrupt je Gerät), ein NVIDIA-Check (passen G-Sync, V-Sync und FPS-Limit im Treiber zum Monitor?), Dienste- und Autostart-Manager, Bereinigung, Dashboard. |

<p align="center"><img src="docs/img/gpu-tuner.png" alt="GPU-Tuner: Rundum-Modus mit Ziel und Parametern" width="49%"> <img src="docs/img/optimizer.png" alt="Optimierer-Presets von Minimal bis Hard" width="49%"></p>

## Installation in 4 Schritten

1. Oben **Code → Download ZIP** klicken und in einen eigenen Ordner in deinem Benutzerordner entpacken, z. B. `C:\Users\<du>\GameOptimizerPro` (Ordner direkt auf einem Laufwerk darf jedes Konto des PCs ändern).
2. **`GameOptimizerPro.bat`** doppelklicken und die Windows-Abfrage bestätigen. Der erste Start richtet sich selbst ein: ohne Python bietet er die Installation von Python 3.14 an (fragt vorher), danach lädt er die benötigten Pakete (einmalig, ca. eine Minute). Danach aktualisiert sich die App selbst (*Einstellungen → Nach Updates suchen*) — nur mit Updates, die der Entwickler signiert hat.
3. Für die GPU-Last des Tuners: **`install.bat`** doppelklicken und bei der GPU-Last-Frage **J** wählen (`cupy`, ca. 1–2 GB, kein CUDA-Toolkit nötig).
4. Für den GPU-Tuner: [MSI Afterburner](https://www.msi.com/Landing/afterburner/graphics-cards) installieren und einrichten (unten). Empfohlen: [FurMark 2](https://geeks3d.com/furmark/) in einen Ordner `FurMark_win64` neben der App legen — der Tuner vergleicht mit dessen Benchmark.

<details>
<summary><b>MSI Afterburner einrichten</b> (einmalig, ca. 2 Minuten)</summary>

1. Afterburner → Einstellungen → **Allgemein**: **„Spannungssteuerung freischalten“** und **„Spannungsüberwachung freischalten“** anhaken (empfohlen: **„Mit Windows starten“**, **„Minimiert starten“**)
2. Einstellungen → **Überwachung**: die Graphen **GPU-Spannung** und **Leistung** aktivieren
3. Ohne etwas zu ändern auf **Speichern** und dann auf **Platz 1** klicken — das legt die Profildatei der Karte an, und Platz 1 behält deine Werkseinstellungen. GameOptimizerPro schreibt in die Plätze 2–5.
4. Afterburner im Tray laufen lassen. *Einstellungen → Afterburner-Einrichtung* in der App prüft alles.
</details>

## GPU-Tuner: welcher Modus?

| Modus | Dauer | Wofür |
|---|---|---|
| **Rundum · Ausgewogen** | 70–105 min | Leistung **und** Effizienz über Standard — die Empfehlung |
| **Rundum · Max. Leistung** | 70–105 min | die höchste Punktzahl |
| **Rundum · Effizienz** | 75–110 min | Standard-Leistung (≥ 99 %) bei möglichst wenig Watt, auch unter Volllast (niedrigeres Power-Limit) — kühler, leiser |
| **Schnell (OC + UV)** | 40–70 min | ein Takt-Offset und ein Power-Limit, ohne eigene Kurve |

**Was das auf einer Testkarte brachte** (RTX 4080 — jedes Profil hat alle Endtests bestanden, auch den Härtetest):

<img src="docs/img/results-3dmark.de.svg" alt="3DMark gegen Standard: Speed Way +1,3 bis +2,5 %, Time Spy +1,3 bis +2,0 %, Schnell mit 299 statt 316 W" width="760">

| Profil | 3DMark Speed Way | Time Spy (Grafik) | Watt (Speed Way) |
|---|---:|---:|---:|
| Standard | 7434 | 28237 | 316 |
| Rundum · Effizienz | ▲ +2,4 % | ▲ +1,8 % | 314 |
| Rundum · Ausgewogen | ▲ +2,0 % | ▲ +1,7 % | 313 |
| Rundum · Max. Leistung | ▲ +2,5 % | ▲ +2,0 % | 315 |
| Schnell (OC + UV, 95 % Power-Limit) | ▲ +1,3 % | ▲ +1,3 % | 299 |

Unter Volllast hängt die Karte am Power-Limit: Die Kurve holt etwa 2 % mehr bei gleichem Strom, ein niedrigeres Power-Limit spart Strom — deshalb senkt *Effizienz* es jetzt auch. Stabilität geht vor: Dieselbe Karte ohne Härtetest sah auf dem Papier bis zu 2 % schneller aus, und eines dieser Profile ist beim Spielen mit Stream abgestürzt.

<img src="docs/img/hardness-cost.de.svg" alt="Was der Härtetest kostet: 1 bis 2 % Leistung je Modus; Effizienz zahlt in Strom (215 W → 237 W)" width="760">

Jede Karte ist anders — deine Werte zeigt der Profilvergleich in der App.

## Sicherheit

- Keine BIOS- oder Treiberänderungen — die GPU läuft über MSI Afterburner und NVML; der BIOS-Guide zeigt nur, was einzustellen ist.
- Jeder Tweak lässt sich einzeln oder komplett zurücksetzen; vor jeder Änderung ein Registry-Backup, vor jeder App-Entfernung ein Wiederherstellungspunkt (sonst ein Klick).
- *Abbrechen* setzt die GPU sofort auf Standard; der GPU-Wächter meldet Abstürze im Spiel (auch einen, der den PC neu startet) und entschärft das Profil dort, wo es gehakt hat.
- Der eigene Zustand der App (Einstellungen, welche Tweaks sie angewendet hat) wird absturzsicher mit letzter guter Kopie gespeichert; ihre Stresslasten enden mit der App, egal wie sie endet; unerwartete Fehler landen in `logs/app_errors.log`.

## FAQ

<details><summary>Muss die App die ganze Zeit laufen?</summary>

Nein. Die Tweaks und Spiel-Profile sind Windows-Einstellungen, und das GPU-Profil lädt Afterburner beim Start („Übertaktung beim Systemstart anwenden“).
</details>
<details><summary>AMD- oder Intel-Grafik?</summary>

Tweaks, BIOS-Guide, Stresstests und Diagnose laufen überall; der GPU-Tuner braucht eine NVIDIA-Karte (Afterburners V/F-Kurve + NVML).
</details>
<details><summary>Ärger mit Anti-Cheat?</summary>

Die App greift nie in Dateien oder Speicher eines Spiels ein; sie ändert nur Windows- und Afterburner-Einstellungen — und, wenn du im NVIDIA-Check den Knopf drückst, die globalen Treibereinstellungen, die auch in der NVIDIA App stehen. Ein Spiel-Profil sagt Windows nur, mit welcher Priorität das Spiel startet — manche Anti-Cheat-Systeme setzen sie zurück, das zeigt der Status in der App.
</details>

## Voraussetzungen

Windows 10 / 11 · Python 3.11+ (der Launcher bietet Python 3.14 an) · Admin-Rechte (der Launcher fragt per UAC) · für den GPU-Tuner: eine NVIDIA-Karte, MSI Afterburner und `cupy` (`install.bat` bietet es an); FurMark 2 empfohlen.

## Mehr

- 📖 [Alle Funktionen im Detail](docs/FEATURES.de.md) — samt Projektstruktur
- 📜 [Changelog](CHANGELOG.md) (Englisch)
- 🧪 2482 automatische Prüfungen in 59 Test-Suiten (`python tests\run_all_tests.py`), vor jedem Push
- 🤝 Pull Requests sind willkommen — bei größeren Änderungen bitte zuerst ein Issue öffnen.

<div align="center">

MIT-Lizenz · gemacht von FloDePin

</div>
