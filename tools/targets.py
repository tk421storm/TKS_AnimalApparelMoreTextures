"""Loads tools/targets.json and checks it against Export/manifest.json.

  python -I targets.py          report counts, targets missing from targets.json, and listed names not exported

Other tools import load_targets() to get {defName: group} for the animals we generate for.
"""
import json, os

HERE = os.path.dirname(os.path.abspath(__file__))
EXPORT = os.path.join(HERE, "..", "Export")
GENERATE = ("quadruped", "insect", "bird")


def load_groups():
    """{defName: group} for every listed animal; raises on a name listed twice."""
    groups = json.load(open(os.path.join(HERE, "targets.json"), encoding="utf-8"))["groups"]
    out = {}
    for group, names in groups.items():
        for n in names:
            if n in out:
                raise ValueError(f"{n} is listed in both {out[n]} and {group}")
            out[n] = group
    return out


def load_targets():
    """{defName: group} for the animals in a generating group (quadruped, insect, bird)."""
    return {n: g for n, g in load_groups().items() if g in GENERATE}


def main():
    groups = load_groups()
    animals = {a["defName"]: a for a in json.load(open(os.path.join(EXPORT, "manifest.json")))["animals"] if a["graphics"]}
    exported = {n for n, a in animals.items() if a["target"]}
    for g in list(GENERATE) + ["hard", "skip"]:
        print(f"{g:10} {sum(1 for v in groups.values() if v == g)}")
    unlisted = sorted(exported - set(groups))
    if unlisted:
        print("exported targets not in targets.json (treated as skip):", ", ".join(unlisted))
    stale = sorted(set(groups) - set(animals))
    if stale:
        print("listed but not in this export (mod not loaded?):", ", ".join(stale))
    if not unlisted and not stale:
        print("targets.json covers every exported target")


if __name__ == "__main__":
    main()
