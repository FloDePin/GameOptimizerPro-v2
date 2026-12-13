"""
GameOptimizerPro Tweak Presets
Vordefinierte Tweak-Kombinationen für häufige Anwendungsfälle.
Jedes Preset hat eine Liste von Tweak-IDs + Metadaten.
"""

from dataclasses import dataclass, replace
from typing import Optional


@dataclass
class TweakPreset:
    id:          str
    name:        str
    icon:        str
    desc:        str
    tweak_ids:   list[str]
    color:       str = "#00d9ff"
    builtin:     bool = True    # False = user-created


# ── Abgestufte Intensitäts-Stufen (kumulativ: Mittel = Minimal + X, Hart = Mittel + Y) ──
# Bewusst NICHT in den Stufen: disable_mpo (situativer Flacker-Fix), enable_dark_mode
# (reine Optik), power_balanced/power_high (widersprechen dem Ultimate-Plan),
# dns_google (Cloudflare reicht) — die bleiben Einzel-Tweaks.

_TIER_MINIMAL = [
    # sicher, universell, kein Funktionsverlust — "das sollte jeder machen"
    "disable_telemetry", "disable_activity_history", "disable_advertising_id",
    "disable_consumer_features",
    "enable_game_mode", "disable_game_bar", "disable_mouse_accel",
    "disable_sticky_keys", "show_file_extensions",
    "enable_long_paths", "enable_ssd_trim",
    "disable_tips_suggestions",
]

_MEDIUM_EXTRA = [
    # + ausgewogene Performance/Privacy/Debloat + Gaming-Basics
    "disable_bing_search", "disable_location", "disable_telemetry_tasks",
    "ultimate_performance", "visual_effects_perf", "timer_resolution", "disable_transparency",
    "mmcss_gaming", "enable_hags",
    "dx12_optimization", "enable_msi_mode", "windowed_game_optimizations",
    "remove_bloatware",
    "disable_nagle", "disable_network_throttle", "enable_rss", "disable_delivery_optimization",
    "disable_hibernation", "disable_storage_sense", "end_task_right_click",
    "disable_click_to_do", "disable_paint_ai", "disable_notepad_ai",
    "mmcss_audio_profile", "disable_eee",
    "disable_input_speech_data", "onedrive_block_kfm", "disable_remote_assistance",
    "disable_wake_timers", "startup_delay_off", "controller_no_game_bar",
]

_HARD_EXTRA = [
    # + aggressiver Debloat + volle Performance/Netzwerk/Audio + W11-Classic + moderate Tweaks
    # (Xbox apps here, not in Mittel: removing them ends the Xbox sign-in of Game Pass / Store games)
    "remove_xbox", "remove_copilot", "remove_recall", "remove_onedrive",
    "disable_wpbt", "disable_ai_text_image_gen",
    "disable_search_indexing", "disable_usb_suspend",
    "disable_power_throttling", "disable_bg_throttle", "reduce_process_count",
    "dns_cloudflare", "flush_dns",
    "disable_audio_enhancements", "disable_audio_exclusive_lock", "disable_nahimic",
    "disable_audio_ducking", "disable_sound_scheme",
    "w11_classic_context_menu", "w11_taskbar_left", "w11_disable_widgets", "w11_disable_snap_suggest",
    "power_pcie_aspm_off", "power_disk_never_sleep", "show_hidden_files",
    "remove_m365_copilot_devhome", "disable_ai_fabric_service", "disable_reserved_storage",
    "disable_memory_compression", "audio_service_priority",
    "w11_hide_recommended", "disable_interrupt_moderation",
    "usb3_link_power_off", "exclude_wu_drivers",
]
# Deliberately in no tier (a choice, not an optimization): wu_pin_feature_version (has to be lifted
# before the version's end of support), disable_dynamic_lighting, alt_tab_windows_only,
# explorer_open_this_pc (taste). Round 47 (found in v1): disable_wu_gaming (automatic updates off for
# good) and disable_tcp_autotuning (slower downloads, no gain documented) are in no tier any more;
# disable_bg_throttle (background Store apps off — their notifications too) moved from Mittel to Hart.
# Round 49: disable_background_apps (the same as a Pro policy for the whole PC) is in no tier — Hart had
# both, and reverting one left the other in effect; disable_bg_throttle works on every edition.
# Round 50: disable_fullscreen_opt (Microsoft measured the same performance with and without) and disable_lso
# (only concerns large uploads) are for single cases, in no preset.
# Round 55: disable_prefetch is in no preset: no proven gain, programs can start more slowly without SysMain.

