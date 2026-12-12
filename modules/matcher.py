# =============================================================================
# modules/matcher.py — Natural Language Pattern Matching Engine
# Version: 0.9.1 | Phase 8 — Pure Data Engine
# =============================================================================

import json
import os
import re
from collections import defaultdict
from difflib import SequenceMatcher
from functools import lru_cache

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
PATTERNS_FILE      = os.path.join(os.path.dirname(__file__), "../data/patterns.json")
CONFIDENCE_THRESHOLD = 0.42   # Below this → "did you mean?" instead of match
FUZZY_BOOST          = 0.15   # Bonus for fuzzy token overlap

# Noise words — stripped before matching (keep action verbs like make/find/show/get!)
STOP_WORDS = {
    "i", "want", "to", "can", "you", "please", "help", "me", "my",
    "how", "do", "a", "an", "the", "in", "on", "for",
    "need", "would", "like", "could", "should", "is", "are", "it",
    "this", "that", "with", "from", "just", "now", "up", "and", "let",
    "give", "tell",
    # Question words — prevent "what is grep" matching pattern commands
    "what", "which", "who", "does", "explain", "mean", "why", "when",
}

# Lightweight deterministic synonym & inflection map (pure-data normalization)
SYNONYMS = {
    "folders":      "folder",
    "directory":    "folder",
    "directories":  "folder",
    "dir":          "folder",
    "dirs":         "folder",
    "files":        "file",
    "packages":     "package",
    "pkgs":         "package",
    "pkg":          "package",
    "repos":        "repository",
    "repo":         "repository",
    "repositories": "repository",
    "processes":    "process",
    "procs":        "process",
    "proc":         "process",
    "programs":     "process",
    "program":      "process",
    "apps":         "package",
    "deleting":     "delete",
    "remove":       "delete",
    "removing":     "delete",
    "del":          "delete",
    "erase":        "delete",
    "compressing":  "compress",
    "zipping":      "zip",
    "unzipping":    "unzip",
    "unpack":       "unzip",
    "extracting":   "extract",
    "downloading":  "download",
    "installing":   "install",
    "checking":     "check",
    "running":      "run",
    "space":        "storage",
    "disk":         "storage",
    "memory":       "ram",
    "wifi":         "internet",
    "network":      "internet",
    "connection":   "internet",
}

FILLER_NOUNS = {
    "file", "folder", "directory", "dir", "package", "pkg",
    "repo", "repository", "url", "link", "script", "archive",
    "process", "program", "text", "command",
}

# ---------------------------------------------------------------------------
# Pattern loader
# ---------------------------------------------------------------------------
_PATTERNS_CACHE: list[dict] | None = None
_PLACEHOLDER_RE = re.compile(r"\{\w+\}")
_INDEX_KEY: tuple[int, int] | None = None
_COMPILED_PATTERNS: list[tuple[dict, bool, list[tuple[list[str], list[str], int, bool]]]] = []
_TOKEN_INDEX: dict[str, set[int]] = defaultdict(set)
_VOCAB_BIGRAMS: dict[str, set[str]] = defaultdict(set)
_FUZZY_VOCAB_CACHE: dict[str, tuple[str, ...]] = {}


def _compile_trigger(trigger: str, is_id: bool = False) -> tuple[list[str], list[str], int, bool] | None:
    raw_parts = trigger.lower().split()
    slots = sum(1 for t in raw_parts if t.startswith("{") and t.endswith("}"))
    literal_tokens = [
        t for t in raw_parts
        if not (t.startswith("{") and t.endswith("}")) and t not in STOP_WORDS
    ]
    if not literal_tokens:
        return None
    return literal_tokens, [SYNONYMS.get(t, t) for t in literal_tokens], slots, is_id


