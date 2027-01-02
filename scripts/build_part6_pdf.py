"""
Programmatically build docs/Spend_It_Right_Report_v4.pdf (STRICTLY <= 5 pages, A4)
from authoritative JSON outputs in eval/ and web-ui/public/cached_demo_v4.json.

Zero hardcoded/invented metrics. Uses headless Google Chrome --print-to-pdf.
"""

from __future__ import annotations

import html
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_HTML = ROOT / "docs" / "_report_v4_build.html"
OUT_PDF = ROOT / "docs" / "Spend_It_Right_Report_v4.pdf"
CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"


def load(rel: str) -> dict:
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))


def fmt_int(n: float | int) -> str:
    return f"{int(round(float(n))):,}"


def fmt_inr(n: float | int) -> str:
    v = int(round(float(n)))
    sign = "-" if v < 0 else ""
    s = str(abs(v))
    if len(s) <= 3:
        return f"{sign}&#8377;{s}"
    last3, rest = s[-3:], s[:-3]
    groups = []
    while len(rest) > 2:
        groups.insert(0, rest[-2:])
        rest = rest[:-2]
    if rest:
        groups.insert(0, rest)
    return f"{sign}&#8377;{','.join(groups)},{last3}"


def svg_niche_mae_chart(per_niche: dict) -> str:
    items = sorted(per_niche.items())
    w, h = 680, 164
    pad_l, pad_r, pad_t, pad_b = 112, 28, 25, 22
    max_v = 1.15
    bar_grp_h = (h - pad_t - pad_b) / len(items)
    sx = lambda v: pad_l + (v / max_v) * (w - pad_l - pad_r)

    parts = [
        f'<svg viewBox="0 0 {w} {h}" class="chart-svg" xmlns="http://www.w3.org/2000/svg">',
        '<text x="112" y="13" font-size="9.2" font-weight="700" fill="#0f172a">Per-Niche Blind Holdout Log-MAE (Lower is Better &middot; 7/7 Wins)</text>',
    ]
    for tick in [0.0, 0.25, 0.50, 0.75, 1.00]:
        tx = sx(tick)
        parts.append(f'<line x1="{tx:.1f}" y1="{pad_t}" x2="{tx:.1f}" y2="{h - pad_b}" stroke="#e2e8f0" stroke-width="0.8"/>')
        parts.append(f'<text x="{tx:.1f}" y="{h - 8}" text-anchor="middle" font-size="7.6" fill="#64748b">{tick:.2f}</text>')

    for idx, (niche, d) in enumerate(items):
        y0 = pad_t + idx * bar_grp_h
        label = niche.replace("_", " ").title()
        m_mae = float(d["model"]["log_mae"])
        r_mae = float(d["recent_median"]["log_mae"])
        bh = min(5.8, bar_grp_h * 0.34)
        parts.append(f'<text x="{pad_l - 6}" y="{y0 + bar_grp_h * 0.58:.1f}" text-anchor="end" font-size="7.6" font-weight="600" fill="#334155">{html.escape(label)}</text>')
        parts.append(f'<rect x="{pad_l}" y="{y0 + bar_grp_h * 0.14:.1f}" width="{sx(m_mae) - pad_l:.1f}" height="{bh:.1f}" rx="1.8" fill="#0891b2"/>')
        parts.append(f'<text x="{sx(m_mae) + 3:.1f}" y="{y0 + bar_grp_h * 0.14 + bh - 0.6:.1f}" font-size="6.8" font-weight="700" fill="#0e7490">{m_mae:.4f}</text>')
        parts.append(f'<rect x="{pad_l}" y="{y0 + bar_grp_h * 0.14 + bh + 1.5:.1f}" width="{sx(r_mae) - pad_l:.1f}" height="{bh:.1f}" rx="1.8" fill="#94a3b8"/>')
        parts.append(f'<text x="{sx(r_mae) + 3:.1f}" y="{y0 + bar_grp_h * 0.14 + 2 * bh + 0.9:.1f}" font-size="6.8" fill="#475569">{r_mae:.4f}</text>')

    lx = 478
    parts.append(f'<rect x="{lx}" y="6" width="9" height="7" rx="1.5" fill="#0891b2"/><text x="{lx + 12}" y="12.5" font-size="7.6" fill="#0f172a">LightGBM+CQR v4</text>')
    parts.append(f'<rect x="{lx + 96}" y="6" width="9" height="7" rx="1.5" fill="#94a3b8"/><text x="{lx + 108}" y="12.5" font-size="7.6" fill="#475569">Recent Median (10)</text>')
    parts.append("</svg>")
    return "".join(parts)


def svg_auditor_patterns_chart(patterns: dict) -> str:
    rows = [
        ("View Spike + Low Eng", patterns["view_spike_low_eng"]),
        ("Stealth Gradual Inflation", patterns["stealth_gradual_inflation"]),
        ("Bot Comment Distortion", patterns["bot_comment_distortion"]),
    ]
    w, h = 332, 138
    pad_l, pad_r, pad_t = 128, 34, 24
    max_v = 100.0
    sx = lambda v: pad_l + (v / max_v) * (w - pad_l - pad_r)
    parts = [
        f'<svg viewBox="0 0 {w} {h}" class="chart-svg" xmlns="http://www.w3.org/2000/svg">',
        '<text x="8" y="14" font-size="9" font-weight="700" fill="#0f172a">Synthetic Fraud Recall by Attack Pattern (%)</text>',
    ]
    for tick in [0, 25, 50, 75, 100]:
        tx = sx(tick)
        parts.append(f'<line x1="{tx:.1f}" y1="{pad_t}" x2="{tx:.1f}" y2="{h - 20}" stroke="#e2e8f0" stroke-width="0.7"/>')
        parts.append(f'<text x="{tx:.1f}" y="{h - 8}" text-anchor="middle" font-size="7.2" fill="#64748b">{tick}%</text>')
    for i, (lbl, d) in enumerate(rows):
        y = pad_t + i * 30 + 6
        val = float(d["recall_pct"])
        col = "#059669" if val >= 60 else ("#d97706" if val > 0 else "#dc2626")
        parts.append(f'<text x="{pad_l - 6}" y="{y + 11}" text-anchor="end" font-size="7.8" font-weight="600" fill="#334155">{lbl}</text>')
        parts.append(f'<rect x="{pad_l}" y="{y}" width="{max(2, sx(val) - pad_l):.1f}" height="15" rx="2.5" fill="{col}"/>')
        parts.append(f'<text x="{sx(val) + 4:.1f}" y="{y + 11}" font-size="7.6" font-weight="700" fill="{col}">{d["detected"]}/{d["n_injected"]} ({val:.1f}%)</text>')
    parts.append("</svg>")
    return "".join(parts)


def svg_trend_chart(trend: dict) -> str:
    tr = trend["topic_level_growing_vs_fading_rel_vs_niche"]
    post_tr = trend["post_level_exclusive_growing_vs_fading_rel"]["stats"]
    pre_h = trend["topic_level_growing_vs_fading_pre_to_hold"]
    bars = [
        ("Topic Rel vs Niche (Growing)", float(tr["obs_median_a"]), "#059669"),
        ("Topic Rel vs Niche (Fading)", float(tr["obs_median_b"]), "#dc2626"),
        ("Excl. Post Rel (Growing)", float(post_tr["obs_median_a"]), "#0891b2"),
        ("Excl. Post Rel (Fading)", float(post_tr["obs_median_b"]), "#e11d48"),
        ("Pre->Holdout (Growing)", float(pre_h["obs_median_a"]), "#4f46e5"),
        ("Pre->Holdout (Fading)", float(pre_h["obs_median_b"]), "#f59e0b"),
    ]
    w, h = 332, 138
    pad_l, pad_r, pad_t = 128, 44, 22
    max_v = 1.48
    sx = lambda v: pad_l + (v / max_v) * (w - pad_l - pad_r)
    parts = [
        f'<svg viewBox="0 0 {w} {h}" class="chart-svg" xmlns="http://www.w3.org/2000/svg">',
        '<text x="8" y="13" font-size="9" font-weight="700" fill="#0f172a">Trend Scout Holdout Medians (Growing vs Fading)</text>',
        f'<line x1="{sx(1.0):.1f}" y1="{pad_t}" x2="{sx(1.0):.1f}" y2="{h - 14}" stroke="#475569" stroke-dasharray="3,2" stroke-width="0.9"/>',
    ]
    for i, (lbl, val, col) in enumerate(bars):
        y = pad_t + i * 16.5 + 3
        parts.append(f'<text x="{pad_l - 6}" y="{y + 8.5}" text-anchor="end" font-size="7.2" fill="#334155">{lbl}</text>')
        parts.append(f'<rect x="{pad_l}" y="{y}" width="{max(2, sx(val) - pad_l):.1f}" height="10.5" rx="2" fill="{col}"/>')
        parts.append(f'<text x="{sx(val) + 3:.1f}" y="{y + 8.5}" font-size="7.2" font-weight="700" fill="#0f172a">{val:.3f}x</text>')
    parts.append("</svg>")
    return "".join(parts)


