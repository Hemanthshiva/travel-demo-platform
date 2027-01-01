from __future__ import annotations

import argparse
import html
import math
import os
from datetime import datetime, timezone
from pathlib import Path
from xml.etree import ElementTree


CATEGORIES = ("API", "UI", "Integration")


def category_for(report: Path, test_name: str) -> str:
    if report.stem in {"api-testing", "backend"}:
        return "API"
    if report.stem == "frontend":
        return "UI"
    if report.stem == "e2e" and test_name.startswith("Integration |"):
        return "Integration"
    return "UI"


def parse_junit(path: Path) -> list[dict[str, str]]:
    try:
        root = ElementTree.parse(path).getroot()
    except (ElementTree.ParseError, OSError) as error:
        return [
            {
                "category": category_for(path, ""),
                "suite": path.stem.replace("-", " ").title(),
                "name": "Unable to parse JUnit report",
                "status": "Failed",
                "duration": "",
                "details": str(error),
            }
        ]

    cases: list[dict[str, str]] = []
    for case in root.iter("testcase"):
        name = case.attrib.get("name", "Unnamed test")
        outcome = next(
            (node for node in case if node.tag in {"failure", "error", "skipped"}),
            None,
        )
        status = "Skipped" if outcome is not None and outcome.tag == "skipped" else (
            "Failed" if outcome is not None else "Passed"
        )
        cases.append(
            {
                "category": category_for(path, name),
                "suite": path.stem.replace("-", " ").title(),
                "name": name,
                "status": status,
                "duration": case.attrib.get("time", ""),
                "details": outcome.text or outcome.attrib.get("message", "") if outcome is not None else "",
            }
        )
    return cases


def category_summary(category: str, cases: list[dict[str, str]]) -> dict[str, int]:
    selected = [case for case in cases if case["category"] == category]
    total = len(selected)
    failures = sum(case["status"] == "Failed" for case in selected)
    skipped = sum(case["status"] == "Skipped" for case in selected)
    passed = total - failures - skipped
    return {"total": total, "passed": passed, "failed": failures, "skipped": skipped}


def rate(value: int, total: int) -> int:
    return round(value / total * 100) if total else 0


def percentage_width(value: int, total: int) -> str:
    return f"{value / total * 100:.4f}" if total else "0"


def metric_card(label: str, value: str, caption: str, accent: str) -> str:
    return f"""
      <article class="metric-card">
        <div class="metric-label"><span class="metric-dot {accent}"></span>{html.escape(label)}</div>
        <div class="metric-value">{value}</div>
        <div class="metric-caption">{html.escape(caption)}</div>
      </article>"""


def donut_chart(passed: int, failed: int, skipped: int, total: int) -> str:
    circumference = 2 * math.pi * 66
    segments: list[str] = []
    offset = 0.0
    for label, amount, color in (
        ("Passed", passed, "#23a879"),
        ("Failed", failed, "#ed665d"),
        ("Skipped", skipped, "#e8b94f"),
    ):
        length = amount / total * circumference if total else 0
        if length:
            segments.append(
                f'<circle class="donut-segment" cx="90" cy="90" r="66" '
                f'stroke="{color}" stroke-dasharray="{length:.2f} {circumference:.2f}" '
                f'stroke-dashoffset="{-offset:.2f}" aria-label="{label}: {amount}"/>'
            )
        offset += length

    center_label = f"{rate(passed, total)}%" if total else "—"
    return f"""
      <svg class="donut" viewBox="0 0 180 180" role="img"
        aria-label="Overall pass rate {center_label}; {passed} passed, {failed} failed, {skipped} skipped">
        <circle class="donut-track" cx="90" cy="90" r="66"/>
        <g transform="rotate(-90 90 90)">{''.join(segments)}</g>
        <text class="donut-rate" x="90" y="86" text-anchor="middle">{center_label}</text>
        <text class="donut-caption" x="90" y="108" text-anchor="middle">PASS RATE</text>
      </svg>"""


