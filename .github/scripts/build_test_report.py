from __future__ import annotations

import argparse
import html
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


def summary_card(category: str, cases: list[dict[str, str]]) -> str:
    selected = [case for case in cases if case["category"] == category]
    total = len(selected)
    failures = sum(case["status"] == "Failed" for case in selected)
    skipped = sum(case["status"] == "Skipped" for case in selected)
    passed = total - failures - skipped
    rate = round(passed / total * 100) if total else 0
    status = "No results" if not total else ("Needs attention" if failures else "Passing")
    tone = "neutral" if not total else ("danger" if failures else "success")
    return f"""
      <article class="metric-card {tone}">
        <div class="metric-top"><span>{html.escape(category)}</span><span class="metric-status">{status}</span></div>
        <div class="metric-value">{passed}<small> / {total}</small></div>
        <div class="metric-caption">passed{f" · {failures} failed" if failures else ""}{f" · {skipped} skipped" if skipped else ""}</div>
        <div class="progress"><span style="width:{rate}%"></span></div>
        <div class="metric-foot"><span>Pass rate</span><strong>{rate}%</strong></div>
      </article>"""


def case_row(case: dict[str, str]) -> str:
    status_class = case["status"].lower()
    detail = html.escape(case["details"])
    details_html = f"<details><summary>Failure details</summary><pre>{detail}</pre></details>" if detail else ""
    return (
        "<tr>"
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
    overall_status = "All checks passed" if total and not failures else (
        "Failures detected" if failures else "No test results found"
    )
    run_url = html.escape(args.run_url, quote=True)
    run_id = html.escape(os.environ.get("GITHUB_RUN_NUMBER", "local"))
    sha = html.escape(os.environ.get("GITHUB_SHA", "local"))[:12]
    generated = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    rows = "".join(case_row(case) for case in cases) or (
        '<tr><td colspan="4" class="empty">JUnit reports were not found for this run.</td></tr>'
    )

    (output / "index.html").write_text(
        f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="color-scheme" content="light">
  <title>Wayfarer · Quality dashboard</title>
  <style>
    :root {{ color-scheme: light; --ink:#13251f; --muted:#697a74; --line:#e4ebe7; --green:#117b5b; --bg:#f4f7f5; }}
    * {{ box-sizing:border-box; }}
    body {{ margin:0; background:radial-gradient(ellipse at 82% -10%,#dcefe7 0,transparent 34%),var(--bg); color:var(--ink); font:15px/1.5 Inter,ui-sans-serif,system-ui,-apple-system,sans-serif; }}
    main {{ max-width:1180px; margin:0 auto; padding:42px 28px 64px; }}
    .topline {{ display:flex; justify-content:space-between; align-items:center; gap:20px; color:var(--muted); font-size:13px; }}
    .brand {{ display:flex; align-items:center; gap:10px; color:var(--ink); font-size:15px; font-weight:800; letter-spacing:.04em; }}
    .brand-mark {{ width:34px; height:34px; display:grid; place-items:center; border-radius:12px; color:white; background:linear-gradient(145deg,#168765,#0b5946); }}
    .hero {{ margin:42px 0 28px; display:flex; justify-content:space-between; align-items:end; gap:28px; }}
    .eyebrow {{ color:var(--green); font-size:11px; font-weight:800; letter-spacing:.14em; text-transform:uppercase; }}
    h1 {{ margin:8px 0 8px; font-size:clamp(30px,5vw,46px); line-height:1.05; letter-spacing:-.045em; }}
    .hero p {{ margin:0; color:var(--muted); }}
    .run-link {{ flex:none; padding:11px 16px; border-radius:10px; background:#123d32; color:white; text-decoration:none; font-weight:700; }}
    .run-link:hover {{ background:#0b5946; }}
    .overall {{ display:flex; align-items:center; gap:10px; margin:25px 0 14px; padding:15px 18px; border:1px solid var(--line); border-radius:14px; background:#fff; }}
    .pulse {{ width:10px; height:10px; border-radius:50%; background:{'#dc5147' if failures else ('#1b9a6d' if total else '#99a69f')}; box-shadow:0 0 0 5px {'#fcebea' if failures else ('#e4f4ed' if total else '#eef1ef')}; }}
    .overall strong {{ font-size:15px; }}
    .overall span:last-child {{ margin-left:auto; color:var(--muted); font-size:13px; }}
    .metrics {{ display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:15px; }}
    .metric-card {{ min-width:0; padding:20px; border:1px solid var(--line); border-radius:16px; background:#fff; box-shadow:0 8px 28px #193b2e08; }}
    .metric-top,.metric-foot {{ display:flex; align-items:center; justify-content:space-between; gap:12px; }}
    .metric-top>span:first-child {{ font-weight:800; }}
    .metric-status {{ padding:4px 8px; border-radius:999px; background:#eef2f0; color:var(--muted); font-size:11px; font-weight:700; }}
    .success .metric-status {{ color:#116347; background:#e4f4ed; }}
    .danger .metric-status {{ color:#a8322c; background:#fcebea; }}
    .metric-value {{ margin-top:17px; font-size:38px; line-height:1; font-weight:800; letter-spacing:-.04em; }}
    .metric-value small {{ color:#9aa7a1; font-size:19px; font-weight:600; }}
    .metric-caption {{ min-height:24px; margin-top:8px; color:var(--muted); font-size:13px; }}
    .progress {{ height:5px; margin:17px 0 9px; overflow:hidden; border-radius:99px; background:#edf1ef; }}
    .progress span {{ display:block; height:100%; border-radius:inherit; background:linear-gradient(90deg,#2caa7d,#11694e); }}
    .danger .progress span {{ background:#d75b51; }}
    .metric-foot {{ color:var(--muted); font-size:12px; }} .metric-foot strong {{ color:var(--ink); }}
    .section-head {{ display:flex; justify-content:space-between; align-items:end; gap:16px; margin:37px 0 13px; }}
    h2 {{ margin:0; font-size:21px; letter-spacing:-.025em; }}
    .section-head p {{ margin:3px 0 0; color:var(--muted); font-size:13px; }}
    .table-wrap {{ overflow:hidden; border:1px solid var(--line); border-radius:14px; background:#fff; }}
    table {{ width:100%; border-collapse:collapse; text-align:left; }}
    th {{ padding:12px 16px; background:#f8faf9; color:#74827c; font-size:11px; letter-spacing:.08em; text-transform:uppercase; }}
    td {{ padding:14px 16px; border-top:1px solid #edf1ef; vertical-align:top; }}
    td:nth-child(2) {{ width:66%; }} td small {{ display:block; margin-top:3px; color:var(--muted); }}
    .category-pill,.result {{ display:inline-flex; padding:4px 8px; border-radius:99px; font-size:11px; font-weight:800; }}
    .category-pill.api {{ color:#315f9d; background:#eaf1fc; }} .category-pill.ui {{ color:#7541a5; background:#f2eafb; }} .category-pill.integration {{ color:#14745a; background:#e5f4ed; }}
    .result.passed {{ color:#116347; background:#e4f4ed; }} .result.failed {{ color:#a8322c; background:#fcebea; }} .result.skipped {{ color:#74620e; background:#fbf4d8; }}
    details {{ margin-top:8px; color:#a8322c; font-size:12px; }} summary {{ cursor:pointer; font-weight:700; }} pre {{ max-width:70vw; max-height:260px; overflow:auto; white-space:pre-wrap; color:#514d4d; font-size:11px; }}
    .empty {{ padding:30px; color:var(--muted); text-align:center; }}
    footer {{ display:flex; justify-content:space-between; gap:16px; margin-top:20px; color:var(--muted); font-size:12px; }}
    code {{ color:#315f9d; }}
    @media(max-width:720px) {{ main {{ padding:25px 16px 42px; }} .hero {{ align-items:start; flex-direction:column; margin-top:32px; }} .metrics {{ grid-template-columns:1fr; }} .overall {{ flex-wrap:wrap; }} .overall span:last-child {{ width:100%; margin-left:19px; }} .table-wrap {{ overflow-x:auto; }} table {{ min-width:600px; }} footer {{ flex-direction:column; }} }}
  </style>
</head>
<body>
  <main>
    <div class="topline">
      <div class="brand"><span class="brand-mark">✦</span> WAYFARER <span style="color:#819189">/ QUALITY</span></div>
      <span>Generated {html.escape(generated)}</span>
    </div>
    <section class="hero">
      <div><span class="eyebrow">Continuous quality · Run #{run_id}</span><h1>Test results at a glance.</h1><p>API, browser, and integrated service checks for the travel demo platform.</p></div>
      <a class="run-link" href="{run_url}">View workflow run ↗</a>
    </section>
    <div class="overall"><span class="pulse"></span><strong>{overall_status}</strong><span>Commit <code>{sha}</code></span></div>
    <section class="metrics" aria-label="Test category summaries">
      {''.join(summary_card(category, cases) for category in CATEGORIES)}
    </section>
    <section>
      <div class="section-head"><div><h2>Test case details</h2><p>{total} tests · {passed} passed · {failures} failed · {skipped} skipped</p></div></div>
      <div class="table-wrap">
        <table>
          <thead><tr><th>Type</th><th>Test case</th><th>Duration</th><th>Result</th></tr></thead>
          <tbody>{rows}</tbody>
        </table>
      </div>
    </section>
    <footer><span>Wayfarer · fictional travel data and mock-only payment tests</span><span>Workflow run {run_id} · <code>{sha}</code></span></footer>
  </main>
</body>
</html>
""",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
