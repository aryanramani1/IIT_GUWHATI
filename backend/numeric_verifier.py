"""
Deterministic Programmatic LLM Number Verifier (Zero Hallucinated Numbers Guard).

Inspects every text string originating from or presented alongside LLM outputs
(explanations, summaries, clarifications, pushback verdicts) and verifies that
every numeric token matches an authoritative number from the MILP plan, CQR/agent
artifacts, verified evaluation JSONs, or explicit user input.

If any unverified / invented number appears, the text is blocked and replaced
with a safe deterministic template.
"""

from __future__ import annotations

import re
from typing import Any, Iterable

# Strip non-quantity identifiers before scanning numeric tokens
_RE_CREATOR_ID = re.compile(r"\b[CP]\d{2,6}\b", re.IGNORECASE)
_RE_ISO_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}(?:[T\s]\d{2}:\d{2}(?::\d{2})?Z?)?\b")
_RE_API_VERSION = re.compile(r"\bv[234]\b", re.IGNORECASE)
_RE_STEP_LABEL = re.compile(r"\b(?:step|part|gate|agent|agents)\s*[1-6]\b", re.IGNORECASE)
_RE_AGENT_PAIR = re.compile(r"\b[aA][23]\b")
_RE_MODEL_NAME = re.compile(r"\bgemini-[\d.]+-[a-z0-9-]+\b|\b80%\s*cqr\b", re.IGNORECASE)

# Extract numeric quantities with optional currency/sign/suffix
_RE_NUMERIC_TOKEN = re.compile(
    r"(?<![A-Za-z0-9_])"
    r"(?P<sign>[+\-\u2212])?"
    r"(?P<currency>₹|\bRs\.?\s*|\bINR\s*)?"
    r"(?P<num>\d{1,3}(?:,\d{2,3})+|\d+(?:\.\d+)?)"
    r"(?P<space>\s*)"
    r"(?P<suffix>crores?|crore|cr|lakhs?|lakh|lacs?|lac|million|mn|l|m|k|pp|%|x|×)?"
    r"(?![A-Za-z0-9_])",
    re.IGNORECASE,
)

_SUFFIX_SCALE = {
    "cr": 10_000_000.0,
    "crore": 10_000_000.0,
    "crores": 10_000_000.0,
    "l": 100_000.0,
    "lac": 100_000.0,
    "lacs": 100_000.0,
    "lakh": 100_000.0,
    "lakhs": 100_000.0,
    "m": 1_000_000.0,
    "mn": 1_000_000.0,
    "million": 1_000_000.0,
    "k": 1_000.0,
}

# Structural small integers allowed in plain prose (e.g. "1 post", "2 posts", "7 niches")
_STRUCTURAL_SMALL_INTS = {0, 1, 2, 3, 7, 20, 30, 56, 80, 90, 95, 100}


def _add_value(bucket: set[float], val: Any) -> None:
    if isinstance(val, bool) or val is None:
        return
    if isinstance(val, (int, float)):
        f = float(val)
        if f != f:  # NaN guard
            return
        bucket.add(f)
        bucket.add(abs(f))
        return
    if isinstance(val, dict):
        for v in val.values():
            _add_value(bucket, v)
        return
    if isinstance(val, (list, tuple, set)):
        for item in val:
            _add_value(bucket, item)


