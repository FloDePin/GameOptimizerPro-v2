"""
GameOptimizerPro — does a tweak fit this PC?

applicable(): the hardware / edition it needs (NVIDIA, AMD, NVMe, Windows 11, Pro). Without it the tweak
is not shown at all.

conflict(): it would work, but against something this PC needs. Such a tweak stays in the list with its
reason, presets, "All safe", the score and the drift check leave it out, and applying it by hand asks
first. Two cases:

  * Ryzen with two chiplets (core.hardware.parks_cores): AMD's driver parks one of them while a game runs.
    That needs the "Balanced" power plan and the Xbox Game Bar — the presets took both away, and games
    then run partly on the chiplet without the 3D cache.
  * less than 16 GB RAM: without memory compression Windows moves memory to the SSD earlier.
"""

from __future__ import annotations

from core.hardware import parks_cores
from core.i18n import tr as _tr

POWER_PLANS = ("ultimate_performance", "power_high")
NEEDS_GAME_BAR = ("disable_game_bar", "remove_xbox", "disable_bg_throttle", "disable_background_apps")
MIN_RAM_GB = 16


def applicable(tweak, hw) -> bool:
    """Hardware / edition filter, used everywhere a tweak can be shown or applied."""
    if hw is None:
        return True
    if tweak.requires_nvidia and not getattr(hw, "is_nvidia", False):
        return False
    if tweak.requires_amd and not getattr(hw, "is_amd_gpu", False):
        return False
    if getattr(tweak, "requires_nvme", False) and not getattr(hw, "has_nvme", False):
        return False
    if getattr(tweak, "requires_win11", False) and getattr(hw, "is_win10", False):
        return False
    if getattr(tweak, "requires_pro", False) and getattr(hw, "is_home", False):
        return False                    # a Pro/Enterprise/Education policy: Home ignores it
    return True


def conflict(tweak_id: str, hw) -> str:
    """Why this tweak is the wrong choice on this PC (app language), '' if nothing speaks against it."""
    if hw is None:
        return ""
    if parks_cores(getattr(hw, "cpu_name", "") or ""):
        if tweak_id in POWER_PLANS:
            return _tr("Deine CPU hat zwei Chiplets: AMDs Treiber legt beim Spielen einen davon schlafen, und das "
                       "klappt nur mit dem Energieplan „Ausbalanciert“.",
                       "Your CPU has two chiplets: AMD's driver parks one of them while a game runs, and that only "
                       "works with the 'Balanced' power plan.")
        if tweak_id in NEEDS_GAME_BAR:
            return _tr("Deine CPU hat zwei Chiplets: damit Spiele auf dem richtigen laufen, verlangt AMD die Xbox "
                       "Game Bar — installiert, eingeschaltet und im Hintergrund erlaubt.",
                       "Your CPU has two chiplets: for games to run on the right one AMD requires the Xbox Game "
                       "Bar — installed, switched on and allowed in the background.")
    ram = float(getattr(hw, "ram_total_gb", 0) or 0)
    if tweak_id == "disable_memory_compression" and 0 < ram < MIN_RAM_GB:
        return _tr(f"Nur {ram:.0f} GB RAM: ohne Speicherkomprimierung lagert Windows früher auf die SSD aus.",
                   f"Only {ram:.0f} GB RAM: without memory compression Windows moves memory to the SSD earlier.")
    return ""


def fits(tweak, hw) -> bool:
    return applicable(tweak, hw) and not conflict(tweak.id, hw)
