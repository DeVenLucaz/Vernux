# =============================================================================
# tools/review_patterns.py — Generated Pattern Review Tool
# Version: 0.1.0
# =============================================================================
# After running build_patterns_db.py, use this tool to audit the generated
# patterns and fill in description_noob fields before shipping.
#
# Usage:
#   python tools/review_patterns.py               # review all missing noob descs
#   python tools/review_patterns.py --source nl2bash  # review one source only
#   python tools/review_patterns.py --stats       # show coverage stats only
#   python tools/review_patterns.py --auto-noob   # auto-generate simple noob descs
#
# The --auto-noob flag generates basic noob descriptions from description_learner.
# They won't be as good as handwritten ones, but are better than empty.
# =============================================================================

from __future__ import annotations

import json
import re
import argparse
from pathlib import Path

ROOT        = Path(__file__).parent.parent
DATA_DIR    = ROOT / "data"
PATTERNS_IN = DATA_DIR / "patterns.json"
PATTERNS_GEN= DATA_DIR / "patterns_generated.json"

# ---------------------------------------------------------------------------
# Auto-noob description generator
# Converts programmer-style learner descriptions into simpler noob language
# ---------------------------------------------------------------------------

# Verb mappings — programmer verbs → plain language
VERB_MAP = {
    "enumerate":         "list",
    "concatenate":       "combine",
    "decompress":        "unpack",
    "recursively":       "across all subfolders",
    "recursion":         "subfolders",
    "traverse":          "go through",
    "iterate":           "go through",
    "directories":       "folders",
    "directory":         "folder",
    "file system":       "storage",
    "stdout":            "screen",
    "stdin":             "keyboard input",
    "stderr":            "error messages",
    "regular expression":"search pattern",
    "regex":             "search pattern",
    "arguments":         "values",
    "argument":          "value",
    "parameters":        "settings",
    "parameter":         "setting",
    "flags":             "options",
    "flag":              "option",
    "repositories":      "project folders",
    "repository":        "project folder",
    "commits":           "save points",
    "commit":            "save point",
    "checksum":          "fingerprint",
    "hash":              "fingerprint",
    "symbolic link":     "shortcut",
    "symlink":           "shortcut",
    "processes":         "running programs",
    "process":           "running program",
    "daemon":            "background program",
    "socket":            "connection",
    "interface":         "network interface",
}


def _clean_plain_text(text: str) -> str:
    """Strip tldr [x] mnemonics, backticks, and extra whitespace."""
    cleaned = re.sub(r"\[([A-Za-z]+)\]", r"\1", text)
    cleaned = cleaned.replace("`", "")
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def auto_noob_desc(command: str, learner_desc: str, category: str) -> str:
    """
    Generate a clear, beginner-friendly noob description from a learner description.
    """
    first = command.strip().split()[0] if command.strip() else "command"
    if not learner_desc or not learner_desc.strip():
        return f"I'll run '{first}' for you."

    desc = _clean_plain_text(learner_desc).rstrip(".")
    desc = re.sub(r"^(Display|Print|Output)\b", "Show", desc, flags=re.IGNORECASE)
    for tech_term, plain_term in VERB_MAP.items():
        pat = r"\b" + re.escape(tech_term) + r"\b"
        if re.search(pat, desc, flags=re.IGNORECASE):
            desc = re.sub(pat, plain_term, desc, flags=re.IGNORECASE, count=1)

    desc = re.sub(r"\s+", " ", desc).strip().rstrip(".")
    if not desc:
        return f"I'll run '{first}' for you."

    # Turn imperative verb phrases ("Show ...", "Search ...") into friendly "I'll ..."
    lower_desc = desc[0].lower() + desc[1:] if len(desc) > 1 else desc.lower()
    if re.match(r"^(add|apply|archive|bundle|check|clean|clear|clone|combine|compare|"
                r"compile|compress|connect|convert|copy|count|create|decode|delete|"
                r"detect|download|edit|encode|encrypt|extract|fetch|filter|find|"
                r"format|generate|get|go|highlight|install|kill|launch|list|load|"
                r"look|make|measure|merge|monitor|move|open|pack|parse|ping|pretty|"
                r"pull|push|read|record|refresh|remove|rename|replace|reset|resolve|"
                r"restart|restore|run|save|scan|search|send|set|share|show|shrink|"
                r"sort|start|stop|switch|sync|test|trace|track|translate|unpack|"
                r"uninstall|update|upgrade|upload|validate|verify|view|watch|write)\b",
                lower_desc):
        out = f"I'll {lower_desc} (using {first})."
    else:
        cat_label = {
            "git": "Git",
            "network": "Network",
            "packages": "Packages",
            "archives": "Archives",
            "android": "Android",
        }.get(category, "")
        prefix = f"{cat_label}: " if cat_label else ""
        out = f"{prefix}{desc[0].upper()}{desc[1:]} (using {first})."

    if len(out) > 140:
        out = out[:136].rstrip() + "...)"
    return out