def category_chart_row(category: str, summary: dict[str, int]) -> str:
    total = summary["total"]
    passed_width = percentage_width(summary["passed"], total)
    failed_width = percentage_width(summary["failed"], total)
    skipped_width = percentage_width(summary["skipped"], total)
    pass_rate = rate(summary["passed"], total)
    return f"""
      <button class="category-chart-row" type="button" data-category-filter="{category}"
        aria-label="Filter to {category} tests, {pass_rate}% passed" aria-pressed="false">
        <span class="chart-row-heading"><strong>{category}</strong><span>{pass_rate}% pass</span></span>
        <span class="stacked-track" role="img"
          aria-label="{summary['passed']} passed, {summary['failed']} failed, {summary['skipped']} skipped">
          <span class="stacked-segment passed" style="width:{passed_width}%"></span>
          <span class="stacked-segment failed" style="width:{failed_width}%"></span>
          <span class="stacked-segment skipped" style="width:{skipped_width}%"></span>
        </span>
        <span class="chart-row-foot">
          <span>{summary['passed']} passed</span><span>{total} tests</span>
          {f"<span class='failed-text'>{summary['failed']} failed</span>" if summary["failed"] else ""}
        </span>
      </button>"""


def report_panel(suite: str, cases: list[dict[str, str]]) -> str:
    passed = sum(case["status"] == "Passed" for case in cases)
    failed = sum(case["status"] == "Failed" for case in cases)
    skipped = sum(case["status"] == "Skipped" for case in cases)
    total = len(cases)
    pass_rate = rate(passed, total)
    status = "Failed" if failed else "Passing"
    status_class = "failed" if failed else "passed"
    categories = sorted({case["category"] for case in cases})
    icon_class = "api" if "API" in categories else (
        "integration" if "Integration" in categories else "ui"
    )
    category_pills = "".join(
        f'<span class="category-pill {category.lower()}">{html.escape(category)}</span>'
        for category in categories
    )
    title = {
        "api testing": "API Testing Framework",
        "backend": "Backend Unit & Integration",
        "frontend": "Frontend",
        "e2e": "Playwright UI & Integration",
    }.get(suite.lower(), suite)
    details = "".join(case_row(case) for case in cases)
    return f"""
      <details class="report-panel" data-report-panel>
        <summary class="report-summary">
        <span class="report-icon {icon_class}">{html.escape(suite[:3].upper())}</span>
          <span class="report-heading">
            <strong>{html.escape(title)}</strong>
            <span class="report-categories">{category_pills}</span>
          </span>
          <span class="report-score">
            <strong>{passed}<small> / {total}</small></strong>
            <span>{pass_rate}% passed · {failed} failed · {skipped} skipped</span>
          </span>
          <span class="report-state {status_class}">{status}</span>
          <span class="report-chevron" aria-hidden="true">⌄</span>
        </summary>
        <div class="report-content">
          <div class="report-content-heading">
            <span>Individual test results</span>
            <span>{total} test cases · {pass_rate}% pass rate</span>
          </div>
          <div class="table-wrap">
            <table>
              <thead><tr><th>Type</th><th>Test case &amp; failure details</th><th>Duration</th><th>Result</th></tr></thead>
              <tbody>{details}</tbody>
            </table>
          </div>
        </div>
      </details>"""


