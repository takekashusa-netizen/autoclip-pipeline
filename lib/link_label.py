#!/usr/bin/env python3
"""lib/link_label.py "<title>" [--url URL] -> prints the folder label for a source.

Order: explicit label wins (handled by the caller), then game from the title, then a type guess.
Labels are plain folder names: warzone, apex, nba-2k, mw4, podcast, other.
"""
import re
import sys

RULES = [
    (r"arc[ -]?raiders", "arc-raiders"),
    (r"modern warfare|\bmw4\b|\bmw3\b", "mw4"),
    (r"warzone|\bwz\b|call of duty|\bcod\b|black ops", "warzone"),
    (r"apex", "apex"),
    (r"\b2k\d*\b|nba", "nba-2k"),
    (r"podcast|episode|ep\.? ?\d+|interview|keynote|conference|sermon", "podcast"),
]


def label_for(title="", url=""):
    text = f"{title} {url}".lower()
    for pat, name in RULES:
        if re.search(pat, text):
            return name
    return "other"


if __name__ == "__main__":
    args = sys.argv[1:]
    url = ""
    if "--url" in args:
        i = args.index("--url")
        url = args[i + 1]
        del args[i:i + 2]
    print(label_for(" ".join(args), url))