def _ensure_index(patterns: list[dict]):
    """Build or refresh pre-tokenized triggers and inverted token/vocab-bigram indexes."""
    global _INDEX_KEY, _COMPILED_PATTERNS, _TOKEN_INDEX, _VOCAB_BIGRAMS
    key = (id(patterns), len(patterns))
    if _INDEX_KEY == key:
        return

    compiled = []
    tok_idx: dict[str, set[int]] = defaultdict(set)

    for idx, p in enumerate(patterns):
        has_ph = bool(_PLACEHOLDER_RE.search(p.get("command", "")))
        trigs = []
        for t in p.get("triggers", []):
            ct = _compile_trigger(t, is_id=False)
            if ct:
                trigs.append(ct)
        pid_ct = _compile_trigger(p.get("id", "").replace("_", " "), is_id=True)
        if pid_ct:
            trigs.append(pid_ct)

        for literal_tokens, norm_trig, _, _ in trigs:
            for tok in set(literal_tokens) | set(norm_trig):
                tok_idx[tok].add(idx)

        compiled.append((p, has_ph, trigs))

    vocab_bg: dict[str, set[str]] = defaultdict(set)
    for tok in tok_idx:
        if len(tok) >= 2:
            for i in range(len(tok) - 1):
                vocab_bg[tok[i:i + 2]].add(tok)

    _COMPILED_PATTERNS = compiled
    _TOKEN_INDEX = tok_idx
    _VOCAB_BIGRAMS = vocab_bg
    _FUZZY_VOCAB_CACHE.clear()
    _INDEX_KEY = key


def _matching_vocab_tokens(tok: str) -> tuple[str, ...]:
    """Return index vocabulary tokens equal to or fuzzy-similar (>=0.8) to tok."""
    cached = _FUZZY_VOCAB_CACHE.get(tok)
    if cached is not None:
        return cached
    hits = set()
    if tok in _TOKEN_INDEX:
        hits.add(tok)
    lt = len(tok)
    if lt >= 3:
        cand_words = set()
        for i in range(lt - 1):
            cand_words.update(_VOCAB_BIGRAMS.get(tok[i:i + 2], ()))
        for w in cand_words:
            if w in hits:
                continue
            lw = len(w)
            if 5 * (lt if lt < lw else lw) < 2 * (lt + lw):
                continue
            if _fuzzy_ratio(tok, w) >= 0.8:
                hits.add(w)
    res = tuple(hits)
    if len(_FUZZY_VOCAB_CACHE) < 4096:
        _FUZZY_VOCAB_CACHE[tok] = res
    return res


def load_patterns(force_reload: bool = False) -> list[dict]:
    """
    Load patterns from data/patterns.json.
    Cached in memory after first load.
    """
    global _PATTERNS_CACHE, _INDEX_KEY
    if _PATTERNS_CACHE is not None and not force_reload:
        return _PATTERNS_CACHE

    path = os.path.abspath(PATTERNS_FILE)
    if not os.path.exists(path):
        _PATTERNS_CACHE = []
        _INDEX_KEY = None
        return _PATTERNS_CACHE

    try:
        with open(path, "r") as f:
            data = json.load(f)
        _PATTERNS_CACHE = data.get("patterns", [])
    except (json.JSONDecodeError, IOError):
        _PATTERNS_CACHE = []

    _INDEX_KEY = None
    return _PATTERNS_CACHE


# ---------------------------------------------------------------------------
# Keyword extraction
# ---------------------------------------------------------------------------

def extract_keywords(user_input: str) -> list[str]:
    """
    Extract meaningful keywords from user input.
    Lowercases, strips punctuation while preserving dotted filenames & hyphenated names,
    and removes stop words. Returns list of tokens.
    """
    text   = user_input.lower().strip()
    tokens = re.findall(r"[a-z0-9_]+(?:[.\-][a-z0-9_]+)*", text)
    return [t for t in tokens if t not in STOP_WORDS and len(t) > 1]


def _normalize_tokens(tokens: list[str]) -> list[str]:
    """Map inflections and common Termux synonyms to canonical tokens."""
    return [SYNONYMS.get(t, t) for t in tokens]


# ---------------------------------------------------------------------------
# Scoring
# ---------------------------------------------------------------------------

@lru_cache(maxsize=8192)
def _fuzzy_ratio(a: str, b: str) -> float:
    """Fast length-bounded fuzzy similarity ratio in [0.0, 1.0]."""
    la, lb = len(a), len(b)
    if 5 * (la if la < lb else lb) < 2 * (la + lb):
        return 0.0
    if set(a).isdisjoint(b):
        return 0.0
    return SequenceMatcher(None, a, b).ratio()


def _score_tokens(keywords: list[str], trigger_tokens: list[str], slot_count: int = 0) -> tuple[float, int]:
    """Compute (overlap_score, matched_token_count) with optional {placeholder} slot credit."""
    if not trigger_tokens or not keywords:
        return 0.0, 0

    matched = 0.0
    hits = 0
    unmatched_kw = 0
    for kw in keywords:
        if kw in trigger_tokens:
            matched += 1.0
            hits += 1
            continue
        best_fuzzy = max((_fuzzy_ratio(kw, tt) for tt in trigger_tokens), default=0.0)
        if best_fuzzy >= 0.8:
            matched += best_fuzzy * 0.8
            hits += 1
        else:
            unmatched_kw += 1

    # Credit wildcard {placeholder} slots only when at least one literal/fuzzy trigger word matched
    if hits > 0 and slot_count > 0 and unmatched_kw > 0:
        matched += min(slot_count, unmatched_kw) * 0.50

    denominator = max(len(trigger_tokens) + slot_count, len(keywords))
    return matched / denominator, hits


