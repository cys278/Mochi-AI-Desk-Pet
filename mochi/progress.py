"""Mochi grows as you focus. 1 XP = 1 minute of focused work."""
from __future__ import annotations

# focus minutes needed to reach each level (level 1 starts at 0)
LEVELS = [0, 30, 90, 180, 300, 480, 720, 1000, 1400, 2000, 3000]
NAMES = ["Seedling", "Sprout", "Leafy", "Budding", "Blooming", "Flowering",
         "Radiant", "Majestic", "Legendary", "Mythic", "Cosmic"]


def level_for(xp_min: float) -> int:
    lvl = 1
    for i, need in enumerate(LEVELS):
        if xp_min >= need:
            lvl = i + 1
    return lvl


def progress(xp_min: float) -> tuple[int, str, int, int]:
    """(level, name, xp into this level, xp needed for next level)"""
    lvl = level_for(xp_min)
    name = NAMES[min(lvl, len(NAMES)) - 1]
    if lvl >= len(LEVELS):
        return lvl, name, int(xp_min - LEVELS[-1]), 0
    return lvl, name, int(xp_min - LEVELS[lvl - 1]), LEVELS[lvl] - LEVELS[lvl - 1]
