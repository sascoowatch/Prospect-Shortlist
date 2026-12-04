"""
Offline tests for prospect_shortlist.py.
Run:  py test_prospect_shortlist.py
"""

import sys
import os

# Add this file's directory to the path so the import works however the test is run.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from prospect_shortlist import score_row, build_reason

CFG = {
    "employee_min":    10,
    "employee_max":    200,
    "employee_weight": 20,
    "locations":       ["London", "Remote"],
    "location_weight": 15,
    "industries":      ["SaaS", "Fintech"],
    "industry_weight": 15,
    "hiring_keywords": ["sales", "growth", "GTM", "business development"],
    "hiring_weight":   25,
    "note_keywords":   ["Series A", "expanding"],
    "note_weight":     10,
    "penalty_keywords": ["enterprise only", "no outbound"],
    "penalty_weight":  20,
}


def test_full_match():
    """A row matching every rule scores the sum of all weights."""
    row = {
        "company":      "Alpha",
        "employees":    "50",
        "location":     "London",
        "industry":     "SaaS",
        "hiring_roles": "sales lead growth",
        "notes":        "Series A just closed",
    }
    score, reasons, flags = score_row(row, CFG)
    # employee_weight + location_weight + industry_weight + hiring_weight + note_weight
    assert score == 20 + 15 + 15 + 25 + 10, f"expected 85, got {score}"
    assert flags == [], f"expected no flags, got {flags}"
    print("PASS test_full_match")


def test_no_match():
    """A row matching no rules scores 0 and has no flags (all fields present)."""
    row = {
        "company":      "Beta",
        "employees":    "5",    # below employee_min of 10
        "location":     "Tokyo",
        "industry":     "Mining",
        "hiring_roles": "operations manager",
        "notes":        "established 1990",
    }
    score, reasons, flags = score_row(row, CFG)
    assert score == 0, f"expected 0, got {score}"
    assert flags == [], f"expected no flags, got {flags}"
    print("PASS test_no_match")


def test_missing_employees_flagged():
    """A row with no employee count still scores on other fields and flags the gap."""
    row = {
        "company":      "Gamma",
        "employees":    "",
        "location":     "London",
        "industry":     "SaaS",
        "hiring_roles": "sales",
        "notes":        "",
    }
    score, reasons, flags = score_row(row, CFG)
    assert "employees missing" in flags, f"expected employees flag, got {flags}"
    # location + industry + hiring should still fire
    assert score == 15 + 15 + 25, f"expected 55, got {score}"
    print("PASS test_missing_employees_flagged")


def test_employees_not_a_number():
    """A non-integer employees field is flagged and scored on other fields."""
    row = {
        "company":      "Zeta",
        "employees":    "fifty",
        "location":     "London",
        "industry":     "SaaS",
        "hiring_roles": "sales",
        "notes":        "",
    }
    score, reasons, flags = score_row(row, CFG)
    assert "employees not a number" in flags, f"expected parse-error flag, got {flags}"
    # location + industry + hiring should still fire
    assert score == 15 + 15 + 25, f"expected 55, got {score}"
    print("PASS test_employees_not_a_number")


def test_multiword_keyword_match():
    """A multi-word keyword like 'business development' fires correctly."""
    row = {
        "company":      "Eta",
        "employees":    "50",
        "location":     "London",
        "industry":     "SaaS",
        "hiring_roles": "GTM lead business development",
        "notes":        "",
    }
    score, reasons, flags = score_row(row, CFG)
    # employee + location + industry + hiring (GTM and business development both match, weight added once)
    assert score == 20 + 15 + 15 + 25, f"expected 75, got {score}"
    assert any("business development" in r for r in reasons), f"multi-word keyword missing: {reasons}"
    print("PASS test_multiword_keyword_match")


def test_penalty_subtracts_once():
    """Penalty deducts once even when two penalty keywords both match."""
    row = {
        "company":      "Delta",
        "employees":    "50",
        "location":     "London",
        "industry":     "SaaS",
        "hiring_roles": "sales enterprise only no outbound",  # both penalty keywords
        "notes":        "",
    }
    score, reasons, flags = score_row(row, CFG)
    # employee + location + industry + hiring - penalty (once, not twice)
    assert score == 20 + 15 + 15 + 25 - 20, f"expected 55, got {score}"
    reason = build_reason(reasons, flags)
    assert "enterprise only" in reason
    assert "no outbound" in reason
    print("PASS test_penalty_subtracts_once")


def test_keyword_word_boundary():
    """'account' should not fire on 'accountant'; 'sales' should not fire on 'salesforce'."""
    row = {
        "company":      "Epsilon",
        "employees":    "50",
        "location":     "London",
        "industry":     "SaaS",
        "hiring_roles": "accountant salesforce engineer",
        "notes":        "",
    }
    score, reasons, flags = score_row(row, CFG)
    # Only employee + location + industry should fire; hiring keywords should not
    assert score == 20 + 15 + 15, f"expected 50, got {score}"
    assert not any("hiring" in r for r in reasons), f"hiring fired unexpectedly: {reasons}"
    print("PASS test_keyword_word_boundary")


def test_ranking_order():
    """Higher-scoring rows come first; ties break by company name."""
    rows = [
        {"company": "Zulu",  "employees": "50", "location": "London", "industry": "SaaS",
         "hiring_roles": "sales", "notes": ""},
        {"company": "Alpha", "employees": "50", "location": "London", "industry": "SaaS",
         "hiring_roles": "sales", "notes": ""},
        {"company": "Bravo", "employees": "9",  "location": "Tokyo",  "industry": "Mining",
         "hiring_roles": "operations", "notes": ""},
    ]
    scored = []
    for row in rows:
        s, _, _ = score_row(row, CFG)
        scored.append((row["company"], s))

    scored.sort(key=lambda x: (-x[1], x[0]))
    names = [c for c, _ in scored]

    # Bravo scores 0, Alpha and Zulu tie — Alpha sorts before Zulu
    assert names == ["Alpha", "Zulu", "Bravo"], f"unexpected order: {names}"
    print("PASS test_ranking_order")


def test_build_reason_includes_flags():
    """build_reason appends a data-missing note when flags are present."""
    reason = build_reason(["London", "SaaS"], ["employees missing"])
    assert "data missing" in reason, f"flag not in reason: {reason}"
    assert "employees missing" in reason
    print("PASS test_build_reason_includes_flags")


if __name__ == "__main__":
    test_full_match()
    test_no_match()
    test_missing_employees_flagged()
    test_employees_not_a_number()
    test_multiword_keyword_match()
    test_penalty_subtracts_once()
    test_keyword_word_boundary()
    test_ranking_order()
    test_build_reason_includes_flags()
    print("\nAll tests passed.")