def _score_compiled_trigger(
    keywords: list[str], norm_kw: list[str],
    literal_tokens: list[str], norm_trig: list[str],
    slots: int, has_placeholders: bool,
) -> float:
    """Score pre-tokenized keywords against pre-tokenized trigger data."""
    if keywords == literal_tokens and slots == 0:
        return 1.0

    raw_score, raw_hits = _score_tokens(keywords, literal_tokens, slots)
    norm_score, norm_hits = _score_tokens(norm_kw, norm_trig, slots)
    norm_score *= 0.95

    score = max(raw_score, norm_score)
    best_hits = max(raw_hits, norm_hits)
    # Prevent a single stray word from firing a multi-word no-arg command (e.g. "clean junk" -> clear)
    if not has_placeholders and slots == 0 and len(literal_tokens) >= 2 and len(keywords) >= 2 and best_hits <= 1:
        score *= 0.65
    return score


def _token_overlap_score(keywords: list[str], trigger: str, has_placeholders: bool = True) -> float:
    """
    Score how well user keywords match a trigger phrase.
    Combines literal token overlap, {placeholder} slot awareness, fuzzy typos,
    and deterministic synonym normalization.
    """
    if not keywords or not trigger:
        return 0.0

    ct = _compile_trigger(trigger)
    if not ct:
        return 0.0
    literal_tokens, norm_trig, slots, _ = ct
    return _score_compiled_trigger(
        keywords, _normalize_tokens(keywords),
        literal_tokens, norm_trig, slots, has_placeholders,
    )


def score_pattern(keywords: list[str], pattern: dict) -> float:
    """
    Score a pattern against extracted keywords.
    Checks all triggers and returns the best score.
    """
    if not keywords:
        return 0.0

    triggers = pattern.get("triggers", [])
    has_placeholders = bool(re.search(r"\{\w+\}", pattern.get("command", "")))
    best     = 0.0
    for trigger in triggers:
        s = _token_overlap_score(keywords, trigger, has_placeholders=has_placeholders)
        if s > best:
            best = s

    # Bonus: if the pattern ID itself overlaps with keywords
    pid_tokens = pattern.get("id", "").replace("_", " ").split()
    id_score   = _token_overlap_score(keywords, " ".join(pid_tokens), has_placeholders=has_placeholders)
    best       = max(best, id_score * 0.9)

    return round(best, 3)


# ---------------------------------------------------------------------------
# Parameter extraction
# ---------------------------------------------------------------------------

def _extract_raw_tokens(user_input: str) -> list[str]:
    """Tokenize user input while preserving quotes, URLs, paths, filenames, and hyphenated names."""
    token_re = re.compile(
        r'"([^"]+)"|\'([^\']+)\'|'
        r'(https?://\S+|git@\S+|'
        r'(?:~/|/|\.\.?/)\S+|'
        r'\S+/\S*|'
        r'\S+\.[a-zA-Z0-9]{1,8}|'
        r'[a-zA-Z0-9_]+(?:-[a-zA-Z0-9_]+)+|'
        r'[a-zA-Z0-9_]+)'
    )
    tokens = []
    for m in token_re.finditer(user_input.strip()):
        tok = m.group(1) or m.group(2) or m.group(3)
        if tok:
            tokens.append(tok.rstrip(".,;:!?"))
    return tokens