def get_stats(patterns: list[dict]) -> dict:
    total      = len(patterns)
    by_source  = {}
    has_noob   = 0
    missing    = []

    for p in patterns:
        src = p.get("source_credit", "vernux")
        by_source[src] = by_source.get(src, 0) + 1
        if p.get("description_noob", "").strip():
            has_noob += 1
        else:
            missing.append(p)

    return {
        "total":      total,
        "has_noob":   has_noob,
        "missing":    len(missing),
        "by_source":  by_source,
        "missing_patterns": missing,
    }


def main():
    ap = argparse.ArgumentParser(
        description="Review and fill noob descriptions on generated patterns"
    )
    ap.add_argument("--source",    type=str, default=None,
                    help="Filter to one source: nl2bash, tldr, vernux")
    ap.add_argument("--stats",     action="store_true",
                    help="Show coverage stats only, don't modify")
    ap.add_argument("--auto-noob", action="store_true",
                    help="Auto-fill missing noob descriptions from learner desc")
    ap.add_argument("--category",  type=str, default=None,
                    help="Filter to one category")
    ap.add_argument("--limit",     type=int, default=0,
                    help="Limit how many to auto-fill")
    args = ap.parse_args()

    if not PATTERNS_IN.exists():
        print(f"  ✗ {PATTERNS_IN} not found. Run build_patterns_db.py first.")
        return

    with open(PATTERNS_IN) as f:
        data = json.load(f)
    patterns = data.get("patterns", [])

    # Filter
    if args.source:
        filtered = [p for p in patterns if p.get("source_credit") == args.source]
    elif args.category:
        filtered = [p for p in patterns if p.get("category") == args.category]
    else:
        filtered = patterns

    stats = get_stats(filtered)

    print("\n" + "="*60)
    print("  Pattern Review Stats")
    print("="*60)
    print(f"  Total patterns:        {stats['total']}")
    print(f"  Has noob description:  {stats['has_noob']}")
    print(f"  Missing noob desc:     {stats['missing']}")
    print(f"\n  By source:")
    for src, count in sorted(stats["by_source"].items()):
        print(f"    {src:<16} {count:4d} patterns")

    # Category breakdown of missing
    missing = stats["missing_patterns"]
    if missing:
        by_cat = {}
        for p in missing:
            cat = p.get("category", "other")
            by_cat[cat] = by_cat.get(cat, 0) + 1
        print(f"\n  Missing by category:")
        for cat, cnt in sorted(by_cat.items(), key=lambda x: -x[1]):
            print(f"    {cat:<16} {cnt:4d}")

    if args.stats:
        print()
        return

    # Auto-fill noob descriptions
    if args.auto_noob:
        filled   = 0
        to_fill  = [p for p in patterns if not p.get("description_noob","").strip()]

        if args.source:
            to_fill = [p for p in to_fill if p.get("source_credit") == args.source]
        if args.category:
            to_fill = [p for p in to_fill if p.get("category") == args.category]
        if args.limit:
            to_fill = to_fill[:args.limit]

        print(f"\n  Auto-filling {len(to_fill)} noob descriptions...")

        for p in to_fill:
            noob = auto_noob_desc(
                p.get("command", ""),
                p.get("description_learner", ""),
                p.get("category", "")
            )
            p["description_noob"] = noob
            filled += 1

        # Save back
        data["patterns"] = patterns
        with open(PATTERNS_IN, "w") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)

        print(f"  ✓ Filled {filled} noob descriptions")
        print(f"  ✓ Saved → {PATTERNS_IN}")
        print()
        print("  NOTE: auto-generated noob descriptions are approximate.")
        print("  Review them and rewrite Termux-specific ones by hand.")
        return

    # Show first 10 missing patterns for inspection
    if missing:
        print(f"\n  First {min(10, len(missing))} patterns missing noob description:\n")
        for p in missing[:10]:
            print(f"  [{p.get('source_credit','?')}] [{p.get('category','?')}]")
            print(f"  triggers: {p['triggers'][:2]}")
            print(f"  command:  {p['command'][:80]}")
            print(f"  learner:  {p.get('description_learner','')[:80]}")
            print()

    print("  Run with --auto-noob to auto-fill, or edit patterns.json manually.")
    print()


if __name__ == "__main__":
    main()