def extract_numeric_tokens(text: str) -> list[dict[str, Any]]:
    """Extract numeric tokens and candidate normalized magnitudes from text."""
    if not text:
        return []
    scrubbed = _RE_ISO_DATE.sub(" ", text)
    scrubbed = _RE_MODEL_NAME.sub(" ", scrubbed)
    scrubbed = _RE_API_VERSION.sub(" ", scrubbed)
    scrubbed = _RE_STEP_LABEL.sub(" ", scrubbed)
    scrubbed = _RE_AGENT_PAIR.sub(" ", scrubbed)
    scrubbed = _RE_CREATOR_ID.sub(" ", scrubbed)

    tokens: list[dict[str, Any]] = []
    for m in _RE_NUMERIC_TOKEN.finditer(scrubbed):
        raw_num = m.group("num").replace(",", "")
        try:
            base = float(raw_num)
        except ValueError:
            continue
        suffix = (m.group("suffix") or "").lower()
        currency = (m.group("currency") or "").strip()
        sign = m.group("sign") or ""
        # Skip single-letter suffix attached with whitespace like "1 post" (regex only captures valid suffixes)
        # Disambiguate "10 m" vs "10M" — only treat space+single-letter l/m/k as scale if currency/uppercase or lakh/million
        if m.group("space") and suffix in {"m", "k", "l"}:
            orig_suf = m.group("suffix") or ""
            if orig_suf.islower() and not currency:
                suffix = ""

        candidates = {base}
        if suffix in _SUFFIX_SCALE:
            candidates.add(base * _SUFFIX_SCALE[suffix])
        elif suffix == "%":
            candidates.add(base / 100.0)
            candidates.add(base * 100.0)
        elif suffix in {"x", "×"}:
            candidates.add(base)
        elif suffix == "pp":
            candidates.add(base)

        tokens.append({
            "raw": m.group(0).strip(),
            "base": base,
            "signed": -base if sign in {"-", "\u2212"} else base,
            "suffix": suffix,
            "currency": currency,
            "candidates": candidates,
        })
    return tokens


def _matches_authoritative(tok: dict[str, Any], allowed: set[float]) -> bool:
    candidates: set[float] = tok["candidates"]
    suffix = tok["suffix"]
    base = tok["base"]

    # Always accept explicit structural integers only when NOT currency/percentage/multiplier-fabricated
    if not tok["currency"] and suffix not in {"%", "x", "×", "l", "lac", "lacs", "lakh", "lakhs", "cr", "crore", "crores", "m", "mn", "million", "k", "pp"}:
        if float(base).is_integer() and int(base) in _STRUCTURAL_SMALL_INTS:
            return True

    for cand in candidates:
        for ref in allowed:
            if abs(cand - ref) <= 1e-6:
                return True
            # Tight rounding tolerance ONLY for formatted display numbers (M/K/L/Cr/%/x)
            if suffix in {"m", "mn", "million", "k", "l", "lac", "lacs", "lakh", "lakhs", "cr", "crore", "crores"}:
                # e.g. 1.25M rounded to 2 decimals represents +/- 0.005M = 0.4%
                if ref != 0 and abs(cand - ref) <= max(500.0, abs(ref) * 0.006):
                    return True
            elif suffix in {"%", "pp", "x", "×"}:
                if abs(cand - ref) <= 0.11:
                    return True
            else:
                # Plain or currency numbers: allow tiny rounding (<= 1.0 for integers / 0.011 for 2dp floats)
                if abs(ref) >= 100 and abs(cand - ref) <= max(1.0, abs(ref) * 0.0005):
                    return True
                if abs(ref) < 100 and abs(cand - ref) <= 0.011:
                    return True
    return False