def extract_params(user_input: str, pattern: dict) -> dict:
    """
    Extract {placeholder} values from the user's input.
    Preserves URLs, paths, filenames with extensions, and hyphenated package names.
    """
    command      = pattern.get("command", "")
    params       = {}
    placeholders = re.findall(r"\{(\w+)\}", command)

    if not placeholders:
        return params

    CONNECTOR_WORDS = {
        "called", "named", "name", "for", "of", "about", "at", "as",
        "into", "inside", "under", "using", "via", "out", "all", "new",
        "to", "from", "with", "in", "on", "my", "the", "a", "an",
        "please", "want", "need", "get", "make", "create", "delete", "del",
        "erase", "remove", "rename", "move", "compress", "zip", "pack",
        "unzip", "unpack", "extract", "install", "run", "open", "read",
        "view", "show", "display", "list", "check", "find", "edit",
        "copy", "save", "download", "clone", "search", "kill", "stop",
        "chmod", "share", "send", "upload", "push",
    }

    trigger_words = set()
    for t in pattern.get("triggers", []):
        for w in t.lower().split():
            if not (w.startswith("{") and w.endswith("}")):
                trigger_words.add(w)
                trigger_words.add(SYNONYMS.get(w, w))

    raw_tokens = _extract_raw_tokens(user_input)
    args = []
    fuzzy_skipped = []
    for tok in raw_tokens:
        low = tok.lower()
        norm_low = SYNONYMS.get(low, low)
        is_special = ("/" in tok or "." in tok or "-" in tok or ":" in tok)
        if not is_special and (
            low in STOP_WORDS or low in CONNECTOR_WORDS or low in trigger_words
            or norm_low in STOP_WORDS or norm_low in CONNECTOR_WORDS or norm_low in trigger_words
        ):
            continue
        if not is_special and any(
            abs(len(low) - len(tw)) <= 1 and SequenceMatcher(None, low, tw).ratio() >= 0.82
            for tw in trigger_words if len(tw) >= 7 and tw not in FILLER_NOUNS
        ):
            fuzzy_skipped.append(tok)
            continue
        args.append(tok)
    if not args and fuzzy_skipped:
        args = fuzzy_skipped

    # Drop generic filler nouns ('file', 'folder', etc.) when a concrete value exists
    non_filler = [a for a in args if a.lower() not in FILLER_NOUNS]
    if non_filler:
        args = non_filler

    for i, placeholder in enumerate(placeholders):
        val = args[i] if i < len(args) else (args[-1] if args else f"<{placeholder}>")
        # Avoid double extensions when command already appends .zip / .py (e.g. unzip {file}.zip)
        suffix_m = re.search(rf"\{{{placeholder}\}}(\.[a-zA-Z0-9]+)", command)
        if suffix_m:
            ext = suffix_m.group(1)
            if val.lower().endswith(ext.lower()):
                val = val[:-len(ext)]
        params[placeholder] = val

    return params


# ---------------------------------------------------------------------------
# Main match function
# ---------------------------------------------------------------------------

def match(user_input: str) -> dict:
    """
    Match user input against all loaded patterns.

    Returns:
      {
        found:      bool
        pattern:    dict | None   — the matched pattern entry
        confidence: float
        params:     dict          — extracted {placeholder} values
        candidates: list[dict]    — top 3 near-misses (for "did you mean?")
      }
    """
    patterns = load_patterns()
    keywords = extract_keywords(user_input)

    if not patterns or not keywords:
        return {
            "found": False, "pattern": None,
            "confidence": 0.0, "params": {},
            "candidates": []
        }

    _ensure_index(patterns)
    norm_kw = _normalize_tokens(keywords)
    candidate_indices: set[int] = set()
    for tok in set(keywords) | set(norm_kw):
        for vtok in _matching_vocab_tokens(tok):
            candidate_indices.update(_TOKEN_INDEX.get(vtok, ()))

    # Score candidate patterns using precomputed trigger tokens
    scored = []
    for idx in sorted(candidate_indices):
        p, has_ph, trigs = _COMPILED_PATTERNS[idx]
        best = 0.0
        for literal_tokens, norm_trig, slots, is_id in trigs:
            s = _score_compiled_trigger(keywords, norm_kw, literal_tokens, norm_trig, slots, has_ph)
            if is_id:
                s *= 0.9
            if s > best:
                best = s
        s_rounded = round(best, 3)
        if s_rounded > 0:
            scored.append((s_rounded, p))

    # Sort descending
    scored.sort(key=lambda x: x[0], reverse=True)

    if not scored:
        return {
            "found": False, "pattern": None,
            "confidence": 0.0, "params": {},
            "candidates": []
        }

    best_score, best_pattern = scored[0]
    candidates = [p for _, p in scored[1:4]]  # Top 3 near-misses

    if best_score >= CONFIDENCE_THRESHOLD:
        params = extract_params(user_input, best_pattern)
        return {
            "found":      True,
            "pattern":    best_pattern,
            "confidence": best_score,
            "params":     params,
            "candidates": candidates,
        }
    else:
        return {
            "found":      False,
            "pattern":    None,
            "confidence": best_score,
            "params":     {},
            "candidates": [p for _, p in scored[:3]],
        }