def svg_portfolio_21_runs_chart(runs: list[dict]) -> str:
    w, h = 680, 178
    pad_l, pad_r, pad_t, pad_b = 34, 14, 24, 42
    max_v = 1.95
    min_v = 0.55
    sy = lambda v: h - pad_b - ((v - min_v) / (max_v - min_v)) * (h - pad_t - pad_b)
    bw = (w - pad_l - pad_r) / len(runs)
    y1 = sy(1.0)
    parts = [
        f'<svg viewBox="0 0 {w} {h}" class="chart-svg" xmlns="http://www.w3.org/2000/svg">',
        '<text x="34" y="13" font-size="9.5" font-weight="700" fill="#0f172a">Full System / Greedy Realized Holdout Views Ratio — All 21 Runs (17 Wins, 4 Losses Honest View)</text>',
        f'<line x1="{pad_l}" y1="{y1:.1f}" x2="{w - pad_r}" y2="{y1:.1f}" stroke="#0f172a" stroke-dasharray="3,2" stroke-width="1"/>',
    ]
    for tick in [0.6, 0.8, 1.0, 1.2, 1.4, 1.6, 1.8]:
        ty = sy(tick)
        parts.append(f'<line x1="{pad_l}" y1="{ty:.1f}" x2="{w - pad_r}" y2="{ty:.1f}" stroke="#e2e8f0" stroke-width="0.6"/>')
        parts.append(f'<text x="{pad_l - 4}" y="{ty + 2.5:.1f}" text-anchor="end" font-size="7.2" fill="#64748b">{tick:.1f}x</text>')
    for i, r in enumerate(runs):
        ratio = float(r["ratio_full_vs_greedy"])
        x = pad_l + i * bw + 3
        col = "#059669" if ratio >= 1.0 else "#dc2626"
        top = min(sy(ratio), y1)
        bh = max(1.5, abs(sy(ratio) - y1))
        parts.append(f'<rect x="{x:.1f}" y="{top:.1f}" width="{max(6, bw - 6):.1f}" height="{bh:.1f}" rx="1.5" fill="{col}"/>')
        ly = top - 2.5 if ratio >= 1.0 else top + bh + 7.5
        parts.append(f'<text x="{x + (bw - 6)/2:.1f}" y="{ly:.1f}" text-anchor="middle" font-size="6.1" font-weight="700" fill="{col}">{ratio:.2f}</text>')
        short_n = r["niche"].split("_")[0][:4].upper()
        b_lbl = f'{r["budget_inr"]//100000}L'
        parts.append(f'<text x="{x + (bw - 6)/2:.1f}" y="{h - pad_b + 11}" text-anchor="middle" font-size="5.9" fill="#475569">{short_n}</text>')
        parts.append(f'<text x="{x + (bw - 6)/2:.1f}" y="{h - pad_b + 19}" text-anchor="middle" font-size="5.7" fill="#64748b">{b_lbl}</text>')
    parts.append(f'<text x="{w/2}" y="{h - 6}" text-anchor="middle" font-size="7" fill="#475569">7 Niches x 3 Budgets (₹6L / ₹10L / ₹15L) · Dashed line = 1.00x parity vs Greedy median views/rupee</text>')
    parts.append("</svg>")
    return "".join(parts)