_TIER_MEDIUM = _TIER_MINIMAL + _MEDIUM_EXTRA
_TIER_HARD   = _TIER_MINIMAL + _MEDIUM_EXTRA + _HARD_EXTRA


# ── Builtin Presets ───────────────────────────────────────────────────────────

BUILTIN_PRESETS: list[TweakPreset] = [

    TweakPreset(
        id="tier_minimal",
        name="Minimal",
        icon="🟢",
        desc="Sanfte Basis: nur absolut sichere Tweaks ohne Funktionsverlust — "
             "Grund-Privacy, Gaming-Basics und ein paar Komfort-Fixes. Ideal als Einstieg.",
        color="#22c55e",
        tweak_ids=list(_TIER_MINIMAL),
    ),
    TweakPreset(
        id="tier_medium",
        name="Mittel",
        icon="🟡",
        desc="Ausgewogen: Minimal + Performance-Plan, Gaming-/Netzwerk-Tweaks, "
             "leichter Debloat (Candy Crush & Co.). Guter Allround-Kompromiss.",
        color="#f59e0b",
        tweak_ids=list(_TIER_MEDIUM),
    ),
    TweakPreset(
        id="tier_hard",
        name="Hart — Debloat",
        icon="🔴",
        desc="Maximal: Mittel + aggressiver Debloat (Xbox-Apps, Copilot, Recall, OneDrive), "
             "volle Performance/Netzwerk/Audio-Tweaks, W11-Classic-UI. Für erfahrene Nutzer — "
             "vorher am besten einen Wiederherstellungspunkt erstellen (Settings).",
        color="#ef4444",
        tweak_ids=list(_TIER_HARD),
    ),

    TweakPreset(
        id="gaming",
        name="Gaming",
        icon="🎮",
        desc="Optimiert für maximale FPS und minimalen Input-Lag. Deaktiviert Xbox Game Bar, aktiviert Ultimate Performance Plan, HAGS, Mausbeschleunigung aus.",
        color="#00d9ff",
        tweak_ids=[
            "ultimate_performance",
            "enable_game_mode",
            "disable_game_bar",
            "mmcss_gaming",
            "disable_mouse_accel",
            "disable_sticky_keys",
            "timer_resolution",
            "enable_hags",
            "windowed_game_optimizations",
            "dx12_optimization",
            "end_task_right_click",
        ],
    ),

    TweakPreset(
        id="privacy",
        name="Privacy & Anti-Telemetry",
        icon="🔒",
        desc="Deaktiviert alle Microsoft Telemetrie-Dienste, Tracking, Werbe-ID, Activity History, Copilot und Recall.",
        color="#a78bfa",
        tweak_ids=[
            "disable_telemetry",
            "disable_telemetry_tasks",
            "disable_activity_history",
            "disable_advertising_id",
            "disable_location",
            "remove_copilot",
            "remove_recall",
            "disable_wpbt",
            "disable_ai_text_image_gen",
            "disable_click_to_do",
            "disable_paint_ai",
            "disable_notepad_ai",
            "disable_ai_fabric_service",
            "disable_tips_suggestions",
            "disable_input_speech_data",
            "onedrive_block_kfm",
            "disable_remote_assistance",
        ],
    ),

    TweakPreset(
        id="debloat",
        name="Debloat Windows",
        icon="🧹",
        desc="Entfernt vorinstallierte Apps (Candy Crush & Co., Xbox-Apps, Microsoft 365 Copilot, OneDrive) — Apps, die du selbst installiert hast (Spotify, Netflix …), bleiben. Kein Datenverlust, Apps können neu installiert werden.",
        color="#22c55e",
        tweak_ids=[
            "remove_bloatware",
            "remove_xbox",
            "remove_copilot",
            "remove_onedrive",
            "w11_disable_widgets",
            "disable_consumer_features",
            "remove_m365_copilot_devhome",
        ],
    ),

    TweakPreset(
        id="network",
        name="Network Optimization",
        icon="🌐",
        desc="Netzwerk für Online-Spiele: Nagle aus, Network Throttling aus, RSS an, Energy-Efficient Ethernet aus, DNS auf Cloudflare (IPv4 und IPv6), keine Übermittlungsoptimierung. Kleine, ehrliche Effekte — kein Wundermittel gegen hohen Ping.",
        color="#f59e0b",
        tweak_ids=[
            "disable_nagle",
            "disable_network_throttle",
            "enable_rss",
            "dns_cloudflare",
            "flush_dns",
            "disable_delivery_optimization",
            "disable_eee",
        ],
    ),

    TweakPreset(
        id="performance",
        name="Performance",
        icon="⚡",
        desc="Allgemeine Windows Performance: Ultimate Performance Plan, Animationen aus, Such-Index aus, USB Suspend aus.",
        color="#ef4444",
        tweak_ids=[
            "ultimate_performance",
            "visual_effects_perf",
            "disable_search_indexing",
            "disable_usb_suspend",
            "timer_resolution",
            "disable_transparency",
            "disable_hibernation",
            "power_pcie_aspm_off",
            "power_disk_never_sleep",
            "disable_storage_sense",
            "disable_memory_compression",
            "usb3_link_power_off",
        ],
    ),

    TweakPreset(
        id="win11_classic",
        name="Windows 11 Classic UI",
        icon="🪟",
        desc="Stellt klassisches Windows 10 Feeling in Windows 11 wieder her: Rechtsklick-Menü, Taskbar-Icons links, Widgets aus, Snap-Suggestions aus.",
        color="#7c3aed",
        tweak_ids=[
            "w11_classic_context_menu",
            "w11_taskbar_left",
            "w11_disable_widgets",
            "w11_disable_snap_suggest",
            "enable_dark_mode",
            "disable_transparency",
            "w11_hide_recommended",
        ],
    ),

    TweakPreset(
        id="all_safe",
        name="All Safe Tweaks",
        icon="✅",
        desc="Wendet alle als 'safe' markierten Tweaks an — außer App-Entfernungen (die bringt kein Zurücksetzen "
             "zurück, nur ein Wiederherstellungspunkt). Geeignet für eine schnelle Komplettoptimierung ohne riskante Eingriffe.",
        color="#22c55e",
        tweak_ids=[],   # populated dynamically
    ),
]


