# GameOptimizerPro v2.1 — all features

🇬🇧 **English** | 🇩🇪 [Deutsch](FEATURES.de.md) · [← back to the README](../README.md)

Everything the app does, in detail. Results quoted from live runs are from one test card; every card differs.

## ✨ Features

### 🖥 Interface
- **Modern dark UI built with CustomTkinter** — sidebar navigation with icons, rounded cards, dark title bar
- **Adapts to the window width** — texts wrap, card grids reflow between 1 and 4 columns (preset list, BIOS guide, dashboard); nothing is cut off at fixed widths any more
- The GPU tuner's **log is visible at every window size**; sub-pages switch with segmented bars (the mouse wheel no longer flips tabs by accident)
- Remembers window size and position; **Ctrl+1 … Ctrl+9** jump to the pages; pages are built on first use and hidden pages don't poll sensors
- The optimizer list has a **search box**; rows highlight under the pointer and the whole row toggles

### 🎮 GPU Auto-Tuner
- **2 Tune Modes:** **All-round** (the default, below) and **Quick (OC + UV)**. The former "Overclock" / "Undervolt" modes are covered by the All-round goals *Max performance* / *Efficiency* — per voltage point instead of one offset for the whole curve, and as a real undervolt instead of a lower power limit
- **Any result into any Afterburner slot:** right click a run in the tune history (or a profile, or its "To Afterburner slot … ▾" button) → slot 1–5. The menu shows what each slot holds now ("curve · memory +1000 · power 100 %", "empty"), asks before overwriting it, slot 1 is marked as your own; Afterburner restarts briefly and applies it. Profiles can be **renamed** (button or right click — the tune history still finds them under their old name)
- **Quick (OC + UV, 40–70 min) — how it searches:** raises the core offset step by step (e.g. +15 MHz); on a failure it returns to the **last stable value and halves the step** (15 → 7 → 5 MHz), so it converges on the edge of stability with ±5 MHz precision. The power limit goes down to the **lowest value that costs at most 3 % performance** under full load. Then **60 MHz come off the offset found** (a uniform offset also moves the top of the curve, where games boost). A 2-minute final test plus the **game test** (below) verify the exact profile that is saved.
- **All-round mode (the most thorough — 70–105 min)** — inspired by Yuri "1usmus" Bubliy's HYDRA: instead of one offset for the whole curve, **every voltage point is measured on its own** (every 25 mV — 50 mV is selectable and faster — from the highest voltage the card reaches down to 850 mV; points below the card's minimum voltage under load are skipped after one test, and that minimum is remembered per card — the next tune plans its points only down to it; the curve is flattened at the point, a light boost load keeps the card exactly on it, the last 15 s of every step are **load changes** at that point (where tight points fail — live, a point found with the steady load alone failed ~100 MHz lower under 3D + encoder + load changes), every result is checked; +15 MHz until a failure, then halved down to 5 MHz; "Core max" is only an upper bound per point here, 100 MHz above the classic modes' limit). From the points the tuner builds **its own V/F curve** (**45 MHz safety, 60 MHz at the top points** where games boost, +30 where the driver had to restart or the GPU hung), checks it under FurMark, overclocks the memory with **the whole card under load** (FurMark and verified memory copies at the same time: +500 → +1000 in 100-MHz steps on an RTX 40; used: the highest step that passed minus 200 MHz), then **benchmarks curve caps every 25 mV with FurMark 2** (Balanced and Efficiency: plus a fine search halfway to the neighbouring cap) and picks by your **goal**:
  - **Max performance** — the highest score (equal within the noise: the more frugal setting; a higher power limit only if the card ran into it at stock)
  - **Balanced** — performance **and** efficiency above stock, as evenly as possible (the smaller of the two gains counts); if no setting beats stock in both: at least half of the measured gain, of those the most points per watt
  - **Efficiency (undervolt)** — stock performance (≥ 99 %) at the lowest power draw; once the curve has passed every final test, the **power limit** goes down as far as the curve still does stock's work under the compute load (which runs into the power limit like 3DMark and heavy games — there the curve alone saves little; live: 3DMark at the power limit, the curve profiles drew 313–315 W like stock's 316 W, a 95 % limit 299 W); a curve already short of stock's work at 100 % keeps the 100 % limit

  Final test: **5 minutes of FurMark plus 2 minutes of compute-checked load, then the game test**; on any failure the same test runs once more with the memory at stock — it fails again: the curve is the cause (the points around the voltage where the card failed −15 MHz), it passes: the memory (−100 MHz). The next try starts with the test that failed (minutes, not the whole half hour); once it passes, every final test runs again in one go — saved is only what passed all of them (up to 12 tries). A crashed benchmark candidate steps back and re-measures all candidates; a benchmark that ends far too early or far below stock (a driver that isn't clean after a crash) stops the tune and says "restart the PC". At the end a **report** (log, text file, "Report" button): every point found → used, every candidate with points/W, a fair **before → after** with the same benchmark, recommendations. Without a saved profile the search starts at a **cautious value for the card's generation**. *Live on a test card (RTX 40 series, round 13, 50-mV points): FurMark 7269 → 7538 points (+3.7 %), average clock 2790 → 2880 MHz, curve 1075 mV → 2940 MHz … 925 mV → 2560 MHz, memory +1000, final test passed. Round 15 (points every 25 mV, max clock gain +350 per point): 7415 → 7542 points (+1.7 % — the stock run was 2 % higher than the day before; the tuned result is the same, 7542 vs 7538), 2790 → 2880 MHz, 925 mV now 2576 MHz (was capped at 2560), 900–850 mV skipped (the card runs ≥ 925 mV under this load), memory +1000, final test passed.*
- **Memory overclock ("Speicher mit übertakten", on by default in both modes):** the same stage as in the All-round mode — after core and power limit the memory offset starts at a cautious value per card generation (+500 on an RTX 40) and goes up in 100-MHz steps to "Mem Max" (+1000 on an RTX 40), every step with **the whole card under load** (FurMark 2 and the stress worker's verified memory copies at the same time, so errors show at once). Used: **the highest step that passed minus 200 MHz**; if the bandwidth drops although the clock rises, the memory is already retrying bad transfers (EDC) — that counts as the edge; a failed final test takes memory back by 100 MHz. **The check can't starve:** Windows gives the window in front priority on the GPU — measured live: with FurMark in front the verified copies fell from 244 to 13 GB/s, i.e. one compare every ~8 s. So the tuner starts FurMark without the focus, the copies are compared at least twice a second, and a step whose check got too little GPU time is repeated once and never raises the memory. Adds about 6–10 minutes. (Until round 13 this stage took the bandwidth peak of a memory-only load — in the live run that was +1500 MHz and gave green speckles in FurMark.)
- **Game-like load for the OC search:** a constant full load keeps the card at its power limit (~2500 MHz), but games crash at the *boost* point. The OC steps and the final test alternate heavy load with half-duty load that reaches the high-clock / high-voltage point games use (measured on the test card: 2790 MHz @ 1075 mV, the point where games boost)
- **Instability is detected by wrong results, not only by crashes** — the stress worker repeats the same matrix product and compares every result with the first one (the gpu-burn / OCCT method); a single wrong value fails the step. Running into the power limit is treated as normal; only thermal / hardware slowdowns count as a limit
- Automated step-by-step stability testing with stress worker — **refuses to tune without real GPU load** (measured during the baseline; ≥ 70 %), because an OC/UV test on an idle GPU would store unstable values as "stable". GPU load comes from the stress worker via `cupy` (`pip install "cupy-cuda12x[ctk]"` — `install.bat` offers it) or from FurMark running in parallel
- **A failed final test is not the end:** the tuner finds the cause (the failed test again with the memory at stock, at least twice as long as the failure took: core or memory?), takes one step back exactly there (the power limit for heat) and tests again — only a configuration that passed the final test is ever saved. The final tests run the most sensitive first (compute check, hardness test, game test, then FurMark). A FurMark window closed by hand repeats that run once instead of ending the tune.
- **Learned per card:** a point that failed a final test is kept (with the clock that failed) — the next tune starts it one step lower and its load-change check confirms it, and the search no longer climbs above what would be capped anyway (that is where the driver resets happened); *GPU page → Forget* after a cleaning, new thermal paste or another driver. When step-backs push the profile below its goal (Efficiency: 99 % of stock), the report says so. Before a tune starts, a **pre-start check** warns about a busy GPU or a driver error in the last hour; while it runs, the GPU page shows the **time left** (it learns the time per point as it goes). After a tune that caused driver resets, the app says to **restart before playing** (log and tray). The PC is kept awake while a tune or stress test runs
- **Abort really stops**: the running stress step ends immediately, the GPU goes back to stock (offsets 0, factory power limit) and nothing is applied afterwards; exiting the app or switching the language during a tune does the same. If Afterburner refuses the stock values, the log says so and the next app start puts it right
- **Game test after the final test (both modes)** — what a game does that steady tests don't: 1 min cool-down with the settings applied (a cold card runs its curve higher), 5 min of **load changes at the top clock** (bursts of random length with short pauses — where the supply voltage dips), 4 min at the boost point. Every result checked; a failure steps back and runs the final test again. *(A game can hang — D3D12 "device hung" — on a profile that passed every steady test; this catches more of that.)*
- **Test with the video encoder running (both modes, on by default, no extra time):** every stability step — each curve point, the OC steps, the final and the game test — runs with the encoder load (NVENC, 60 frames/s) next to it; a wrong frame, a stalled encoder or a wrong result fails the step. *Why: a curve found with single loads computed wrong within minutes with the encoder running — from the core curve, not the memory overclock, and never at stock.* The baseline, the power-limit steps and the benchmarks run without it, so the performance numbers stay comparable. Without NVENC the steps run as before
- **Hardness test at the end (both modes, +13 min, on by default):** after the game test, several loads at once — 3D (FurMark), the video encoder (NVENC), compute and memory — like a game that is recorded or streamed (see *Stress Test*). Its harshest phase (game + recording + compute, 150 s) already opens the final tests as a **load-change check**: tight settings fail there first, so a failure costs minutes. A failure is cross-checked with the memory at stock and lowers either the points around the voltage of the fault by one step (unknown voltage: the whole curve; Quick: the core offset) or the memory, like any other failure. Then, in the All-round mode, the after benchmark — always at the very end, on exactly the profile that is saved
- **Hang detection:** a test load that stops delivering results for 8 s fails as "GPU hangs" (it used to count as passed until a driver reset killed it)
- **GPU watchdog:** at every app start, GPU hang / driver reset events since the applied profile was set (own tunes and stress tests left out) → "make safer", "stock" or "keep"
- **Flight recorder + live watch:** while the app runs (window or tray) clock, voltage, power, temperature and load are recorded once a second (the last minute also on disk, so a crash that restarts the PC leaves it behind), and the event log is read every few seconds. A game's GPU hang gives a Windows notification — no window over the game; the dialog comes when you are back in the app. It names the state just before the hang (e.g. "1050 mV / 2880 MHz") and offers to lower **only the curve points involved** by 30 MHz; if the same points fail again, the whole profile is made safer. An unexpected restart counts only when the card was under load until the recording ended. Where games hung, the next tune adds 30 MHz margin
- **Make safer** (profiles: button or right click): a copy with the curve / core −30 MHz and memory −200 MHz, then the slot menu to apply it. Applying a profile that has such a safer copy asks first ("use the safer one?")
- **One instance at a time:** "close to tray" only hides the window — a second start now brings the running app to the front instead of starting a second copy next to it
- **What the PC boots with:** Afterburner applies its own boot entry at every Windows start (with "Apply
  overclocking at system startup" on). The app now sets it to the profile you apply; while a tune tests
  steps it holds the profile you had before (never a step under test), at the end the saved profile.
  After applying, the GPU tab says whether Afterburner also loads the profile at Windows start
- TDR (GPU driver timeout) detection via Windows Event Log — every second of a test step is looked at, up to its last one (a reset in a step's last seconds used to be blamed on the next step)
- Crash Recovery — automatically restores last stable profile on next boot
- Live Voltage/Clock/Temp graph during tuning
- Integrates with **MSI Afterburner** (MAHM Shared Memory for real mV readings — parser follows Afterburner's documented layout; reconnects automatically when Afterburner is started later; a monitoring section that stops updating — e.g. after Afterburner was killed — is detected within 8 s and dropped instead of showing frozen values; GPU values come from NVML first)
- GPU generation auto-detection (Pascal → Blackwell / RTX 50) with **cautious start values and limits per generation**. AMD (RX 5000–9000) and Intel Arc are recognised but **not supported** by the tuner (it needs Afterburner's NVIDIA V/F curve and NVML) — the GPU tab says so and points to AMD Adrenalin's / Intel Graphics Software's own auto tuning instead of failing
- **Applies profiles through MSI Afterburner's real per-GPU profile** (`Profiles\VEN_…cfg`, picked by the card's PCI ID): core/memory offset, power limit and a real flat V/F curve for the undervolt. Afterburner only reads that file at start-up, so it is **restarted briefly** (minimized) when new values are applied; identical values are just re-sent. The original file is backed up once per session. *Status: verified live on an RTX 40 card with Afterburner 4.6.6 — a profile written by the app was applied by Afterburner (power limit read back via NVML), identical values were re-applied without a restart, reset to stock worked and the original file came back byte-exact. Complete end-to-end tunes on real hardware: OC + UV (round 10) and the All-round tuner (round 13, see above).* Fan settings stay in Afterburner.

### ⚡ Stress Test
- **Hardness test — like gaming while recording / streaming** (10 / 20 / 45 min): several loads at once in combinations that change every 2.5 min — 3D (FurMark: OpenGL / Vulkan, light like a game under an FPS cap and heavy with 8x MSAA), the **video encoder** (NVENC, H.264 at 60 frames/s, every frame drawn and scaled by CUDA first, as OBS does with "GPU scaling"), verified load changes at the top of the curve and verified memory copies. A short idle gap between the phases makes the card clock up from idle with everything starting at once. Every compute result and every converted frame is checked; a load that stops answering is a hung GPU; the System log is read every 2 s. It tests the profile applied now and changes nothing — after a failure it names the phase and the state just before it and offers to lower **only the curve points involved**. *Why: a profile can pass every single-load test and still compute wrong with the encoder running next to it — measured in about one of four 25-s runs, never at stock.* The encoder load uses the driver's own `nvEncodeAPI64.dll` (no extra package); without NVENC the test runs without it. The loads end on request, not by a kill: ending GPU work by force while another program encodes makes the driver log nvlddmkm 153 by itself
- **Internal stability test** — built-in GPU/CPU stress worker with configurable duration and a **max-temp auto-abort**; includes a dead-man switch so it never leaves an orphaned 100%-CPU process behind. Fails on **wrong results (computation errors)**, a **worker crash or a TDR**, reports the **average GPU load**, and says plainly "no GPU stress" instead of "passed" when the GPU wasn't loaded (no `cupy`); a stopped test reports no result
- **FurMark 1 and FurMark 2** — detected next to the app, in the usual install folders or where you point it (remembered after a restart), shown with version; FurMark 2 gets its own command line (`--demo … --max-time …`) with a **demo choice** (OpenGL / Vulkan, Knot), resolution incl. your native one and duration. **8x MSAA by default**: with an FPS limit or the driver's forced VSync/G-SYNC (a normal gaming setup) FurMark otherwise renders at the cap and loads the GPU only ~45 % — the app reads FurMark's own FPS/load and says so
- **3DMark** — found in every Steam library (or a standalone install), started through Steam; you pick the test in 3DMark (command-line stress tests exist only in the Professional Edition)
- **3DMark comparison of the profiles** — tick the profiles that sit in Afterburner slots: the app applies one after the other (stock last, in a borrowed slot that is restored), waits until the card is at most 45 °C, you start the test in 3DMark (e.g. Speed Way, demo off), the app reads every result file itself (the graphics score), measures the board power while the card is loaded and books both on the profile that was active — two or three runs each; at the end the profile from before is active again (none known: the boot profile) and the profile comparison shows *3DMark … vs stock*. A run started before the cool-down ended is not counted — the page says so; *Launch 3DMark* works during the comparison, every other GPU test waits for it
- **Recording while FurMark / 3DMark runs** — peak temperature, average and minimum clock under load, maximum power and **driver resets (TDR)**, with a summary at the end ("no driver reset" / "not stable!")

### 🔊 Audio Optimization
- **Low-latency audio tweaks** for gaming — disable audio enhancements, exclusive audio lock. Windows 11 (26H2) locks these endpoint settings in the registry even for administrators, so both tweaks go through the **Windows audio API** (IPolicyConfig, like the Sound control panel) and read the value back
- **System sound optimization** — disable Nahimic service, disable Windows sound scheme
- **Audio Ducking Control** — prevent Discord/music from being muted by games
- **Windows Audio Enhancement Removal** — reduces audio latency and CPU overhead
- All audio tweaks integrated into **Windows Optimizer** for easy on/off control
- Full verification & revert support for all audio tweaks

### 📊 Live Dashboard
- Real-time **GPU telemetry** (voltage, temp, clocks, power, load) + gauge bars
- **CPU / RAM / Disk usage** tiles alongside the GPU stats (via psutil)
- **Optimization Score** — the share of *safe*, applicable tweaks that the verifier finds really active right now (moderate/advanced tweaks don't count, so the score never pushes you towards risky ones)
- **Monitor advisor** — warns when a display runs below the highest refresh rate its driver offers at the current resolution (e.g. 50 Hz instead of 60 Hz, 60 instead of 144/165 Hz)
- **NVIDIA driver line** — says at a glance whether G-Sync, V-Sync and the frame rate limit in the driver fit the main monitor; *Details* opens the NVIDIA check. Only with an NVIDIA driver, read-only
- **Network Latency Test** — one-click ping to your gateway + Cloudflare (1.1.1.1) & Google (8.8.8.8) with average/min/max latency, jitter and packet loss

### 🧹 System Cleaner & Safety
- Always: temp/dump folders (user `%TEMP%`, `Windows\Temp`, `CrashDumps`) — only files older than 24 hours, so running programs keep their fresh temp files
- **Deep Clean (opt-in, each target separately):** browser *caches* (Chrome, Edge, Firefox), Windows Update download cache, thumbnails, prefetch, system logs & error reports, and the Recycle Bin (extra confirmation)
- **Never** touches documents or browser profiles (passwords, history, bookmarks, cookies); never follows a junction or symbolic link out of the folder; skips files in use and only counts what was really deleted
- Scan first to see how much can be freed per group, then clean with one click
- **Create Restore Point** — one-click Windows System Restore Point as a safety net before applying tweaks
- **Registry Backup** — exports every registry branch the tweaks can touch as `.reg` files (double-click to restore). Runs **automatically before every Apply Selected, preset, Revert All and "fix deviations"**, plus on demand; keeps the 10 newest backups and prunes older ones so it can't fill your disk
- **The app's own state is crash-safe:** settings, the tweaks it applied (what *revert* relies on), the services it changed, profiles and the watchdog's lists are written atomically with the last good copy kept (`.bak`); a file that can't be read for a moment (a virus scanner at boot) is never overwritten, a broken one is restored from that copy. Unexpected errors go to `logs/app_errors.log` (the app has no console). The app's stress loads (workers, FurMark of a tune / hardness test) sit in a Windows job: they end with the app, also after a crash

### 🛠 Windows Optimizer
- **109 Tweaks** across Windows, Gaming, Network, Audio categories (incl. AMD GPU tweaks) — each checked against Windows 11 26H2 (the value is still read there) and Microsoft's edition tables
- **No placebo:** every value a tweak sets is searched in Windows' own files (`tools/windows_watch.py --scan`). Found that way and corrected: *NVIDIA Low Latency Mode* (a registry value the NVIDIA driver doesn't contain — the mode lives in the driver profile) and *MMCSS Audio Priority (Pro Audio)* (changed only values Microsoft documents as unused) are retired; MMCSS *GPU / SFIO Priority*, TCP *SackOpts / TcpMaxDupAcks* and an NVMe idle-power value are no longer set; *SystemResponsiveness* is 10 (Microsoft: values below 10 count as the default 20); *Remove Bloatware* keeps Media Player and Get Help — and the apps people install themselves (Spotify, Netflix …). Retired as well, without documented effect: *Optimize TCP*, the QoS bandwidth reserve, NVMe queue depth, the previous Start layout, AMD shader cache and Anti-Lag; and *Block Telemetry Hosts* (none of its names is a Windows 11 diagnostic endpoint, and Microsoft Defender reports such hosts entries and resets the whole file — the diagnostic-data policy stays the documented way); *Disable HPET* (it never touched the HPET: it set two boot timer options Microsoft documents for debugging only) and *CPU Priority for Games* (its number meant long, fixed time slices; the value that was meant is what Windows does anyway). What a retired tweak left behind is cleaned up on its own: the start dialog offers it, and *Clean up leftovers* on the optimizer page removes only the values it set
- **Reverts put back what was there:** every registry value, service start type and the power plan are noted before the first apply and written back on revert, and a revert covers everything its tweak wrote; graphics card interrupts and LSO keep their own note per device; each power plan's own values (on mains and battery), HAGS, the svchost threshold and background apps as they were before; DNS providers are set for IPv4 and IPv6 on the physical adapters; tweaks already active are left alone; app removals ask first when no restore point could be made. The power plan you had, your own pagefile size, your own Windows sounds and the values of each network adapter, graphics card and drive are noted as well; a tweak that failed half-way doesn't lose the original, and a value that could not be written back is reported and stays noted for the next try. The values are on disk **before** a tweak changes anything: can't they be read or saved, the tweak is not applied, and if the app ends in the middle of it the next start still knows the tweak and its way back
- **Take back one tweak:** every tweak the app applied has its own *Revert* in its row — it asks first, makes a registry backup and leaves every other tweak alone; *Revert all* does the same for all of them
- **Not for this PC:** a tweak that works against this PC is marked with the reason, left out of presets, *All Safe* and the score, and asks first when applied by hand — on Ryzen CPUs with two chiplets (7900X3D, 7950X3D, 9900X, 9950X and their X3D versions) the power plans and everything that takes the Xbox Game Bar away (AMD's core parking needs *Balanced*, Game Mode and the Game Bar), with less than 16 GB RAM switching off memory compression
- **Fast live status:** every check in well under a second — plain registry values straight from the registry, the rest in a few PowerShell processes side by side, scheduled tasks through the Task Scheduler's own interface and network settings straight from CIM (no slow module loading)
- **Your own settings come back:** privacy switches, Start / Explorer / power options the user (or Windows setup) may have chosen already — apply keeps each previous value, revert writes exactly that back instead of a "Windows default" that can be worse; the power options keep each plan's own value
- **Windows' own ads and data collection:** tips & suggestions, the welcome page after updates, "finish setting up" hints, suggested content in Settings, lock-screen tips (Spotlight pictures stay), account hints, OneDrive ads in Explorer; typing / inking / speech data, tailored experiences, feedback requests; search highlights and cloud search; 12 telemetry tasks (tasks a build lacks are skipped)
- **Updates & background (Pro / Enterprise / Education — hidden on Home, which ignores these policies):** no drivers through Windows Update (protects the graphics driver you installed), stay on the installed Windows version (security updates keep coming), Store apps not in the background
- **More:** OneDrive doesn't move Desktop / Documents / Pictures to the cloud (refuses — and says how to move them back first — when they are there already), Remote Assistance off, USB 3 link power saving and wake timers off (every plan, mains power only), autostart without the start-up delay, Alt+Tab without browser tabs, Explorer opens *This PC*, Dynamic Lighting off (against conflicts with RGB software), the controller's Xbox button no longer opens the Game Bar; visual effects: the animations off at once, smooth fonts / window contents / thumbnails kept
- **Network adapter settings:** Energy-Efficient Ethernet off and Interrupt Moderation off — only on physical wired adapters and only with the keywords the driver itself offers (vendors name them differently); the value found before is kept and put back on revert. No connection drop when applied, effective after a restart
- **Honest timer tweak:** *Let timer requests apply system-wide* (`GlobalTimerResolutionRequests`) brings back the system-wide effect of a program's timer request on Windows 11 — it sets no resolution itself (that needs a running program), and it says so
- **Windows 11 24H2/26H2 AI & bloat:** Recall (policy + component removal), Click to Do, Paint AI (Cocreator, Image Creator, generative fill/erase), Notepad AI, on-device text/image generation, the AI host service (`WSAIFabricSvc`), and removal of the Microsoft 365 Copilot app / Dev Home that feature updates re-install — using Microsoft's documented policies where they exist
- **Storage & RAM:** long paths, reserved storage, pagefile, memory compression, SSD TRIM, scheduled defrag, write-cache buffer flushing (advanced), plus a one-time **safe Disk Cleanup** (no Downloads, no Recycle Bin, no Windows.old)
- **Drift check at start:** tweaks you applied that a Windows update has reset are listed with one tick box each — ticked ones are re-applied (after a registry backup), unticked ones are no longer tracked; "later" asks again next time
- **Either-or choices:** only one power plan and one DNS provider can be selected ("⇄ entweder-oder"); ticking one unticks the other, and the high-performance plans never turn the screen off or go to sleep on mains power
- **One batch at a time** with visible progress for long tweaks (Disk Cleanup takes minutes); mouse wheel works over the whole list
- Live status verification — reads actual Registry/Service state (not just JSON), every check within a few seconds after the start; group headers, preset cards ("x/n active") and the preset preview count what is active on the system, also when it was set outside the app
- **Snapshot & compare:** saves the state of every tweak (e.g. before a Windows update) and later lists every tweak that changed since — the snapshot survives a restart
- **App removals** are marked ("🗑 removes apps") and get a System Restore point before they run — the one thing *Revert all* cannot bring back; Windows 11-only taskbar / Start / Explorer tweaks are hidden on Windows 10
- 3-state indicators: ● Green (verified active) / ◑ Amber (applied, unverified) / ○ Grey (inactive)
- **Graduated one-click presets — 🟢 Minimal → 🟡 Medium → 🔴 Hard (Debloat)** — cumulative intensity tiers that apply a curated, escalating set of tweaks
- **10 built-in Presets:** the 3 intensity tiers + Gaming, Privacy & Anti-Telemetry, Debloat, Network, Performance, Windows 11 Classic, All Safe Tweaks
- **AMD GPU tweak** — disable ULPS; shown for AMD systems and honestly reported as inactive on NVIDIA. GPU-vendor tweaks (AMD and NVIDIA) are **hardware-guarded twice**: presets skip them on the wrong GPU, and the command itself refuses to run without a matching adapter — AMD values only ever go into the AMD adapter's driver key
- **Power Plan tweaks write to *every* power scheme** — Windows can activate a different plan after a reboot, which would otherwise make a setting look reverted. Plan GUIDs are read from `powercfg /L`, never the localized plan name, so it works in any language
- Export / Import settings as `.nextune` files
- Tooltips (hover `?`) on every single tweak
- **Game profiles** (Optimizer → Games): choose a game's `.exe` — Windows then starts it with a *High* or *Above normal* CPU priority and a high disk priority (Image File Execution Options), optionally without fullscreen optimizations for that game only. No background process; Windows applies it at every start. While the game runs, the status shows the priority it really got (some anti-cheat systems reset it). Never *Realtime*; Windows and system programs are refused; removing a profile — or *Revert all* — puts back what was there before

### 🖥 BIOS Guide
- **Every desktop platform since Intel 8th gen / Ryzen 1000** — 16 platforms: Ryzen 9000X3D / 9000 / 7000X3D / 7000 / 8000G (AM5), Ryzen 5000X3D / 5000 / APUs / 3000 / 1000–2000 (AM4), Core Ultra 200S, Core 12th / 13th–14th gen, 10th–11th gen, 8th–9th gen, plus the basics for anything else (laptops, workstations)
- The hardware detection only **pre-selects** your platform and your board maker (ASUS / MSI / Gigabyte / ASRock) — every platform can be opened
- Each setting with the **menu path for your board maker**, the default, the recommended value, risk and impact — and the things that matter on that platform (EXPO 6000 + FCLK 2000 on AM5, Curve Optimizer, the 13th/14th-gen microcode 0x12F fix, Intel Default Settings, 200S Boost, X3D core parking, Secure Boot for anti-cheats …)
- **BitLocker warning:** when BitLocker protects C:, the guide says to save the recovery key before changing BIOS settings, updating the BIOS or switching fTPM / Secure Boot — Windows asks for it at the next start otherwise
- **Live status only where Windows really knows it** (green = set, red = still to do, grey = can't tell): RAM profile (configured speed vs. the JEDEC ceiling of its DDR type), Resizable BAR (NVIDIA's BAR1 aperture from the driver), Secure Boot and CSM (UEFI state). The old guesses (ReBAR from HAGS, XMP from "> 3200 MHz", PBO from the max clock) are gone

### 🩺 Diagnose
- **Health Report** — read-only summary of what Windows already recorded in the last 30 days: WHEA hardware errors, bluescreens, unexpected shutdowns, GPU driver timeouts (TDR), disk errors, app crashes — with severity and last occurrence; plus whether Secure Boot, TPM 2.0 and the Secure Boot certificates of 2023 are there (anti-cheat systems ask for the first two), whether memory integrity and BitLocker are on (BitLocker on: save the recovery key before BIOS changes) and, on Ryzen CPUs with two chiplets, what AMD's core parking still needs
- **Remnant Scan** — read-only detection of leftovers from *other* tweak tools (WinRing0 / inpout drivers, ISLC, TimerResolution autostarts, third-party power plans, Razer Cortex). Reports only — removes nothing
- **Interrupts** — per PCI device: MSI or the old line interrupt (read from what Windows really allocated, not just the registry flag), number of messages, interrupt priority and core assignment, shared line interrupts — with a note where it matters (a GPU without MSI points to the MSI tweak; a driver that turns MSI off on purpose is left alone). Read-only
- **NVIDIA check** — compares G-Sync, V-Sync and the frame rate limit in the driver with the main monitor's refresh rate. With G-Sync, V-Sync belongs on "on" in the driver and the limit at least 3 FPS below the refresh rate (measured by Blur Busters, *G-SYNC 101*); above it a game leaves G-Sync's range and tears or waits. *Set to fit* writes exactly what it lists (plus low latency mode) through **NVAPI**, NVIDIA's public interface — the same values as in the NVIDIA app —, reads them back and takes everything back if one didn't arrive; *Put back* restores the values from before, except one you changed since. A lower limit of your own stays, monitors without G-Sync get no advice, and no FPS gain is promised. Also shown: maximum power set globally (costs power on the desktop) and the programs whose own profile differs

### 📊 Profile Compare
- Compare up to **4 saved GPU profiles side-by-side** by what they do **against stock in the same benchmark**: a **stock column** as point 0, performance (points vs stock) and efficiency (points per watt vs stock) with ▲ / ▼ / ≈ (within the ±0.7 % run-to-run noise), the FurMark points themselves, power draw, memory and mode; ★ marks the best of the chosen profiles, and the **best all-rounder** is the one that loses no performance against stock and is the most frugal of those (a plain sum would crown a deep, clearly slower undervolt); *better in both* names a profile that beats another one in performance and efficiency at once, and the stability row says whether a profile passed the **hardness test** (profiles from before it existed say so); **full load vs stock** — every tune ends with the compute load at the power limit (like 3DMark and heavy games; FurMark 2 at 1080p stays below it), with the profile and at stock; and the results of the 3DMark comparison
- A **V/F curve chart** like Afterburner's curve editor: stock dashed, every profile in its own colour and line style, the measured points as dots, the range the card runs in under load shaded; point at it for the clocks at that voltage
- Both tune modes measure it (60 s of FurMark 2 at stock and with the result; before each comparison run the card cools down to the stock run's starting temperature)

### 📋 Tune History (GPU Tuner → History)
- Every Auto-Tune run (date, mode, core and memory offset, power, voltage, temperature, result); stock values are shown as such (+0 MHz, 100 %)
- Runs without a profile show the values tested last and **why** (final test failed, stopped, driver reset …)
- Click a run to view its log; **right click: its profile into an Afterburner slot** (1–5, with what each slot holds now); **delete** selected runs or the whole history (log + All-round report; saved GPU profiles stay)

### 🌡 Temperature Warning
- Windows Toast Notification when GPU hits 90°C
- 5-minute cooldown between warnings, configurable limit

### 🔄 Updates from GitHub
- **Settings → "Check for updates at start-up"** (on by default) and **"Check for updates now"**
- A release is identified by the build number in `build.json`. A newer one is downloaded in the background, checked and installed after a short question ("restart now?" — "no" installs it at the next start; never during a tune): `tools/apply_update.py` waits until the app has exited, **backs up every replaced file** (`logs/update_backup_<build>/`), copies the new files, puts the old state back if anything fails, and starts the app again. `logs/` and `profiles/` are never touched
- **Signed:** `update.sig` holds the hash of every file, signed with a key that is not on GitHub. The app installs an update only when the signature, the build number and every single file match — changed, missing or extra files are refused, and it says so (`core/update_sign.py`)
- A git checkout is updated the same way: fetch, check the signature, then fast-forward (only without local changes)

### 🌐 Language Support
- **English** (default) and **German** — toggle with the `EN/DE` button in the sidebar
- The app restarts briefly to rebuild every page in the new language (a running tune is reset to stock first)

### 🔽 System Tray
- Closing the window keeps the app in the tray (Settings → "Keep running in the tray when closed" — off: the X quits); the tray tooltip shows **live GPU temp / clock / voltage / power**
- **The app doesn't have to run after tweaking / tuning:** the tweaks are Windows settings, the GPU profile is in Afterburner — enable Afterburner's "Start with Windows" and "Apply overclocking at system startup" (Settings → Afterburner setup checks both). While the app is closed there is no 90 °C warning and no tray menu
- Quick-apply any saved GPU profile, reset the GPU to stock, or open/exit — all from the tray menu
- **Start with Windows** runs without administrator rights and without a prompt: monitoring, tray and GPU watchdog work, one click on *Not elevated* restarts the app as administrator for tweaks, tunes and GPU profiles (starting it again as administrator takes over as well). A start *with* administrator rights is a choice of its own, with a warning — and refused when other accounts of the PC may change the app's or Python's files

### ⚙ Services Manager
- Page in the sidebar with 29 rarely needed Windows services (telemetry, Xbox, fax, maps, Hyper-V, the 24H2/26H2 AI host, …) — live status, start type, category and a safe/caution rating
- **Disable remembers the original start type** (incl. "Automatic (delayed)"), **Enable restores it** (or the Windows default) — not just "Manual"
- Extra confirmation for services that switch off a function (print spooler, Windows Update, BITS, the Xbox services Game Pass games need); view-only without admin rights; links to `services.msc`

### 🚀 Startup Manager
- Page in the sidebar listing all autostart entries — the **Run keys (HKCU, HKLM, HKLM 32-bit) and both Startup folders** (per-user and all-users `.lnk` shortcuts, targets resolved)
- Shows the **real on/off state** and can **enable / disable** entries (multi-select) — exactly like Task Manager: only Windows' `StartupApproved` flag is set, nothing is deleted, so every change is reversible here or in Task Manager
- Confirmation before disabling, with an extra warning for system / not-recommended entries; filter for disabled entries
- Status for each entry: Safe ✓ / Caution ⚠ / System ⚙ / Unknown ?
- 40+ pre-classified known processes (Discord, Steam, Corsair, NVIDIA, etc.)

### 📦 Apps
- **Remove Store apps one by one:** the installed Store apps with a plain name and a rating — *can go* (preinstalled extras), *may be in use* (Photos, Snipping Tool, Xbox app … — what goes missing is shown, and you are asked first), *your call* (installed by you). The Store, App Installer, Windows Security, Edge, Terminal, Gaming Services, driver apps, codecs, language packs and Windows' own parts are never listed. Removal for every user including the provisioned package (feature updates bring the app back otherwise), after a System Restore point
- **Install programs through winget:** a short, hand-picked list — launchers (Steam, Epic, GOG, EA, Ubisoft, Battle.net), the runtimes games need (Visual C++, DirectX, .NET), tuning / monitoring (MSI Afterburner, RTSS, FurMark 2, HWiNFO, CPU-Z, GPU-Z …), Discord / TeamSpeak / OBS, tools — silently from winget's official source, one after the other; installed programs are recognised (winget's list or the program's file)

---

## 🗂 Project Structure

```
GameOptimizerPro/
├── GameOptimizerPro.py       ← Main entry point
├── GameOptimizerPro.bat      ← Launcher (PowerShell Start-Process, hidden, UAC)
├── install.bat               ← Dependency installer (incl. the optional cupy)
├── _stress_worker.py         ← GPU stress test subprocess
├── requirements.txt          ← Python dependencies (core/deps.py installs missing ones at start)
├── tools/find_python.cmd     ← Finds the python.org Python (never the Store one); offers to install 3.14
├── .github/
│   └── workflows/
│       └── ci.yml            ← GitHub Actions CI (syntax & registry checks)
├── core/
│   ├── nvtune_core.py        ← GPU monitor (NVML + MAHM), Afterburner controller
│   ├── nvtune_tuner.py       ← Auto-tuner: All-round (own V/F curve) + Quick (OC + UV), memory; TDR + error detection
│   ├── curve_tune.py         ← All-round tuner logic: point search, margins, goals, report
│   ├── hardware.py           ← WMI hardware detection
│   ├── tweaks.py             ← 109 tweaks database (Windows, Gaming, Network, Audio)
│   ├── network_test.py       ← Gateway/DNS ping latency test
│   ├── system_cleaner.py     ← Safe temp/junk cleaner + opt-in Deep Clean
│   ├── services.py           ← Services Manager logic (remembers original start types)
│   ├── optimization_score.py ← Optimization Score + drift check
│   ├── display_info.py       ← Monitor refresh-rate advisor
│   ├── app_launch.py         ← Start without a console window (pythonw)
│   ├── deps.py               ← First-start setup: missing / too old packages installed with a progress window
│   ├── power_state.py        ← Keep the PC awake during tune / stress test
│   ├── registry_backup.py    ← Exports affected registry branches as .reg
│   ├── startup_control.py    ← Autostart list + enable/disable (StartupApproved flags)
│   ├── restore_point.py      ← System Restore Point creator
│   ├── tweak_runner.py       ← PowerShell executor (hidden)
│   ├── tweak_verifier.py     ← Registry verification (100% coverage)
│   ├── tweak_presets.py      ← 10 built-in presets
│   ├── tweak_fit.py          ← Does a tweak fit this PC? (hardware, edition, core parking, RAM)
│   ├── tweak_prior.py        ← What was there before a tweak, put back on revert
│   ├── tweak_i18n.py         ← Multilingual tweak descriptions (EN/DE)
│   ├── bios_guide.py         ← BIOS guide: 16 platforms, menu paths per board maker
│   ├── bios_detector.py      ← What Windows can tell (RAM profile, ReBAR, Secure Boot, CSM)
│   ├── health_report.py      ← 30-day Windows event/health report (+ Secure Boot, TPM, memory integrity, BitLocker)
│   ├── app_removal.py        ← Store apps: rating, protected apps, removal (all users + provisioned)
│   ├── winget_installer.py   ← Program list + silent installs through winget
│   ├── interrupts.py         ← Interrupt view: MSI / line per PCI device (read-only)
│   ├── nv_driver.py          ← NVIDIA check: G-Sync / V-Sync / frame rate limit through NVAPI (ctypes), with a way back
│   ├── game_profiles.py      ← Game profiles: CPU / disk priority per .exe, fullscreen flag
│   ├── remnant_detector.py   ← leftover tweak-tool detection
│   ├── crash_recovery.py     ← TDR detection, crash flag system
│   ├── temp_monitor.py       ← GPU temp toast notifications
│   ├── updater.py            ← Updates from GitHub (build.json, download, git)
│   ├── update_sign.py        ← Is an update signed by the developer?
│   ├── export_import.py      ← .nextune export/import
│   ├── tune_history.py       ← Tune log parser
│   ├── profile_score.py      ← Profile scores vs stock (comparison)
│   ├── profile_curves.py     ← V/F curves of the profiles (comparison chart)
│   ├── gpu_watchdog.py       ← GPU hang / reset events since the applied profile, fault point
│   ├── hardness_test.py      ← Hardness test: 3D + encoder + compute / memory at once, in phases
│   ├── nvenc.py              ← NVIDIA video encoder through the driver's nvEncodeAPI64.dll (ctypes)
│   ├── gpu_flight.py         ← Flight recorder + live event watch (while the app runs)
│   ├── startup_loader.py     ← Autostart + startup profile loader
│   ├── path_safety.py        ← May other accounts change the app's files? (autostart as administrator)
│   ├── gpu_defaults.py       ← GPU generation defaults table
│   ├── app_settings.py       ← Small persistent settings (logs/settings.json)
│   ├── safe_json.py          ← Crash-safe JSON state files (atomic, last good copy, never {} over a locked file)
│   ├── errlog.py             ← Unexpected errors -> logs/app_errors.log
│   ├── proc_job.py           ← Windows job: the app's GPU loads end with the app
│   ├── notify.py             ← Notifications through the tray icon
│   ├── learned_limits.py     ← Points that failed a final test, per card (the next tune starts below)
│   ├── audio_policy.py       ← Audio endpoint settings via the Windows audio API
│   ├── furmark.py            ← FurMark 1/2 detection + command line
│   ├── threedmark.py         ← 3DMark detection (Steam libraries) + launch + result files
│   ├── bench_compare.py      ← The 3DMark comparison of the profiles (apply, cool down, read, book)
│   ├── mahm_reader.py        ← MSI Afterburner shared memory reader
│   ├── ab_profile.py         ← Afterburner per-GPU profile + V/F curve editor
│   └── i18n.py               ← EN/DE language module
└── ui/
    ├── main_window.py        ← Main window: sidebar, lazy pages, status bar
    ├── theme.py              ← Colours, fonts, icons, CustomTkinter defaults
    ├── components.py         ← Building blocks (cards, wrapping labels, responsive grid, log, tables …)
    ├── tab_dashboard.py      ← System overview + live GPU telemetry
    ├── tab_optimizer.py      ← Windows optimizer with sidebar (includes Audio tweaks)
    ├── tab_gpu.py            ← GPU tuner UI
    ├── tab_stress.py         ← Stress test, FurMark 1/2 + 3DMark, recording during external tests
    ├── tab_compare.py        ← Profile comparison (vs stock, V/F curve chart)
    ├── tab_bios.py           ← BIOS guide with live detection
    ├── tune_history_view.py  ← Tune history (a view of the GPU tuner)
    ├── update_flow.py        ← Update check / question (start-up + settings)
    ├── tab_diagnose.py       ← Health report + remnant scan + interrupts + NVIDIA check
    ├── tab_settings.py       ← Autostart, setup checker, about
    ├── live_graph.py         ← Rolling voltage/clock/temp graph
    ├── startup_manager.py    ← Startup manager page
    ├── services_manager.py   ← Services manager page
    ├── apps_page.py          ← Apps page: remove Store apps, install programs
    └── drift_dialog.py       ← "Tweaks no longer active" dialog (one tick box per tweak)
tests/                        ← Windows test battery: python tests\run_all_tests.py
tools/
    ├── ab_selftest.py        ← Afterburner self-test (info / dryrun / live / restore)
    ├── apply_update.py       ← Installs a downloaded update (backup, rollback, restart)
    ├── sign_update.py        ← Signs a release (maintainer) and checks update.sig (CI)
    ├── technikcheck.py       ← Checks the project itself (backup coverage, reverts, ids, languages, unsafe calls)
    └── windows_watch.py      ← After a Windows update: which tweaks were reset / no longer work (read-only)
build.json                    ← Build number of this release (the updater compares it)
update.sig                    ← Signature over every file of this release
```

---

## ⚙️ Architecture

```
Main Thread   → CustomTkinter/tkinter mainloop() — only thread touching the UI
Thread 2      → pystray.run() — system tray icon
Thread 3      → GPU stats loop (4s interval)
Thread 4      → Startup (crash check + profile load)
Thread 5      → Tray menu refresh (60s interval)
Thread 6      → Temperature monitor (10s interval)
Thread 7+     → Auto-tune stages, stress worker subprocess
```

Cross-thread communication uses `widget.after(0, callback)` or a queue the main thread polls (the log views, `ui.components.run_async`) — Tk must only be touched from the main thread.

---
