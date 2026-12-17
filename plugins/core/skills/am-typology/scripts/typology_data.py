#!/usr/bin/env python3
"""Shared data access for the am-typology lookup and check scripts.

The single source of truth is data/typologies.json next to this skill.
Python 3 standard library only. No network, no model access.
"""

import difflib
import json
import re
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
DATA_PATH = SKILL_DIR / "data" / "typologies.json"
SCALE_BANDS = ("small", "medium", "large")


def load_data(path=None):
    with open(path or DATA_PATH, encoding="utf-8") as handle:
        return json.load(handle)


def normalize(text):
    text = str(text).strip().lower()
    text = text.replace("_", " ").replace("-", " ").replace("/", " ")
    return re.sub(r"\s+", " ", text).strip()


def names_for(profile):
    names = [profile["id"], profile["name_en"], profile.get("name_zh", "")]
    names.extend(profile.get("aliases", []))
    return [n for n in names if n]


def find_exact(data, query):
    """Return the profile whose id, name, or alias matches exactly."""
    wanted = normalize(query)
    for profile in data["typologies"]:
        for name in names_for(profile):
            if normalize(name) == wanted:
                return profile
    return None


def candidates(data, query, limit=5):
    """Return near-miss profiles for a query. Never pick one silently."""
    wanted = normalize(query)
    scored = []
    for profile in data["typologies"]:
        best = 0.0
        for name in names_for(profile):
            norm = normalize(name)
            ratio = difflib.SequenceMatcher(None, wanted, norm).ratio()
            if wanted and (wanted in norm or norm in wanted):
                ratio = max(ratio, 0.8)
            best = max(best, ratio)
        if best >= 0.45:
            scored.append((best, profile))
    scored.sort(key=lambda item: (-item[0], item[1]["id"]))
    return [profile for _score, profile in scored[:limit]]