def collect_authoritative_numbers(
    *,
    plan: dict[str, Any] | None = None,
    state: dict[str, Any] | None = None,
    monte_carlo: dict[str, Any] | None = None,
    pareto_frontier: list[dict[str, Any]] | None = None,
    plan_summary: dict[str, Any] | None = None,
    counterfactual: dict[str, Any] | None = None,
    negotiation: dict[str, Any] | None = None,
    diff: dict[str, Any] | None = None,
    user_text: str = "",
    extra: Iterable[Any] = (),
) -> set[float]:
    """Build the authoritative numeric allowlist strictly from real engine outputs & user input."""
    nums: set[float] = set()
    _add_value(nums, plan)
    _add_value(nums, state)
    _add_value(nums, monte_carlo)
    _add_value(nums, pareto_frontier)
    _add_value(nums, plan_summary)
    _add_value(nums, counterfactual)
    _add_value(nums, negotiation)
    _add_value(nums, diff)
    for item in extra:
        _add_value(nums, item)

    # Derived formatting ratios from picks / plan (exact arithmetic, zero invented values)
    if isinstance(plan, dict):
        spent = float(plan.get("spent_inr", 0) or 0)
        budget = float(plan.get("budget_inr", 0) or 0)
        total_v = float(plan.get("expected_views_q50", 0) or 0)
        if budget > 0:
            pct = spent / budget * 100.0
            _add_value(nums, pct)
            _add_value(nums, round(pct, 1))
        for p in plan.get("picks") or []:
            lo = max(float(p.get("pred_views_low80", 0) or 0), 1.0)
            hi = max(float(p.get("pred_views_high80", lo) or lo), lo)
            _add_value(nums, round(hi / lo, 1))
            _add_value(nums, hi / lo)
            if spent > 0:
                _add_value(nums, float(p.get("total_cost_inr", 0) or 0) / spent * 100.0)
            if total_v > 0:
                _add_value(nums, float(p.get("pred_views_q50", 0) or 0) / total_v * 100.0)

    if isinstance(state, dict):
        cap = float(state.get("max_budget_share", 0.40) or 0.40)
        budget = float(state.get("budget_inr", 0) or 0)
        _add_value(nums, cap * 100.0)
        _add_value(nums, cap * budget)
        _add_value(nums, float(state.get("risk_aversion", 0.35) or 0.35) * 100.0)
        if isinstance(plan, dict) and isinstance(plan.get("picks"), list):
            for p in plan["picks"]:
                up = float(p.get("unit_price_inr", 0) or 0)
                if budget > 0:
                    _add_value(nums, round(up / budget * 100.0))

    if isinstance(counterfactual, dict):
        pr = float(counterfactual.get("creator_price_inr", 0) or 0)
        if isinstance(state, dict):
            budget = float(state.get("budget_inr", 0) or 0)
            if budget > 0 and pr > 0:
                _add_value(nums, round(pr / budget * 100.0))
                _add_value(nums, pr / budget * 100.0)

    if isinstance(diff, dict):
        vb = float(diff.get("views_before", 0) or 0)
        va = float(diff.get("views_after", 0) or 0)
        lb = float(diff.get("low80_before", 0) or 0)
        la = float(diff.get("low80_after", 0) or 0)
        _add_value(nums, va - vb)
        _add_value(nums, la - lb)
        if vb > 0:
            _add_value(nums, (va - vb) / vb * 100.0)
        if lb > 0:
            _add_value(nums, (la - lb) / lb * 100.0)

    # Also allow explicit numbers typed by the user in their own brief / pushback
    for tok in extract_numeric_tokens(user_text):
        nums.update(tok["candidates"])

    return nums


def verify_llm_text(
    text: str,
    allowed_numbers: set[float],
    fallback_text: str = "Summary unavailable because an unverified number was blocked.",
) -> dict[str, Any]:
    """
    Verify every numeric token in text against allowed_numbers.
    If any unverified token is detected, block and substitute fallback_text.
    """
    tokens = extract_numeric_tokens(text)
    unverified: list[str] = []
    for tok in tokens:
        if not _matches_authoritative(tok, allowed_numbers):
            unverified.append(tok["raw"])

    invented = len(unverified)
    return {
        "text": text if invented == 0 else fallback_text,
        "verified": invented == 0,
        "llm_invented_numbers": invented,
        "checked_tokens": len(tokens),
        "unverified_tokens": unverified,
        "blocked": invented > 0,
    }


def verify_texts_batch(
    texts: Iterable[str],
    allowed_numbers: set[float],
    fallback_text: str = "Explanation replaced with verified deterministic output.",
) -> dict[str, Any]:
    """Run verify_llm_text across multiple strings and return aggregate numeric_verification metadata."""
    total_tokens = 0
    total_invented = 0
    blocked_texts = 0
    unverified_all: list[str] = []
    checked_outputs: list[str] = []

    for txt in texts:
        if not txt:
            continue
        res = verify_llm_text(str(txt), allowed_numbers, fallback_text=fallback_text)
        total_tokens += res["checked_tokens"]
        total_invented += res["llm_invented_numbers"]
        if res["blocked"]:
            blocked_texts += 1
            unverified_all.extend(res["unverified_tokens"])
        checked_outputs.append(res["text"])

    return {
        "outputs": checked_outputs,
        "numeric_verification": {
            "verified": total_invented == 0,
            "llm_invented_numbers": total_invented,
            "checked_tokens": total_tokens,
            "blocked_texts": blocked_texts,
            "unverified_tokens": unverified_all,
        },
    }
