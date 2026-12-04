"""
prospect_shortlist.py

Read a CSV of companies and a JSON config, score every row against
the rules in the config, and write a ranked shortlist CSV.

Usage:
  py prospect_shortlist.py
  py prospect_shortlist.py --input my_list.csv --config my_config.json --output out.csv
  py prospect_shortlist.py --ai        # rewrite reasons via Anthropic API if key is set
"""

import argparse
import csv
import json
import os
import re
import urllib.request

DEFAULT_INPUT  = "companies.csv"
DEFAULT_CONFIG = "config.json"
DEFAULT_OUTPUT = "shortlist.csv"


def load_config(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _matches(keyword, text):
    """Word-boundary match so 'account' does not fire on 'accountant'."""
    return bool(re.search(r'\b' + re.escape(keyword) + r'\b', text))


def score_row(row, cfg):
    """
    Return (score, reasons, flags) for one company row.
    reasons: plain-text descriptions of rules that fired.
    flags:   notes about missing or unparseable fields.
    """
    score   = 0
    reasons = []
    flags   = []

    # --- employee range ---
    emp_raw = row.get("employees", "").strip()
    if emp_raw:
        try:
            emp = int(emp_raw)
            lo  = cfg.get("employee_min", 0)
            hi  = cfg.get("employee_max", 999_999)
            w   = cfg.get("employee_weight", 0)
            if lo <= emp <= hi:
                score += w
                reasons.append(f"{emp} employees (target {lo}-{hi})")
        except ValueError:
            flags.append("employees not a number")
    else:
        flags.append("employees missing")

    # --- location ---
    loc     = row.get("location", "").strip()
    targets = [v.lower() for v in cfg.get("locations", [])]
    w       = cfg.get("location_weight", 0)
    if loc:
        if loc.lower() in targets:
            score += w
            reasons.append(loc)
    else:
        flags.append("location missing")

    # --- industry ---
    ind     = row.get("industry", "").strip()
    targets = [v.lower() for v in cfg.get("industries", [])]
    w       = cfg.get("industry_weight", 0)
    if ind:
        if ind.lower() in targets:
            score += w
            reasons.append(ind)
    else:
        flags.append("industry missing")

    # --- hiring role keywords ---
    hiring = row.get("hiring_roles", "").strip().lower()
    kws    = [k.lower() for k in cfg.get("hiring_keywords", [])]
    w      = cfg.get("hiring_weight", 0)
    if hiring:
        matched = [k for k in kws if _matches(k, hiring)]
        if matched:
            score += w
            reasons.append("hiring: " + ", ".join(matched))
    else:
        flags.append("hiring_roles missing")

    # --- notes keywords ---
    notes   = row.get("notes", "").strip().lower()
    kws     = [k.lower() for k in cfg.get("note_keywords", [])]
    w       = cfg.get("note_weight", 0)
    if notes:
        matched = [k for k in kws if _matches(k, notes)]
        if matched:
            score += w
            reasons.append("notes: " + ", ".join(matched))

    # --- penalty keywords (subtract points once if any match) ---
    all_text    = (hiring + " " + notes).lower()
    pen_kws     = [k.lower() for k in cfg.get("penalty_keywords", [])]
    pen_w       = cfg.get("penalty_weight", 0)
    matched_pen = [kw for kw in pen_kws if _matches(kw, all_text)]
    if matched_pen:
        score -= pen_w
        reasons.append("flag: " + ", ".join(matched_pen) + f" (-{pen_w})")

    return score, reasons, flags


def build_reason(reasons, flags):
    parts = reasons[:]
    if flags:
        parts.append("data missing: " + ", ".join(flags))
    return "; ".join(parts) if parts else "no rules matched"


def rewrite_reason_ai(company, reason):
    """
    Optional: call Anthropic API to rewrite the reason as one sentence.
    Returns the original reason unchanged if the API call fails or the key is not set.
    Only the company name and the rules-based reason are sent — no personal data.
    """
    key = os.environ.get("ANTHROPIC_API_KEY", "")
    if not key:
        return reason

    prompt = (
        f"Rewrite this prospect shortlist reason for {company} as one plain sentence "
        f"(no jargon, no made-up facts, keep it brief): {reason}"
    )
    body = json.dumps({
        "model": "claude-haiku-4-5",
        "max_tokens": 120,
        "messages": [{"role": "user", "content": prompt}],
    }).encode()

    req = urllib.request.Request(
        "https://api.anthropic.com/v1/messages",
        data=body,
        headers={
            "x-api-key":           key,
            "anthropic-version":   "2023-06-01",
            "content-type":        "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read())
            return data["content"][0]["text"].strip()
    except Exception:
        return reason  # fall back silently


def main():
    parser = argparse.ArgumentParser(description="Score and rank prospect companies.")
    parser.add_argument("--input",  default=DEFAULT_INPUT,  help="Input CSV path")
    parser.add_argument("--config", default=DEFAULT_CONFIG, help="Config JSON path")
    parser.add_argument("--output", default=DEFAULT_OUTPUT, help="Output CSV path")
    parser.add_argument("--ai",     action="store_true",
                        help="Rewrite reasons via Anthropic API (needs ANTHROPIC_API_KEY)")
    args = parser.parse_args()

    if args.ai and not os.environ.get("ANTHROPIC_API_KEY"):
        print("Warning: --ai passed but ANTHROPIC_API_KEY is not set; using rules-based reasons.")

    cfg = load_config(args.config)

    rows = []
    with open(args.input, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            score, reasons, flags = score_row(row, cfg)
            reason = build_reason(reasons, flags)
            if args.ai:
                reason = rewrite_reason_ai(row.get("company", ""), reason)
            rows.append({
                "company":      row.get("company", "").strip(),
                "score":        score,
                "reason":       reason,
                "employees":    row.get("employees", ""),
                "location":     row.get("location", ""),
                "industry":     row.get("industry", ""),
                "hiring_roles": row.get("hiring_roles", ""),
                "notes":        row.get("notes", ""),
            })

    # Sort: highest score first; ties broken by company name (stable, alphabetical)
    rows.sort(key=lambda r: (-r["score"], r["company"]))
    for i, r in enumerate(rows, 1):
        r["rank"] = i

    fieldnames = [
        "rank", "company", "score", "reason",
        "employees", "location", "industry", "hiring_roles", "notes",
    ]
    # utf-8-sig adds the BOM Excel on Windows needs to open the file without garbled text
    with open(args.output, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    print(f"Scored {len(rows)} companies → {args.output}")
    for r in rows[:5]:
        print(f"  {r['rank']}. {r['company']} (score {r['score']}): {r['reason']}")


if __name__ == "__main__":
    main()