def get_all_safe_ids() -> list[str]:
    # Without the either-or alternatives: it used to apply all three power plans
    # and both DNS providers (the last one applied won).
    # Round 49: without app removals (remove_*): "safe" says nothing breaks, but no revert brings a removed
    # app back — a preset that promises "no risky changes" must not take OneDrive, Copilot & co. away.
    from core.tweaks import ALL_TWEAKS, resolve_selection
    return resolve_selection([t.id for t in ALL_TWEAKS if t.risk == "safe" and not t.id.startswith("remove_")])


def get_preset(preset_id: str) -> Optional[TweakPreset]:
    for p in BUILTIN_PRESETS:
        if p.id == preset_id:
            # Return a COPY with the dynamic list for "all_safe" — never mutate
            # the shared module-global object (that leaked state across callers).
            if preset_id == "all_safe":
                return replace(p, tweak_ids=get_all_safe_ids())
            return p
    return None


def get_all_presets(user_presets: list[TweakPreset] = None) -> list[TweakPreset]:
    # "All Safe" wird dynamisch befüllt, damit es auch bei direktem Aufruf
    # (nicht nur beim UI-Rendern) eine gültige Tweak-Liste hat — als frische
    # Kopie, ohne das Modul-globale BUILTIN_PRESETS zu verändern.
    result = [replace(p, tweak_ids=get_all_safe_ids()) if p.id == "all_safe" else p
              for p in BUILTIN_PRESETS]
    if user_presets:
        result.extend(user_presets)
    return result