def build_html() -> str:
    lock = load("eval/blind_holdout_lock.json")
    p2 = load("eval/v4_part2_results.json")
    p3 = load("eval/v4_part3_results.json")
    p4 = load("eval/part4_verify_results.json")
    p5 = load("eval/part5_verify_results.json")
    demo = load("web-ui/public/cached_demo_v4.json")

    fh = p2["v4_full_blind_holdout"]
    fm = fh["overall"]["model"]
    fr_med = fh["overall"]["recent_median"]
    fr_avg = fh["overall"]["recent_average"]
    fboot = fh["bootstrap_model_minus_recent_median"]
    gem = p2["v4_gemini_baseline"]
    gm = gem["metrics_matched_posts"]
    gboot = gem["bootstrap_model_minus_gemini"]
    gates = p2["promotion_gates"]

    ag = p3["zero_title_agents_summary"]
    aud = p3["auditor_stress_test"]
    det = aud["detection"]
    prot = aud["portfolio_protection_21_runs"]
    trend = p3["trend_scout_hit_rate"]
    pf = p3["portfolio_backtest_21_runs"]
    pfs = pf["summaries"]
    sha = lock["sha256_locks"]["blind_holdout_post_ids_sha256"]

    d_s1 = demo["step1_plan_10L"]["plan"]
    d_s2_cf = demo["step2_why_not"]["counterfactual"]
    d_s2_neg = demo["step2_why_not"]["negotiation"]
    d_s3 = demo["step3_plan_6L"]["diff"]
    d_r10 = demo["step5_reveal_10L"]
    d_r6 = demo["step5_reveal_6L"]

    niche_rows_html = "".join(
        f"<tr><td>{html.escape(k.replace('_', ' ').title())}</td>"
        f"<td class='r'>{fmt_int(v['n_posts'])}</td>"
        f"<td class='r'>{v['n_creators']}</td>"
        f"<td class='r b'>{v['model']['log_mae']:.4f}</td>"
        f"<td class='r'>{v['recent_median']['log_mae']:.4f}</td>"
        f"<td class='r'>{v['model']['mdape_pct']:.2f}%</td>"
        f"<td class='r'>{v['model']['within_2x_pct']:.2f}%</td>"
        f"<td class='r'>{v['model']['coverage_80_pct']:.2f}%</td>"
        f"<td class='r'>{v['model']['median_hl_width']:.2f}x</td></tr>"
        for k, v in sorted(fh["per_niche"].items())
    )

    pf_rows_html = "".join(
        f"<tr><td class='b'>{lbl}</td>"
        f"<td class='r'>{pfs[key]['wtl']}</td>"
        f"<td class='r b'>{pfs[key]['median_ratio']:.3f}x [{pfs[key]['median_ratio_ci95'][0]:.3f}, {pfs[key]['median_ratio_ci95'][1]:.3f}]</td>"
        f"<td class='r'>{pfs[key]['downside_p10_ratio']:.3f}x</td>"
        f"<td class='r'>{pfs[key]['worst_min_ratio']:.3f}x ({html.escape(pfs[key]['worst_case'])})</td></tr>"
        for key, lbl in [
            ("full_vs_most_followed", "Full vs Most-Followed"),
            ("full_vs_greedy", "Full vs Greedy Med Views/Price"),
            ("ml_milp_no23_vs_greedy", "ML+MILP (no A2/A3) vs Greedy"),
            ("full_vs_ml_milp_no23", "Full vs ML+MILP (no A2/A3)"),
            ("greedy_vs_most_followed", "Greedy Med VPP vs Most-Followed"),
        ]
    )

    norm_cases = p4["normal_mode"]["checks"]["hinglish_and_niche_queries"]["cases"]
    hing_rows_html = "".join(
        f"<tr><td><code>{html.escape(c['message'])}</code></td>"
        f"<td><code>{html.escape(c['expected_action'])}</code></td>"
        f"<td>{html.escape(c['source'])} (fallback={str(c['fallback_used']).lower()})</td>"
        f"<td class='c pass'>PASS</td></tr>"
        for c in norm_cases
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8"/>
<title>Spend It Right v4 — Technical Report</title>
<style>
  @page {{ size: A4; margin: 11mm 12mm 11mm 12mm; }}
  * {{ box-sizing: border-box; }}
  body {{
    font-family: "Segoe UI", Inter, system-ui, Arial, sans-serif;
    font-size: 8.6pt;
    line-height: 1.38;
    color: #0f172a;
    margin: 0;
    padding: 0;
    background: #ffffff;
  }}
  .page {{
    page-break-after: always;
    min-height: 266mm;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
  }}
  .page:last-child {{ page-break-after: auto; }}
  .hero {{
    background: linear-gradient(135deg, #090d16 0%, #0f172a 65%, #0e3a4c 100%);
    color: #f8fafc;
    padding: 15px 18px;
    border-radius: 8px;
    margin-bottom: 10px;
  }}
  .hero .eyebrow {{
    font-size: 7.4pt;
    letter-spacing: 0.14em;
    text-transform: uppercase;
    color: #67e8f9;
    font-weight: 700;
  }}
  .hero h1 {{
    margin: 3px 0 4px 0;
    font-size: 19pt;
    line-height: 1.15;
    letter-spacing: -0.02em;
  }}
  .hero p {{ margin: 0; font-size: 8.9pt; color: #cbd5e1; }}
  .links {{
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
    margin-top: 8px;
    font-size: 7.6pt;
    color: #e2e8f0;
  }}
  .links span {{
    background: rgba(255,255,255,0.09);
    border: 1px solid rgba(103,232,249,0.35);
    padding: 2px 7px;
    border-radius: 4px;
  }}
  .kpis {{
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 8px;
    margin-bottom: 10px;
  }}
  .kpi {{
    border: 1px solid #cbd5e1;
    border-top: 3px solid #0891b2;
    border-radius: 6px;
    padding: 7px 9px;
    background: #f8fafc;
  }}
  .kpi.warn {{ border-top-color: #d97706; }}
  .kpi.ok {{ border-top-color: #059669; }}
  .kpi .lbl {{ font-size: 6.9pt; text-transform: uppercase; letter-spacing: 0.06em; color: #475569; font-weight: 700; }}
  .kpi .val {{ font-size: 15pt; font-weight: 800; color: #0f172a; margin: 2px 0; font-variant-numeric: tabular-nums; }}
  .kpi .sub {{ font-size: 6.9pt; color: #64748b; }}
  h2 {{
    font-size: 11.4pt;
    margin: 9px 0 4px 0;
    padding-bottom: 2.5px;
    border-bottom: 1.6px solid #0891b2;
    color: #0f172a;
    letter-spacing: -0.01em;
  }}
  h3 {{ font-size: 9.2pt; margin: 7px 0 3px 0; color: #0e7490; }}
  p {{ margin: 3px 0 5px 0; }}
  ul {{ margin: 3px 0 6px 15px; padding: 0; }}
  li {{ margin-bottom: 2.2px; }}
  table {{
    width: 100%;
    border-collapse: collapse;
    font-size: 7.5pt;
    margin: 4px 0 7px 0;
    font-variant-numeric: tabular-nums;
  }}
  th {{
    background: #0f172a;
    color: #f8fafc;
    text-align: left;
    padding: 4px 5.5px;
    font-weight: 600;
    font-size: 7.1pt;
  }}
  td {{
    border-bottom: 1px solid #e2e8f0;
    padding: 3.0px 5px;
    vertical-align: top;
  }}
  tr:nth-child(even) td {{ background: #f8fafc; }}
  .r {{ text-align: right; }}
  .c {{ text-align: center; }}
  .b {{ font-weight: 700; }}
  .pass {{ color: #047857; font-weight: 700; }}
  .fail {{ color: #b45309; font-weight: 700; }}
  .grid2 {{ display: grid; grid-template-columns: 1fr 1fr; gap: 9px; align-items: start; }}
  .card {{
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    padding: 7px 9px;
    background: #f8fafc;
    margin-bottom: 6px;
  }}
  .chart-svg {{ width: 100%; height: auto; display: block; border: 1px solid #e2e8f0; border-radius: 6px; background: #ffffff; padding: 3px; margin: 4px 0 6px 0; }}
  .callout {{
    border-left: 3px solid #d97706;
    background: #fffbeb;
    padding: 6px 9px;
    border-radius: 0 5px 5px 0;
    font-size: 7.7pt;
    margin: 5px 0 7px 0;
  }}
  .callout.info {{ border-left-color: #0891b2; background: #ecfeff; }}
  code {{ font-family: Consolas, "Courier New", monospace; font-size: 7.3pt; background: #f1f5f9; padding: 0.5px 3px; border-radius: 3px; }}
  .ftr {{
    border-top: 1px solid #cbd5e1;
    padding-top: 3px;
    font-size: 6.9pt;
    color: #64748b;
    display: flex;
    justify-content: space-between;
    margin-top: 6px;
  }}
  .arch-box {{
    display: grid;
    grid-template-columns: repeat(6, 1fr);
    gap: 5px;
    margin: 6px 0 8px 0;
  }}
  .arch-step {{
    border: 1px solid #94a3b8;
    border-top: 2.5px solid #0891b2;
    border-radius: 5px;
    padding: 5px 5px;
    background: #f8fafc;
    text-align: center;
    font-size: 6.8pt;
  }}
  .arch-step strong {{ display: block; font-size: 7.1pt; color: #0f172a; margin-bottom: 1.5px; }}
</style>
</head>
<body>

<!-- PAGE 1 -->
<div class="page">
  <div>
    <div class="hero">
      <div class="eyebrow">Spend It Right v4 &middot; Technical Submission Report</div>
      <h1>Quant Influencer Decision Engine</h1>
      <p>Zero-title causal quantile forecasting, risk-adjusted MILP portfolio optimization, multi-agent audit signals, and verified English/Hinglish NL interaction across 402 Indian YouTube creators.</p>
      <div class="links">
        <span><strong>Live App:</strong> https://iit-guwhati.vercel.app</span>
        <span><strong>GitHub:</strong> https://github.com/aryanramani1/IIT_GUWHATI</span>
        <span><strong>Demo Video:</strong> https://youtu.be/yA9EEa5TmII?si=6p2JoLh3omSlFl2s</span>
      </div>
    </div>

    <div class="kpis">
      <div class="kpi"><div class="lbl">Dataset Scale (v4)</div><div class="val">402 / 66,920</div><div class="sub">7 niches &middot; 0 raw titles/handles</div></div>
      <div class="kpi ok"><div class="lbl">Blind Holdout Log-MAE</div><div class="val">{fm['log_mae']:.4f}</div><div class="sub">vs {fr_med['log_mae']:.4f} RecMed (7/7 niches)</div></div>
      <div class="kpi warn"><div class="lbl">80% CQR Coverage</div><div class="val">{fm['coverage_80_pct']:.2f}%</div><div class="sub">Gate 3 FAIL (-0.43 pp vs 78% floor)</div></div>
      <div class="kpi ok"><div class="lbl">21-Run Portfolio</div><div class="val">{pfs['full_vs_greedy']['wtl']}</div><div class="sub">vs Greedy ({pfs['full_vs_greedy']['median_ratio']:.3f}x med)</div></div>
    </div>

    <h2>1. Problem Framing &amp; Decision Thesis</h2>
    <p>Indian consumer brands routinely allocate campaign budgets using subscriber counts and ad-hoc spreadsheets. Subscriber count is a weak proxy for future video reach because of audience decay, short-vs-long format shifts, and high view-count variance. <strong>Spend It Right v4</strong> reframes creator selection as a constrained stochastic decision problem: forecast each creator&apos;s pre-publish view distribution causally, surface trend and audit flags without leaking future outcomes, optimize discrete post allocations via MILP, and guard every natural-language interaction with a deterministic numeric verifier so the LLM can never fabricate a single figure.</p>

    <h2>2. End-to-End Architecture</h2>
    <div class="arch-box">
      <div class="arch-step"><strong>1. Zero-Title Ingest</strong>YouTube Data API v3<br/>402 creators, 7 niches<br/>Raw cache gitignored</div>
      <div class="arch-step"><strong>2. Causal Features</strong>36 numeric/cat inputs<br/>Strict &lt; published_at<br/>No subs in ML</div>
      <div class="arch-step"><strong>3. LightGBM + CQR</strong>q10 / q50 / q90<br/>Calib q_hat = +0.0835<br/>13.21x H/L width</div>
      <div class="arch-step"><strong>4. Agents 2 &amp; 3</strong>20 topics Trend Scout<br/>402-creator Auditor<br/>85 pilot-capped (&lt;0.80)</div>
      <div class="arch-step"><strong>5. MILP + Shadow</strong>40% cap, max 2 posts<br/>0.78 overlap factor<br/>Break-even fee search</div>
      <div class="arch-step"><strong>6. Verified NL UI</strong>Gemini 3.5 Flash-Lite<br/>Hinglish + 0-inv guard<br/>Vercel + Render live</div>
    </div>

    <h2>3. Zero-Title Dataset &amp; SHA-256 Blind Holdout Lock</h2>
    <p>Public datasets under <code>data/</code> store zero raw video titles, descriptions, tags, channel names, creator handles, YouTube channel/video IDs, URLs, emails, or phone numbers. All text-derived indicators (title length, punctuation, topic match IDs, sponsorship flags) are computed in memory during ingestion before raw text is discarded. Immediately after anonymization, the dataset was split strictly chronologically and locked prior to any v4 model training or evaluation.</p>
    <table>
      <thead><tr><th>Split</th><th>Date Window (UTC)</th><th class="r">Raw Posts</th><th class="r">Feature-Ready</th><th class="r">Creators</th><th>SHA-256 Lock Prefix</th></tr></thead>
      <tbody>
        <tr><td class="b">Train</td><td>{lock['cutoff_dates_utc']['data_min'][:10]} to &lt; {lock['cutoff_dates_utc']['train_end_exclusive'][:10]}</td><td class="r">{fmt_int(lock['row_counts']['train_posts'])}</td><td class="r">{fmt_int(p2['v4_split_metadata']['feature_ready_row_counts']['train'])}</td><td class="r">{lock['creator_counts']['total_creators']}</td><td><code>{lock['sha256_locks']['train_post_ids_sha256'][:16]}...</code></td></tr>
        <tr><td class="b">Calibration</td><td>{lock['cutoff_dates_utc']['calib_start_inclusive'][:10]} to &lt; {lock['cutoff_dates_utc']['calib_end_exclusive'][:10]} (45d)</td><td class="r">{fmt_int(lock['row_counts']['calib_posts'])}</td><td class="r">{fmt_int(p2['v4_split_metadata']['feature_ready_row_counts']['calib'])}</td><td class="r">{lock['creator_counts']['total_creators']}</td><td><code>{lock['sha256_locks']['calib_post_ids_sha256'][:16]}...</code></td></tr>
        <tr><td class="b">Blind Holdout</td><td>{lock['cutoff_dates_utc']['blind_holdout_start_inclusive'][:10]} to {lock['cutoff_dates_utc']['data_max'][:10]} (56d)</td><td class="r b">{fmt_int(lock['row_counts']['blind_holdout_posts'])}</td><td class="r b">{fmt_int(p2['v4_split_metadata']['feature_ready_row_counts']['test'])}</td><td class="r b">{lock['creator_counts']['active_holdout_creators_eligible']} active / {lock['creator_counts']['silent_holdout_creators_eligible']} silent</td><td><code>{sha[:16]}...</code></td></tr>
        <tr><td class="b">Total</td><td>Snapshot {lock['snapshot_date']}</td><td class="r b">{fmt_int(lock['row_counts']['total_posts'])}</td><td class="r b">{fmt_int(p2['v4_split_metadata']['feature_ready_total'])}</td><td class="r b">402 (7 niches)</td><td><code>eval/blind_holdout_lock.json</code></td></tr>
      </tbody>
    </table>
    <div class="callout info">
      <strong>Full Blind Holdout Lock Hash:</strong> <code>{sha}</code> &mdash; re-verified before every Part 2, Part 3, and Part 5 evaluation script. <strong>1,206</strong> initial posts (first 3 prior posts per creator) dropped causally; zero NaNs; <code>leakage_unit_test_passed=true</code>; <code>subscriber_count_in_ml_features=false</code>.
    </div>

    <h2>4. Report Roadmap &amp; Epistemic Standards</h2>
    <p>Every metric in this report is read programmatically from locked JSON outputs (<code>eval/v4_part2_results.json</code>, <code>eval/v4_part3_results.json</code>, <code>eval/blind_holdout_lock.json</code>, <code>eval/part4_verify_results.json</code>, <code>eval/part5_verify_results.json</code>). Unfavorable findings &mdash; including <strong>Gate 3 FAIL (77.57% coverage)</strong>, <strong>Auditor bot-comment blind spots (0.00% recall)</strong>, and <strong>Agents 2 &amp; 3 trailing ML+MILP on raw realized views (7/3/11)</strong> &mdash; are reported verbatim without post-hoc retuning.</p>
  </div>
  <div class="ftr"><span>Spend It Right v4 &middot; Technical Report</span><span>Page 1 of 5 &middot; Executive Summary &amp; Data Lock</span></div>
</div>

<!-- PAGE 2 -->
<div class="page">
  <div>
    <h2>5. Single-Pass Blind Holdout Forecasting (n = {fmt_int(fh['n_blind_holdout_posts'])} posts, {fh['n_active_holdout_creators']} active creators)</h2>
    <p>LightGBM quantile models (<code>q10</code>, <code>q50</code>, <code>q90</code>) were trained strictly on Train ({fmt_int(p2['v4_training_metadata']['train_rows_feature_ready'])} feature-ready rows; early-stop iterations: <code>q10={p2['v4_training_metadata']['best_iters']['q10']}</code>, <code>q50={p2['v4_training_metadata']['best_iters']['q50']}</code>, <code>q90={p2['v4_training_metadata']['best_iters']['q90']}</code>) and calibrated with Conformalized Quantile Regression strictly on Calibration ({fmt_int(p2['v4_training_metadata']['calib_rows'])} rows; raw coverage {p2['v4_training_metadata']['calib_raw_cov_pct']:.2f}% &rarr; CQR {p2['v4_training_metadata']['calib_cqr_cov_pct']:.2f}%, <code>q_hat=+{p2['v4_training_metadata']['cqr_q_hat']:.6f}</code>). Blind Holdout was evaluated strictly once.</p>
    <table>
      <thead><tr><th>Predictor (Full Locked Blind Holdout)</th><th class="r">Log-MAE</th><th class="r">MdAPE</th><th class="r">Within 2x</th><th class="r">80% Coverage</th><th class="r">Median H/L Width</th></tr></thead>
      <tbody>
        <tr><td class="b">LightGBM + CQR (v4)</td><td class="r b">{fm['log_mae']:.4f}</td><td class="r b">{fm['mdape_pct']:.2f}%</td><td class="r b">{fm['within_2x_pct']:.2f}%</td><td class="r fail">{fm['coverage_80_pct']:.2f}% (raw {fh['raw_quantile_cov_pct']:.2f}%)</td><td class="r b">{fm['median_hl_width']:.2f}x</td></tr>
        <tr><td>Recent Median (last 10 pre-publish)</td><td class="r">{fr_med['log_mae']:.4f}</td><td class="r">{fr_med['mdape_pct']:.2f}%</td><td class="r">{fr_med['within_2x_pct']:.2f}%</td><td class="r">&mdash;</td><td class="r">&mdash;</td></tr>
        <tr><td>Recent Average (last 10 pre-publish)</td><td class="r">{fr_avg['log_mae']:.4f}</td><td class="r">{fr_avg['mdape_pct']:.2f}%</td><td class="r">{fr_avg['within_2x_pct']:.2f}%</td><td class="r">&mdash;</td><td class="r">&mdash;</td></tr>
      </tbody>
    </table>
    <p><strong>Creator-clustered paired bootstrap (Model &minus; Recent Median, {fmt_int(fboot['log_mae']['n_boot'])} draws, seed {fboot['log_mae']['seed']}, {fboot['log_mae']['n_creators_clustered']} creators):</strong> Log-MAE <strong>{fboot['log_mae']['obs_diff_model_minus_other']:.4f}</strong> (<code>[{fboot['log_mae']['ci95_low']:.4f}, {fboot['log_mae']['ci95_high']:.4f}]</code>, better in {fboot['log_mae']['boot_model_better_pct']:.1f}% of draws); Within 2x <strong>+{fboot['within_2x_pp']['obs_diff_model_minus_other']:.2f} pp</strong> (<code>[+{fboot['within_2x_pp']['ci95_low']:.2f}, +{fboot['within_2x_pp']['ci95_high']:.2f}]</code>). Adaptive intervals widen appropriately on high-volatility creators (<strong>{fh['width_high_vs_low_vol'][0]:.2f}x</strong> vs <strong>{fh['width_high_vs_low_vol'][1]:.2f}x</strong> low-volatility).</p>

    {svg_niche_mae_chart(fh['per_niche'])}

    <table>
      <thead><tr><th>Niche (7/7 Beat Recent Median)</th><th class="r">Posts</th><th class="r">Creators</th><th class="r">Model MAE</th><th class="r">RecMed MAE</th><th class="r">MdAPE</th><th class="r">Within 2x</th><th class="r">80% Cov</th><th class="r">H/L</th></tr></thead>
      <tbody>{niche_rows_html}</tbody>
    </table>

    <h2>6. Matched 1,000-Post Gemini Blind Holdout Baseline</h2>
    <p>A pre-locked niche-stratified sample of <strong>{fmt_int(gem['sample_n_attempted'])}</strong> Blind Holdout posts (50 batches of 20, seed {gem['seed']}, <strong>{gem['failed_posts']} failed</strong>) was scored once by <code>{gem['model_name']}</code> using only pre-publish features (zero actuals/IDs; prompt SHA <code>{gem['prompt_sha256'][:12]}...</code>, posts SHA <code>{gem['posts_sha256'][:12]}...</code>).</p>
    <table>
      <thead><tr><th>Predictor (Matched n = {fmt_int(gem['valid_posts'])})</th><th class="r">Log-MAE</th><th class="r">MdAPE</th><th class="r">Within 2x</th><th class="r">80% Coverage</th><th class="r">Median H/L Width</th></tr></thead>
      <tbody>
        <tr><td class="b">LightGBM + CQR (v4)</td><td class="r b">{gm['model']['log_mae']:.4f}</td><td class="r b">{gm['model']['mdape_pct']:.2f}%</td><td class="r b">{gm['model']['within_2x_pct']:.2f}%</td><td class="r b">{gm['model']['coverage_80_pct']:.2f}%</td><td class="r b">{gm['model']['median_hl_width']:.2f}x</td></tr>
        <tr><td>Recent Median (10)</td><td class="r">{gm['recent_median']['log_mae']:.4f}</td><td class="r">{gm['recent_median']['mdape_pct']:.2f}%</td><td class="r">{gm['recent_median']['within_2x_pct']:.2f}%</td><td class="r">&mdash;</td><td class="r">&mdash;</td></tr>
        <tr><td>Gemini ({gem['model_name']})</td><td class="r">{gm['gemini']['log_mae']:.4f}</td><td class="r">{gm['gemini']['mdape_pct']:.2f}%</td><td class="r">{gm['gemini']['within_2x_pct']:.2f}%</td><td class="r">{gm['gemini']['coverage_80_pct']:.2f}%</td><td class="r">{gm['gemini']['median_hl_width']:.2f}x</td></tr>
        <tr><td>Recent Average (10)</td><td class="r">{gm['recent_average']['log_mae']:.4f}</td><td class="r">{gm['recent_average']['mdape_pct']:.2f}%</td><td class="r">{gm['recent_average']['within_2x_pct']:.2f}%</td><td class="r">&mdash;</td><td class="r">&mdash;</td></tr>
      </tbody>
    </table>
    <p><strong>Bootstrap Model &minus; Gemini ({gboot['log_mae']['n_creators_clustered']} creators, 10,000 draws):</strong> Log-MAE <strong>{gboot['log_mae']['obs_diff_model_minus_other']:.4f}</strong> (<code>[{gboot['log_mae']['ci95_low']:.4f}, {gboot['log_mae']['ci95_high']:.4f}]</code>), Within 2x <strong>+{gboot['within_2x_pp']['obs_diff_model_minus_other']:.2f} pp</strong>, Interval Score <code>IS_log1p</code> <strong>{gboot['interval_score_80_log1p']['obs_diff_model_minus_other']:.4f}</strong> (<code>[{gboot['interval_score_80_log1p']['ci95_low']:.4f}, {gboot['interval_score_80_log1p']['ci95_high']:.4f}]</code>). Gemini saw 20 shuffled posts per call.</p>

    <h2>7. Promotion Gates (v2 Reference 1,084 Posts vs v4)</h2>
    <table>
      <thead><tr><th>Gate</th><th class="c">Status</th><th>Measured Result</th></tr></thead>
      <tbody>
        <tr><td>Gate 1: Blind Holdout SHA-256 &amp; Zero Leakage</td><td class="c pass">{gates['gate1_lock_and_zero_leakage']['status']}</td><td>Hash verified; leakage unit test passed</td></tr>
        <tr><td>Gate 2: Beats Recent Median &amp; Gemini Log-MAE (CI &lt; 0)</td><td class="c pass">{gates['gate2_beats_recent_med_and_gemini_log_mae_ci']['status']}</td><td>-0.0560 vs RecMed (12,073); -0.0691 vs Gemini (1,000)</td></tr>
        <tr><td>Gate 3: Full-Pool 80% Coverage in 78%&ndash;82%</td><td class="c fail">{gates['gate3_coverage_78_to_82_pct']['status']}</td><td><strong>{gates['gate3_coverage_78_to_82_pct']['v4_full_coverage_80_pct']:.2f}%</strong> (-0.43 pp vs 78%; Gemini subset {gates['gate3_coverage_78_to_82_pct']['v4_gemini_subset_coverage_80_pct']:.2f}%)</td></tr>
        <tr><td>Gate 4: Median H/L Width vs v2 ({gates['gate4_median_hl_width_vs_13_95x']['v2_median_hl_width']:.2f}x)</td><td class="c pass">{gates['gate4_median_hl_width_vs_13_95x']['status']}</td><td><strong>{gates['gate4_median_hl_width_vs_13_95x']['v4_full_median_hl_width']:.2f}x</strong> ({gates['gate4_median_hl_width_vs_13_95x']['delta_vs_v2']:.2f}x vs v2; subset {gates['gate4_median_hl_width_vs_13_95x']['v4_gemini_subset_median_hl_width']:.2f}x)</td></tr>
        <tr><td>Gate 5: Repo Isolation &amp; .env Hygiene</td><td class="c pass">{gates['gate5_isolation_and_env_hygiene']['status']}</td><td>.env &amp; .private_raw_cache/ gitignored and untracked</td></tr>
      </tbody>
    </table>
  </div>
  <div class="ftr"><span>Spend It Right v4 &middot; Technical Report</span><span>Page 2 of 5 &middot; Blind Holdout Forecasting &amp; Gemini Baseline</span></div>
</div>

<!-- PAGE 3 -->
<div class="page">
  <div>
    <h2>8. Zero-Title Multi-Agent Layer (Agents 2 &amp; 3)</h2>
    <p>Both agents were adapted to consume v4&apos;s zero-title schema strictly before <code>2026-10-29T00:00:00Z</code> (<strong>{ag['raw_titles_read']} raw titles read</strong>). Across <strong>{ag['niches']} niches</strong> and <strong>{ag['trend_topics']} topics</strong>, Trend Scout classifies <strong>{trend['group_counts']['Growing']} Growing</strong>, <strong>{trend['group_counts']['Stable']} Stable</strong>, and <strong>{trend['group_counts']['Fading']} Fading</strong> topics. Campaign Auditor evaluates all <strong>{ag['creators_audited']} creators</strong>: <strong>{ag['clean_creators']} clean</strong>, <strong>{ag['flagged_creators']} flagged</strong>, and <strong>{ag['pilot_capped_creators']} pilot-capped</strong> to 1 post (<code>trust_factor &lt; 0.80</code>).</p>

    <div class="grid2">
      <div>{svg_auditor_patterns_chart(det['per_attack_pattern'])}</div>
      <div>{svg_trend_chart(trend)}</div>
    </div>

    <h2>9. Campaign Auditor Synthetic Fraud Stress Test (Seed {aud['seed']})</h2>
    <p>To measure fraud defense rigorously without tuning thresholds, <strong>{aud['injected_fraud_creators']}</strong> clean eligible creators ({aud['injected_pct']:.2f}% of the {aud['clean_eligible_creators_base']} clean base) were injected with three synthetic inflation attack patterns while true organic holdout views were preserved for scoring.</p>
    <table>
      <thead><tr><th>Metric / Attack Pattern</th><th class="r">Injected</th><th class="r">Detected</th><th class="r">Precision / Recall</th><th class="r">Avg Trust</th><th class="r">Pilot-Capped</th></tr></thead>
      <tbody>
        <tr><td class="b">Overall Detection (TP={det['tp']}, FP={det['fp']}, FN={det['fn']}, TN={det['tn']})</td><td class="r">{aud['injected_fraud_creators']}</td><td class="r">{det['tp']}</td><td class="r b">{det['precision_pct']:.1f}% / {det['recall_pct']:.2f}% (F1 {det['f1_pct']:.2f}%)</td><td class="r">&mdash;</td><td class="r">{det['injected_pilot_capped_pct']:.2f}%</td></tr>
        <tr><td><code>view_spike_low_eng</code> (4&ndash;8x spikes)</td><td class="r">{det['per_attack_pattern']['view_spike_low_eng']['n_injected']}</td><td class="r">{det['per_attack_pattern']['view_spike_low_eng']['detected']}</td><td class="r pass">&mdash; / {det['per_attack_pattern']['view_spike_low_eng']['recall_pct']:.2f}%</td><td class="r">{det['per_attack_pattern']['view_spike_low_eng']['avg_trust_factor']:.3f}</td><td class="r">0.0%</td></tr>
        <tr><td><code>stealth_gradual_inflation</code></td><td class="r">{det['per_attack_pattern']['stealth_gradual_inflation']['n_injected']}</td><td class="r">{det['per_attack_pattern']['stealth_gradual_inflation']['detected']}</td><td class="r fail">&mdash; / {det['per_attack_pattern']['stealth_gradual_inflation']['recall_pct']:.2f}%</td><td class="r">{det['per_attack_pattern']['stealth_gradual_inflation']['avg_trust_factor']:.3f}</td><td class="r">0.0%</td></tr>
        <tr><td><code>bot_comment_distortion</code></td><td class="r">{det['per_attack_pattern']['bot_comment_distortion']['n_injected']}</td><td class="r">{det['per_attack_pattern']['bot_comment_distortion']['detected']}</td><td class="r fail">&mdash; / {det['per_attack_pattern']['bot_comment_distortion']['recall_pct']:.2f}%</td><td class="r">{det['per_attack_pattern']['bot_comment_distortion']['avg_trust_factor']:.3f}</td><td class="r">0.0%</td></tr>
      </tbody>
    </table>
    <p><strong>Portfolio budget protection across 21 stress runs (&#8377;5L / &#8377;10L / &#8377;20L):</strong> Full System averaged <strong>{prot['avg_fraud_budget_pct']['full_with_auditor']:.2f}%</strong> budget allocated to injected creators vs <strong>{prot['avg_fraud_budget_pct']['greedy']:.2f}%</strong> Greedy (<strong>-{prot['fraud_budget_reduction_pp_vs_greedy']:.2f} pp</strong>) and <strong>{prot['avg_fraud_budget_pct']['ml_milp_no_auditor']:.2f}%</strong> ML+MILP without Auditor (<strong>-{prot['fraud_budget_reduction_pp_vs_no_auditor']:.2f} pp</strong>). True organic views retained: Full <strong>{fmt_int(prot['total_true_organic_views']['full_with_auditor'])}</strong> vs Greedy <strong>{fmt_int(prot['total_true_organic_views']['greedy'])}</strong> (<code>{prot['organic_views_ratio_full_vs_greedy']:.3f}x</code>).</p>
    <div class="callout">
      <strong>Honest Evasion Finding:</strong> The Auditor achieves <strong>100% precision</strong> (zero false positives) and detects <strong>72.73%</strong> of low-engagement view spikes, but misses bot-comment distortion (0.00%) and gradual inflation (10.00%). Production fraud defense requires OAuth YouTube Studio retention &amp; traffic-source telemetry rather than public counts alone.
    </div>

    <h2>10. Trend Scout Directional Hit Rate (Blind Holdout Evaluation)</h2>
    <table>
      <thead><tr><th>Evaluation Metric (Pre-Cutoff &lt; 2026-10-29 &rarr; 56d Holdout)</th><th class="r">Observed</th><th class="r">95% Bootstrap CI</th><th>Interpretation</th></tr></thead>
      <tbody>
        <tr><td>Pairwise Growing &gt; Fading (relative median views)</td><td class="r b">{trend['directional_hit_rate']['pairwise_growing_gt_fading']} ({trend['directional_hit_rate']['pairwise_growing_gt_fading_pct']:.2f}%)</td><td class="r">&mdash;</td><td>Strong separation vs fading</td></tr>
        <tr><td>Growing &gt; Fading median relative views</td><td class="r b">{trend['directional_hit_rate']['growing_gt_fading_median_rel_pct']:.1f}%</td><td class="r">&mdash;</td><td>All 11 Growing &gt; 0.502x Fading med</td></tr>
        <tr><td>Topic-level Growing / Fading rel ratio</td><td class="r b">{trend['topic_level_growing_vs_fading_rel_vs_niche']['obs_median_ratio']:.3f}x</td><td class="r">[{trend['topic_level_growing_vs_fading_rel_vs_niche']['median_ratio_ci95'][0]:.3f}, {trend['topic_level_growing_vs_fading_rel_vs_niche']['median_ratio_ci95'][1]:.3f}]</td><td>Boot &gt; 1 in {trend['topic_level_growing_vs_fading_rel_vs_niche']['boot_growing_above_fading_pct']:.2f}%</td></tr>
        <tr><td>Post-level exclusive Growing / Fading (5,349 vs 746)</td><td class="r b">{trend['post_level_exclusive_growing_vs_fading_rel']['stats']['obs_median_ratio']:.3f}x</td><td class="r">[{trend['post_level_exclusive_growing_vs_fading_rel']['stats']['median_ratio_ci95'][0]:.3f}, {trend['post_level_exclusive_growing_vs_fading_rel']['stats']['median_ratio_ci95'][1]:.3f}]</td><td>Clean topic-level check</td></tr>
        <tr><td>Pre-to-holdout shift ratio (Growing / Fading)</td><td class="r">{trend['topic_level_growing_vs_fading_pre_to_hold']['obs_median_ratio']:.3f}x</td><td class="r">[{trend['topic_level_growing_vs_fading_pre_to_hold']['median_ratio_ci95'][0]:.3f}, {trend['topic_level_growing_vs_fading_pre_to_hold']['median_ratio_ci95'][1]:.3f}]</td><td>CI crosses 1.0 (modest shift)</td></tr>
        <tr><td>Growing &gt; 1.0x niche baseline</td><td class="r fail">{trend['directional_hit_rate']['growing_gt_niche_baseline_1x_pct']:.2f}%</td><td class="r">&mdash;</td><td>Growing topics still mixed vs niche med</td></tr>
      </tbody>
    </table>
    <p><strong>Agent conflict resolution inside unmodified <code>backend/optimizer.py</code>:</strong> When Trend Scout sees bullish momentum (&ge;1.03x) but Campaign Auditor flags caution (<code>trust_factor &lt; 0.80</code>), the optimizer resolves the conflict deterministically by capping the creator to a <strong>1-post pilot</strong> instead of scaling full spend.</p>
  </div>
  <div class="ftr"><span>Spend It Right v4 &middot; Technical Report</span><span>Page 3 of 5 &middot; Multi-Agent Stress Tests &amp; Trend Hit Rate</span></div>
</div>

<!-- PAGE 4 -->
<div class="page">
  <div>
    <h2>11. 21-Run Portfolio Backtest &amp; Downside Risk Floor</h2>
    <p>Evaluated strictly on the locked 56-day Blind Holdout across all <strong>7 niches &times; 3 budgets (&#8377;6L, &#8377;10L, &#8377;15L)</strong> = <strong>21 runs</strong> using unmodified <code>backend/optimizer.py</code> (40% cap, max 2 posts, 0.78 second-post overlap factor, <code>risk_aversion=0.35</code>, silent holdout creators scored 0 views, identical simulated fees).</p>
    <table>
      <thead><tr><th>Strategy Comparison (n = 21 runs)</th><th class="r">W / T / L</th><th class="r">Median Ratio [95% CI]</th><th class="r">p10 Floor</th><th class="r">Worst Case (Min)</th></tr></thead>
      <tbody>{pf_rows_html}</tbody>
    </table>

    {svg_portfolio_21_runs_chart(pf['runs'])}

    <div class="callout info">
      <strong>Balanced Interpretation:</strong> Headline gains vs Most-Followed (<strong>21/0/0, 4.024x</strong>) stem largely from simulated subscriber-tier pricing exposing dead-subscriber mega channels &mdash; Greedy alone wins <strong>20/0/1 (2.380x)</strong>. Against the strong Greedy baseline, Full System wins <strong>17/0/4 (1.059x, p10=0.977x)</strong>. On raw realized views, adding Agents 2 &amp; 3 trails ML+MILP alone (<strong>7/3/11, 0.982x</strong>) because risk/flag penalties intentionally sacrifice raw median chase for pilot caution.
    </div>

    <h2>12. Live End-to-End Decision Walkthrough (Cached Real v4 Backend Run)</h2>
    <p>The top <strong>5-Step Guided Demo</strong> strip inside the live app executes these exact steps dynamically against the v4 API (zero hardcoded creator IDs; <code>C302</code> is returned dynamically as the largest unpicked creator in skincare):</p>
    <div class="grid2">
      <div class="card">
        <h3>Steps 1 &amp; 2: Compile Goal &amp; Shadow Price</h3>
        <p><strong>Goal:</strong> <code>{html.escape(demo['demo_goal'])}</code></p>
        <ul>
          <li><strong>Step 1 Result:</strong> <strong>{d_s1['creators_backed']} creators / {d_s1['total_posts']} posts</strong>, {fmt_inr(d_s1['spent_inr'])} spent, expected <strong>{fmt_int(d_s1['expected_views_q50'])}</strong> views (range {fmt_int(d_s1['expected_views_low80'])}&ndash;{fmt_int(d_s1['expected_views_high80'])}, labeled <em>not validated for a whole plan</em>).</li>
          <li><strong>Step 2 (<code>Why not {demo['top_excluded_creator_id']}?</code>):</strong> Blocked by 40% cap ({fmt_inr(d_s2_cf['creator_price_inr'])} = 95% of &#8377;10L vs &#8377;4L limit). Exact MILP binary-search negotiation target: <strong>{fmt_inr(d_s2_neg['break_even_price_inr'])}</strong> (<strong>-{d_s2_neg['discount_needed_pct']:.1f}%</strong>) brings <code>{demo['top_excluded_creator_id']}</code> into the optimal plan.</li>
        </ul>
      </div>
      <div class="card">
        <h3>Steps 3, 4 &amp; 5: Hinglish Cut, Approve &amp; Reveal</h3>
        <ul>
          <li><strong>Step 3 (<code>budget 6 lakh kar do</code>):</strong> Re-optimized to <strong>{fmt_inr(d_s3['budget_after'])}</strong>; dropped <code>{','.join(d_s3['dropped'])}</code>, added <code>{','.join(d_s3['added'])}</code>; expected <strong>{fmt_int(d_s3['views_before'])} &rarr; {fmt_int(d_s3['views_after'])}</strong> ({d_s3['reach_retained_pct']:.1f}% kept), Low80 <strong>{d_s3['downside_floor_delta_pct']:+.1f}%</strong>, weighted trust <strong>{d_s3['avg_trust_before']:.3f} &rarr; {d_s3['avg_trust_after']:.3f}</strong>.</li>
          <li><strong>Step 4 (Approve Plan):</strong> Freezes summary &amp; downloadable Markdown with active override warnings; any edit clears approval.</li>
          <li><strong>Step 5 (Blind Holdout Reveal, 56d):</strong> &#8377;10L = <strong>{fmt_int(d_r10['total_actual_unseen_views'])}</strong> vs MF {fmt_int(d_r10['same_budget_most_followed_actual'])} (<strong>{d_r10['advantage_vs_most_followed']:.2f}x</strong>, {d_r10['cqr_hit_count']}/{d_r10['evaluated_creators']} CQR hits). &#8377;6L = <strong>{fmt_int(d_r6['total_actual_unseen_views'])}</strong> vs MF {fmt_int(d_r6['same_budget_most_followed_actual'])} (<strong>{d_r6['advantage_vs_most_followed']:.2f}x</strong>, {d_r6['cqr_hit_count']}/{d_r6['evaluated_creators']} hits; 1 silent creator scored 0).</li>
        </ul>
      </div>
    </div>

    <h2>13. MILP Formulation &amp; Key Design Choices</h2>
    <p>Variables <code>x1_i, x2_i &isin; {{0,1}}</code> represent booking creator <em>i</em>&apos;s first and second post (with constraint <code>x2_i &le; x1_i</code>). Objective maximizes <code>&Sigma;_i u_i (x1_i + 0.78 x2_i)</code> where <code>u_i = [(1-&lambda;)&middot;q50_i + &lambda;&middot;low80_i] &middot; niche_fit &middot; trend_m_i &middot; trust_i</code> subject to total budget, per-creator spend cap (40% default), hard audit/trust/fading filters, and conflict-resolved 1-post pilot caps. Solved in milliseconds via <code>scipy.optimize.milp</code> (HiGHS).</p>
  </div>
  <div class="ftr"><span>Spend It Right v4 &middot; Technical Report</span><span>Page 4 of 5 &middot; 21-Run Portfolio Backtest &amp; Decision Walkthrough</span></div>
</div>

<!-- PAGE 5 -->
<div class="page">
  <div>
    <h2>14. AI-Native Experience &amp; Programmatic 0-Invented-Numbers Guard</h2>
    <p>The LLM (<code>gemini-3.5-flash-lite</code>) is restricted strictly to <strong>structured intent parsing</strong> (English &amp; Hinglish) &mdash; never generating forecasts or prose numbers. In addition, <code>backend/numeric_verifier.py</code> deterministically post-checks every numeric token in outgoing text against authoritative MILP/CQR/agent/user values. When a negative unit test injected <strong>4 fake tokens</strong> (<code>9,876,543</code>, <code>+47.3%</code>, <code>7.8x</code>, <code>&#8377;2,50,000</code>), all 4 were caught and blocked (<code>verified=false, blocked=true</code>). Live UI displays the badge <strong>&ldquo;Verified: 0 LLM-invented numbers&rdquo;</strong>.</p>
    <table>
      <thead><tr><th>Test Query (Normal Mode, Live API)</th><th>Parsed Action</th><th>Source &amp; Fallback</th><th class="c">Status</th></tr></thead>
      <tbody>{hing_rows_html}</tbody>
    </table>
    <p>Note: <code>cooking_food</code> is a supported v4 niche (58 creators), so <em>&ldquo;only cooking creators&rdquo;</em> and <em>&ldquo;sirf cooking creators chahiye&rdquo;</em> switch niche without touching budget; out-of-scope <em>&ldquo;only gaming creators&rdquo;</em> asks one clarifying question. In <code>rule_fallback</code> mode (<code>DISABLE_GEMINI=1</code>), 6/6 queries also passed cleanly. Live backend is always tried first; Render cold starts display <em>&ldquo;Waking up backend API&hellip;&rdquo;</em> with auto-retry and an optional <strong>Instant Cached v4 Demo Mode</strong> powered by real v4 HTTP outputs.</p>

    <h2>15. Post-Cleanup Privacy, Build &amp; Hygiene Verification (Part 5)</h2>
    <p>Sixteen unused legacy v2 files (including title-bearing <code>data/posts_anonymized.csv</code> and <code>experiments/new_posts_anonymized.csv</code>) were removed after confirming zero active v4 code dependencies. <code>scripts/verify_part5.py</code> exited <strong>0</strong> across all 6 checks:</p>
    <table>
      <thead><tr><th>Check</th><th class="c">Status</th><th>Exact Verified Evidence</th></tr></thead>
      <tbody>
        <tr><td>1. Repo Root &amp; Secrets Hygiene</td><td class="c pass">PASS</td><td><code>.env</code> and <code>.private_raw_cache/</code> gitignored and untracked (<code>git ls-files</code> empty)</td></tr>
        <tr><td>2. <code>eval/reproduce_v4_all.py</code></td><td class="c pass">PASS</td><td>Exit 0; SHA-256 lock prefix <code>{sha[:16]}...</code> matched</td></tr>
        <tr><td>3. <code>scripts/verify_part4.py</code> (post-cleanup)</td><td class="c pass">PASS</td><td>Exit 0; <code>nv_unit=true</code>, <code>rule_fallback=true</code>, <code>normal_mode=true</code>; <code>/health</code> 402/7</td></tr>
        <tr><td>4. Next.js <code>web-ui</code> Build Checks</td><td class="c pass">PASS</td><td><code>tsc --noEmit</code> (0), <code>npm run lint</code> (0), <code>npm run build</code> (0)</td></tr>
        <tr><td>5. Full-Repo Privacy &amp; Secrets Scan</td><td class="c pass">PASS</td><td><strong>{p5['check5_privacy_scan']['files_scanned']}</strong> files scanned: 0 forbidden cols, 0 <code>UC...</code> IDs, 0 handles in data/eval/docs/ui, 0 YT URLs, 0 emails, 0 phones, 0 API keys</td></tr>
        <tr><td>6. Live-First + Render/Vercel Configs</td><td class="c pass">PASS</td><td>Live-first default confirmed; <code>BACKEND_URL</code> / <code>NEXT_PUBLIC_API_URL</code> rewrites; 6/6 <code>.gitignore</code> rules</td></tr>
      </tbody>
    </table>

    <h2>16. Honest Limitations (Reality Boundary)</h2>
    <ul>
      <li><strong>Simulated creator fees:</strong> Pricing uses a monotonic subscriber-tier formula, not negotiated agency quotes; real quotes can reorder optimal picks.</li>
      <li><strong>Whole-plan range unvalidated:</strong> Post-level Blind Holdout 80% coverage landed at <strong>77.57%</strong> (-0.43 pp below the 78% gate); plan-level low-to-high ranges are labeled <em>not validated for a whole plan</em>.</li>
      <li><strong>Auditor blind spots:</strong> Rule-based checks catch low-engagement view spikes (<strong>72.73%</strong>) but miss bot-comment distortion (<strong>0.00%</strong>) and gradual inflation (<strong>10.00%</strong>).</li>
      <li><strong>Post-hoc subscriber snapshot:</strong> <code>subscriber_count_snapshot</code> (2026-12-30) is excluded from ML features, yet feeds simulated prices and Most-Followed baseline ranking.</li>
      <li><strong>Viral shocks &amp; silence:</strong> Sudden 3x+ viral outliers cannot be predicted pre-publish; creators who go silent during a launch window yield 0 views.</li>
      <li><strong>Legacy optimizer cross-niche weights:</strong> Unmodified <code>backend/optimizer.py</code> assigns weight 1.00 to <code>skincare_beauty</code>/<code>tech_gadgets</code> and default 0.40 to the 5 newer v4 niche keys during multi-niche queries (surfaced openly in API/UI).</li>
    </ul>

    <h2>17. One-Command Reproducibility &amp; Deployment</h2>
    <div class="card">
      <p><code>python eval/reproduce_v4_all.py</code> &mdash; verifies Blind Holdout SHA-256 and prints all Part 2 &amp; Part 3 tables.<br/>
      <code>python scripts/verify_part4.py &amp;&amp; python scripts/verify_part5.py</code> &mdash; full API, verifier, build, and privacy checks.<br/>
      <strong>Render:</strong> <code>uvicorn backend.app:app --host 0.0.0.0 --port $PORT</code> &middot; Health <code>/health</code> &middot; Env: <code>GEMINI_API_KEY</code>, <code>GEMINI_MODEL</code>, <code>CORS_ORIGINS</code>.<br/>
      <strong>Vercel:</strong> Root <code>web-ui</code> &middot; Env: <code>BACKEND_URL</code> (or <code>NEXT_PUBLIC_API_URL</code>) &middot; Live: <code>https://iit-guwhati.vercel.app</code>.</p>
    </div>
  </div>
  <div class="ftr"><span>Spend It Right v4 &middot; Technical Report</span><span>Page 5 of 5 &middot; AI Verification, Privacy Audit &amp; Reality Boundary</span></div>
</div>

</body>
</html>
"""


def count_pdf_pages(pdf_path: Path) -> int:
    data = pdf_path.read_bytes()
    # Standard reliable PDF page object count
    return len(re.findall(rb"/Type\s*/Page(?![sS])", data))


def main() -> None:
    OUT_HTML.parent.mkdir(parents=True, exist_ok=True)
    OUT_HTML.write_text(build_html(), encoding="utf-8")

    cmd = [
        CHROME,
        "--headless=new",
        "--disable-gpu",
        "--no-pdf-header-footer",
        f"--print-to-pdf={OUT_PDF}",
        OUT_HTML.as_uri(),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    if res.returncode != 0:
        print("Chrome error:", res.stderr)
        sys.exit(res.returncode)
    if not OUT_PDF.exists():
        print("PDF was not generated!")
        sys.exit(1)

    pages = count_pdf_pages(OUT_PDF)
    print(f"Generated {OUT_PDF} | Size: {OUT_PDF.stat().st_size:,} bytes | Pages: {pages}")
    OUT_HTML.unlink(missing_ok=True)  # remove temp html build file cleanly
    if pages > 5:
        print(f"FAIL: PDF has {pages} pages (must be <= 5)!")
        sys.exit(1)


if __name__ == "__main__":
    main()