def case_row(case: dict[str, str]) -> str:
    status_class = case["status"].lower()
    detail = html.escape(case["details"])
    details_html = f'<pre class="failure-output">{detail}</pre>' if detail else ""
    return (
        f"<tr class=\"test-case-row\" data-category=\"{html.escape(case['category'], quote=True)}\" "
        f"data-status=\"{html.escape(case['status'], quote=True)}\" "
        f"data-search=\"{html.escape((case['name'] + ' ' + case['suite']).lower(), quote=True)}\">"
        f"<td><span class=\"category-pill {case['category'].lower()}\">{html.escape(case['category'])}</span></td>"
        f"<td><strong>{html.escape(case['name'])}</strong><small>{html.escape(case['suite'])}</small>{details_html}</td>"
        f"<td>{html.escape(case['duration'])}s</td>"
        f"<td><span class=\"result {status_class}\">{html.escape(case['status'])}</span></td>"
        "</tr>"
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    parser.add_argument("--run-url", required=True)
    parser.add_argument("source")
    args = parser.parse_args()

    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    source = Path(args.source)
    cases = [
        case
        for xml_path in sorted(source.rglob("*.xml")) if source.exists()
        for case in parse_junit(xml_path)
    ]

    total = len(cases)
    failures = sum(case["status"] == "Failed" for case in cases)
    skipped = sum(case["status"] == "Skipped" for case in cases)
    passed = total - failures - skipped
    overall_rate = rate(passed, total)
    summaries = {category: category_summary(category, cases) for category in CATEGORIES}
    overall_status = "All checks passed" if total and not failures else (
        "Failures detected" if failures else "No test results found"
    )
    run_url = html.escape(args.run_url, quote=True)
    run_id = html.escape(os.environ.get("GITHUB_RUN_NUMBER", "local"))
    sha = html.escape(os.environ.get("GITHUB_SHA", "local"))[:12]
    generated = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    grouped_reports: dict[str, list[dict[str, str]]] = {}
    for case in cases:
        grouped_reports.setdefault(case["suite"], []).append(case)
    report_order = {"api testing": 0, "backend": 1, "frontend": 2, "e2e": 3}
    reports_html = "".join(
        report_panel(suite, grouped_reports[suite])
        for suite in sorted(
            grouped_reports,
            key=lambda name: (report_order.get(name.lower(), 4), name.lower()),
        )
    )
    empty_message = "No test reports match the selected filters." if cases else (
        "JUnit reports were not found for this run."
    )

    (output / "index.html").write_text(
        f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="color-scheme" content="light">
  <meta name="description" content="Interactive API, UI, and integration test results dashboard">
  <title>Wayfarer · Test analytics</title>
  <style>
    :root {{ color-scheme:light; --ink:#192b35; --muted:#73818a; --line:#e5e9ec; --green:#199c76; --red:#ec665e; --amber:#e6b84d; --navy:#172d39; --bg:#f3f6f7; }}
    * {{ box-sizing:border-box; }}
    body {{ margin:0; background:var(--bg); color:var(--ink); font:14px/1.5 Inter,ui-sans-serif,system-ui,-apple-system,sans-serif; }}
    .masthead {{ color:#f6fafb; background:linear-gradient(115deg,#172d39,#224b56 68%,#257560); }}
    .mast-inner,main {{ width:min(1220px,100%); margin:auto; padding-left:28px; padding-right:28px; }}
    .mast-inner {{ min-height:68px; display:flex; align-items:center; justify-content:space-between; gap:20px; }}
    .brand {{ display:flex; align-items:center; gap:10px; font-size:13px; font-weight:850; letter-spacing:.1em; }}
    .brand-mark {{ width:32px; height:32px; display:grid; place-items:center; border-radius:10px; color:#163b3a; background:#9de4c8; font-size:17px; }}
    .run-meta {{ color:#c8d9dc; font-size:12px; }}
    main {{ padding-top:34px; padding-bottom:60px; }}
    .hero {{ display:flex; align-items:flex-end; justify-content:space-between; gap:24px; margin-bottom:22px; }}
    .eyebrow {{ color:#218466; font-size:10px; font-weight:850; letter-spacing:.15em; text-transform:uppercase; }}
    h1 {{ margin:7px 0 6px; font-size:clamp(30px,4vw,43px); line-height:1.08; letter-spacing:-.045em; }}
    .hero p,.panel-subtitle {{ margin:0; color:var(--muted); }}
    .run-link {{ flex:none; padding:10px 15px; border-radius:10px; color:white; background:#193d48; text-decoration:none; font-weight:750; }}
    .run-link:hover {{ background:#246354; }}
    .overall {{ display:flex; align-items:center; gap:10px; margin:0 0 17px; padding:13px 16px; border:1px solid var(--line); border-radius:12px; background:#fff; }}
    .pulse {{ width:9px; height:9px; border-radius:50%; background:{'#ec665e' if failures else ('#23a879' if total else '#9ba8ae')}; box-shadow:0 0 0 5px {'#fff0ef' if failures else ('#e7f7f1' if total else '#f0f3f4')}; }}
    .overall strong {{ font-size:13px; }}
    .overall .commit {{ margin-left:auto; color:var(--muted); font-size:12px; }}
    code {{ color:#39728a; }}
    .metrics {{ display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:13px; margin-bottom:17px; }}
    .metric-card,.panel {{ border:1px solid var(--line); border-radius:15px; background:white; box-shadow:0 8px 28px #1d39430a; }}
    .metric-card {{ padding:17px 18px; }}
    .metric-label {{ display:flex; align-items:center; gap:8px; color:var(--muted); font-size:12px; font-weight:700; }}
    .metric-dot {{ width:8px; height:8px; border-radius:50%; background:#8d9aa0; }}
    .metric-dot.green {{ background:var(--green); }} .metric-dot.red {{ background:var(--red); }} .metric-dot.gold {{ background:var(--amber); }}
    .metric-value {{ margin-top:11px; font-size:30px; line-height:1.1; font-weight:850; letter-spacing:-.04em; }}
    .metric-caption {{ margin-top:5px; color:var(--muted); font-size:11px; }}
    .visualizations {{ display:grid; grid-template-columns:minmax(320px,.9fr) minmax(0,1.4fr); gap:15px; }}
    .panel {{ padding:20px; }}
    .panel-heading {{ display:flex; align-items:flex-start; justify-content:space-between; gap:14px; margin-bottom:15px; }}
    h2 {{ margin:0; font-size:16px; letter-spacing:-.02em; }}
    .panel-subtitle {{ margin-top:4px; font-size:11px; }}
    .donut-layout {{ display:flex; align-items:center; justify-content:center; gap:clamp(15px,4vw,34px); min-height:190px; }}
    .donut {{ width:174px; flex:none; overflow:visible; }}
    .donut-track,.donut-segment {{ fill:none; stroke-width:16; }}
    .donut-track {{ stroke:#edf1f2; }} .donut-segment {{ stroke-linecap:round; }}
    .donut-rate {{ fill:var(--ink); font-size:27px; font-weight:850; letter-spacing:-1px; }}
    .donut-caption {{ fill:var(--muted); font-size:8px; font-weight:800; letter-spacing:1.4px; }}
    .legend {{ display:grid; gap:13px; min-width:110px; }}
    .legend-item {{ display:grid; grid-template-columns:9px 1fr auto; align-items:center; gap:8px; font-size:11px; }}
    .legend-swatch {{ width:8px; height:8px; border-radius:3px; background:var(--green); }}
    .legend-swatch.failed {{ background:var(--red); }} .legend-swatch.skipped {{ background:var(--amber); }}
    .legend-item span:nth-child(2) {{ color:var(--muted); }} .legend-item strong {{ font-size:12px; }}
    .category-chart {{ display:grid; gap:7px; }}
    .category-chart-row {{ display:block; width:100%; padding:10px 9px; border:1px solid transparent; border-radius:10px; color:var(--ink); background:transparent; text-align:left; cursor:pointer; }}
    .category-chart-row:hover,.category-chart-row[aria-pressed="true"] {{ border-color:#dbeee7; background:#f5fbf8; }}
    .chart-row-heading,.chart-row-foot {{ display:flex; align-items:center; justify-content:space-between; gap:10px; }}
    .chart-row-heading strong {{ font-size:12px; }} .chart-row-heading>span {{ color:#218466; font-size:11px; font-weight:800; }}
    .stacked-track {{ display:flex; height:9px; overflow:hidden; margin:7px 0 5px; border-radius:99px; background:#edf1f2; }}
    .stacked-segment {{ min-width:0; height:100%; transition:width .35s ease; }} .stacked-segment.passed {{ background:var(--green); }}
    .stacked-segment.failed {{ background:var(--red); }} .stacked-segment.skipped {{ background:var(--amber); }}
    .chart-row-foot {{ justify-content:flex-start; color:var(--muted); font-size:10px; }} .chart-row-foot span:last-child {{ margin-left:auto; }}
    .failed-text {{ color:#c34e47; }}
    .outcome-panel {{ margin-top:15px; }}
    .outcome-bar {{ display:flex; height:12px; overflow:hidden; border-radius:99px; background:#edf1f2; }}
    .outcome-bar span {{ min-width:0; transition:width .35s ease; }} .outcome-bar .passed {{ background:var(--green); }}
    .outcome-bar .failed {{ background:var(--red); }} .outcome-bar .skipped {{ background:var(--amber); }}
    .outcome-legend {{ display:flex; flex-wrap:wrap; gap:10px 22px; margin-top:12px; }}
    .outcome-legend .legend-item {{ grid-template-columns:8px auto auto; }}
    .section-head {{ display:flex; align-items:flex-end; justify-content:space-between; gap:18px; margin:34px 0 13px; }}
    .section-head p {{ margin:4px 0 0; color:var(--muted); font-size:11px; }}
    .filter-bar {{ display:flex; flex-wrap:wrap; align-items:center; gap:9px; margin-bottom:12px; }}
    .filter-chip {{ padding:8px 12px; border:1px solid var(--line); border-radius:9px; color:var(--muted); background:#fff; font:inherit; font-size:11px; font-weight:700; cursor:pointer; }}
    .filter-chip[aria-pressed="true"] {{ border-color:#b9dfd0; color:#147256; background:#eaf7f1; }}
    .filter-select,.filter-search {{ min-height:35px; padding:7px 10px; border:1px solid var(--line); border-radius:9px; color:var(--ink); background:white; font:inherit; font-size:11px; }}
    .filter-select {{ margin-left:auto; }} .filter-search {{ width:min(250px,100%); }}
    .sr-only {{ position:absolute; width:1px; height:1px; padding:0; margin:-1px; overflow:hidden; clip:rect(0,0,0,0); white-space:nowrap; border:0; }}
    .table-wrap {{ overflow:hidden; border:1px solid var(--line); border-radius:13px; background:#fff; }}
    table {{ width:100%; border-collapse:collapse; text-align:left; }}
    th {{ padding:11px 15px; color:#7a878e; background:#f8fafb; font-size:9px; letter-spacing:.1em; text-transform:uppercase; }}
    td {{ padding:13px 15px; border-top:1px solid #edf0f2; vertical-align:top; font-size:12px; }}
    td:nth-child(2) {{ width:62%; }} td small {{ display:block; margin-top:3px; color:var(--muted); font-size:10px; }}
    .category-pill,.result {{ display:inline-flex; padding:4px 8px; border-radius:99px; font-size:9px; font-weight:850; }}
    .category-pill.api {{ color:#315f9d; background:#eaf1fc; }} .category-pill.ui {{ color:#7541a5; background:#f2eafb; }} .category-pill.integration {{ color:#14745a; background:#e5f4ed; }}
    .result.passed {{ color:#116347; background:#e4f4ed; }} .result.failed {{ color:#a8322c; background:#fcebea; }} .result.skipped {{ color:#74620e; background:#fbf4d8; }}
    .report-list {{ display:grid; gap:9px; }}
    .report-panel {{ overflow:hidden; border:1px solid var(--line); border-radius:13px; background:#fff; box-shadow:0 6px 20px #1d394307; }}
    .report-summary {{ display:grid; grid-template-columns:40px minmax(150px,1fr) minmax(175px,auto) auto 15px; align-items:center; gap:13px; padding:14px 16px; color:var(--ink); list-style:none; cursor:pointer; }}
    .report-summary::-webkit-details-marker {{ display:none; }}
    .report-summary:hover {{ background:#f9fbfb; }}
    .report-icon {{ width:36px; height:36px; display:grid; place-items:center; border-radius:11px; color:#315f9d; background:#eaf1fc; font-size:9px; font-weight:850; letter-spacing:.03em; }}
    .report-icon.ui {{ color:#7541a5; background:#f2eafb; }}
    .report-icon.integration {{ color:#14745a; background:#e5f4ed; }}
    .report-heading {{ min-width:0; display:grid; gap:5px; }}
    .report-heading>strong {{ overflow:hidden; text-overflow:ellipsis; white-space:nowrap; font-size:12px; }}
    .report-categories {{ display:flex; flex-wrap:wrap; gap:4px; }}
    .report-score {{ display:grid; gap:2px; text-align:right; }}
    .report-score>strong {{ font-size:14px; }} .report-score small {{ color:var(--muted); font-size:11px; font-weight:600; }}
    .report-score>span {{ color:var(--muted); font-size:9px; }}
    .report-state {{ padding:5px 8px; border-radius:99px; font-size:9px; font-weight:850; }}
    .report-state.passed {{ color:#116347; background:#e4f4ed; }} .report-state.failed {{ color:#a8322c; background:#fcebea; }}
    .report-chevron {{ color:#72818a; transition:transform .2s ease; }}
    .report-panel[open] .report-chevron {{ transform:rotate(180deg); }}
    .report-content {{ padding:0 16px 16px; }}
    .report-content-heading {{ display:flex; justify-content:space-between; gap:12px; margin:0 0 9px; color:var(--muted); font-size:10px; font-weight:700; }}
    .report-content .table-wrap {{ box-shadow:none; }}
    .failure-output {{ max-width:min(760px,65vw); max-height:240px; overflow:auto; margin:8px 0 0; padding:10px; border:1px solid #f4d5d2; border-radius:8px; color:#8f342f; background:#fff8f7; font:10px/1.5 ui-monospace,SFMono-Regular,monospace; white-space:pre-wrap; overflow-wrap:anywhere; }}
    .empty {{ padding:32px; border:1px dashed #cfd9dd; border-radius:13px; color:var(--muted); background:#fff; text-align:center; }}
    .report-panel > summary {{ font-weight:750; }}
    footer {{ display:flex; justify-content:space-between; gap:16px; margin-top:19px; color:var(--muted); font-size:10px; }}
    [hidden] {{ display:none !important; }}
    @media(max-width:800px) {{ .visualizations {{ grid-template-columns:1fr; }} .metrics {{ grid-template-columns:repeat(2,minmax(0,1fr)); }} }}
    @media(max-width:560px) {{ .mast-inner,main {{ padding-left:16px; padding-right:16px; }} .mast-inner {{ min-height:58px; }} main {{ padding-top:24px; }} .hero {{ align-items:flex-start; flex-direction:column; }} .run-link {{ padding:9px 12px; }} .metrics {{ gap:8px; }} .metric-card {{ padding:14px; }} .metric-value {{ font-size:25px; }} .panel {{ padding:15px; }} .donut-layout {{ gap:13px; }} .donut {{ width:145px; }} .filter-select {{ margin-left:0; }} .filter-search {{ flex:1; }} .report-summary {{ grid-template-columns:34px minmax(0,1fr) auto 13px; gap:9px; padding:12px; }} .report-score {{ grid-column:2; grid-row:2; text-align:left; }} .report-state {{ grid-column:3; grid-row:1 / span 2; }} .report-chevron {{ grid-column:4; grid-row:1 / span 2; }} .report-content {{ padding:0 10px 12px; }} .report-content-heading {{ align-items:flex-start; flex-direction:column; gap:2px; }} .table-wrap {{ overflow-x:auto; }} table {{ min-width:650px; }} footer {{ flex-direction:column; }} }}
    @media(prefers-reduced-motion:reduce) {{ *,*::before,*::after {{ scroll-behavior:auto !important; transition:none !important; }} }}
  </style>
</head>
<body>
  <header class="masthead">
    <div class="mast-inner">
      <div class="brand"><span class="brand-mark">✦</span> WAYFARER <span style="color:#b4c7cb">/ QUALITY</span></div>
      <span class="run-meta">RUN #{run_id} &nbsp;·&nbsp; {html.escape(generated)}</span>
    </div>
  </header>
  <main>
    <section class="hero">
      <div><span class="eyebrow">Continuous quality · build analytics</span><h1>Test results at a glance.</h1><p>API, browser, and integrated service checks for the travel demo platform.</p></div>
      <a class="run-link" href="{run_url}">Open workflow run ↗</a>
    </section>
    <div class="overall"><span class="pulse"></span><strong>{overall_status}</strong><span class="commit">Commit <code>{sha}</code></span></div>
    <section class="metrics" aria-label="Overall test metrics">
      {metric_card("Total tests", str(total), f"{passed} passed · {failures} failed · {skipped} skipped", "green")}
      {metric_card("Pass rate", f"{overall_rate}%", "Passed tests across all report types", "green")}
      {metric_card("Failures", str(failures), "Tests requiring investigation", "red")}
      {metric_card("Skipped", str(skipped), "Tests not executed", "gold")}
    </section>
    <section class="visualizations" aria-label="Visual test analytics">
      <article class="panel">
        <div class="panel-heading"><div><h2>Overall result mix</h2><p class="panel-subtitle">Share of completed test cases</p></div></div>
        <div class="donut-layout">
          {donut_chart(passed, failures, skipped, total)}
          <div class="legend" aria-label="Overall result counts">
            <div class="legend-item"><span class="legend-swatch"></span><span>Passed</span><strong>{passed}</strong></div>
            <div class="legend-item"><span class="legend-swatch failed"></span><span>Failed</span><strong>{failures}</strong></div>
            <div class="legend-item"><span class="legend-swatch skipped"></span><span>Skipped</span><strong>{skipped}</strong></div>
          </div>
        </div>
      </article>
      <article class="panel">
        <div class="panel-heading"><div><h2>Pass rate by test type</h2><p class="panel-subtitle">Select a row to filter its test cases</p></div></div>
        <div class="category-chart">
          {''.join(category_chart_row(category, summaries[category]) for category in CATEGORIES)}
        </div>
      </article>
    </section>
    <section class="panel outcome-panel" aria-label="Outcome percentage breakdown">
      <div class="panel-heading"><div><h2>Outcome distribution</h2><p class="panel-subtitle">Percentage of all reported test cases</p></div></div>
      <div class="outcome-bar" role="img" aria-label="{rate(passed, total)}% passed, {rate(failures, total)}% failed, {rate(skipped, total)}% skipped">
        <span class="passed" style="width:{percentage_width(passed, total)}%"></span>
        <span class="failed" style="width:{percentage_width(failures, total)}%"></span>
        <span class="skipped" style="width:{percentage_width(skipped, total)}%"></span>
      </div>
      <div class="outcome-legend">
        <div class="legend-item"><span class="legend-swatch"></span><span>Passed</span><strong>{rate(passed, total)}%</strong></div>
        <div class="legend-item"><span class="legend-swatch failed"></span><span>Failed</span><strong>{rate(failures, total)}%</strong></div>
        <div class="legend-item"><span class="legend-swatch skipped"></span><span>Skipped</span><strong>{rate(skipped, total)}%</strong></div>
      </div>
    </section>
    <section>
      <div class="section-head"><div><h2>Test case details</h2><p id="result-count" aria-live="polite">{total} tests · {passed} passed · {failures} failed · {skipped} skipped</p><p>Open a component report to inspect individual test outcomes and failure output.</p></div></div>
      <div class="filter-bar" aria-label="Filter test cases">
        <button class="filter-chip" type="button" data-category-filter="all" aria-pressed="true">All types</button>
        <label class="sr-only" for="status-filter">Filter by result</label>
        <select class="filter-select" id="status-filter">
          <option value="all">All results</option><option value="Passed">Passed</option>
          <option value="Failed">Failed</option><option value="Skipped">Skipped</option>
        </select>
        <label class="sr-only" for="test-search">Search tests</label>
        <input class="filter-search" id="test-search" type="search" placeholder="Search test cases…">
      </div>
      <div id="test-reports" class="report-list">
        {reports_html}
        <div id="empty-state" class="empty" {"hidden" if cases else ""}>{empty_message}</div>
      </div>
    </section>
    <footer><span>Wayfarer · fictional travel data and mock-only payment tests</span><span>Workflow run {run_id} · <code>{sha}</code></span></footer>
  </main>
  <script>
    const rows = [...document.querySelectorAll('.test-case-row[data-category]')];
    const reportPanels = [...document.querySelectorAll('[data-report-panel]')];
    const categoryButtons = [...document.querySelectorAll('[data-category-filter]')];
    const statusFilter = document.querySelector('#status-filter');
    const searchInput = document.querySelector('#test-search');
    const countLabel = document.querySelector('#result-count');
    const emptyState = document.querySelector('#empty-state');
    const totalRows = rows.length;
    let activeCategory = 'all';

    function updateResults() {{
      const selectedStatus = statusFilter.value;
      const query = searchInput.value.trim().toLowerCase();
      let visible = 0;
      for (const row of rows) {{
        const matches = (activeCategory === 'all' || row.dataset.category === activeCategory)
          && (selectedStatus === 'all' || row.dataset.status === selectedStatus)
          && (!query || row.dataset.search.includes(query));
        row.hidden = !matches;
        if (matches) visible += 1;
      }}
      for (const report of reportPanels) {{
        report.hidden = report.querySelector('.test-case-row:not([hidden])') === null;
      }}
      countLabel.textContent = `${{visible}} of ${{totalRows}} test cases shown`;
      emptyState.hidden = visible !== 0;
    }}

    for (const button of categoryButtons) {{
      button.addEventListener('click', () => {{
        activeCategory = button.dataset.categoryFilter;
        for (const item of categoryButtons) {{
          item.setAttribute('aria-pressed', String(item === button));
        }}
        updateResults();
      }});
    }}
    statusFilter.addEventListener('change', updateResults);
    searchInput.addEventListener('input', updateResults);
    updateResults();
  </script>
</body>
</html>
""",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
