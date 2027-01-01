from __future__ import annotations

import argparse
import html
import os
from pathlib import Path
from xml.etree import ElementTree


def parse_junit(path: Path) -> dict[str, object]:
    try:
        root = ElementTree.parse(path).getroot()
    except (ElementTree.ParseError, OSError):
        return {"name": path.stem, "tests": 0, "failures": 0, "errors": 0,
                "skipped": 0, "status": "Missing or invalid"}

    suites = [root] if root.tag.endswith("testsuite") else list(root)
    totals = {"tests": 0, "failures": 0, "errors": 0, "skipped": 0}
    for suite in suites:
        if not suite.tag.endswith("testsuite"):
            continue
        for key in totals:
            totals[key] += int(suite.attrib.get(key, 0))

    status = "Passed" if totals["failures"] == 0 and totals["errors"] == 0 else "Failed"
    return {"name": path.stem, **totals, "status": status}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    parser.add_argument("--run-url", required=True)
    parser.add_argument("source")
    args = parser.parse_args()

    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    source = Path(args.source)

    reports: list[dict[str, object]] = []
    for xml_path in sorted(source.rglob("*.xml")):
        report = parse_junit(xml_path)
        report["name"] = xml_path.stem.replace("-", " ").title()
        reports.append(report)

    frontend_status = source / "frontend.status"
    if frontend_status.exists():
        code = frontend_status.read_text(encoding="utf-8").strip()
        reports.append({
            "name": "Frontend",
            "tests": "See Vitest JUnit",
            "failures": 0 if code == "0" else 1,
            "errors": 0,
            "skipped": 0,
            "status": "Passed" if code == "0" else "Failed",
        })

    rows = []
    for report in reports:
        status = str(report["status"])
        badge_class = "passed" if status == "Passed" else "failed"
        rows.append(
            "<tr>"
            f"<td>{html.escape(str(report['name']))}</td>"
            f"<td>{html.escape(str(report['tests']))}</td>"
            f"<td>{html.escape(str(report['failures']))}</td>"
            f"<td>{html.escape(str(report['errors']))}</td>"
            f"<td>{html.escape(str(report['skipped']))}</td>"
            f"<td><span class=\"status {badge_class}\">{html.escape(status)}</span></td>"
            "</tr>"
        )

    run_url = html.escape(args.run_url, quote=True)
    run_id = html.escape(os.environ.get("GITHUB_RUN_NUMBER", "local"))
    sha = html.escape(os.environ.get("GITHUB_SHA", ""))

    (output / "index.html").write_text(
        f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Travel App CI Test Results</title>
  <style>
    body {{ font-family: system-ui, sans-serif; margin: 0; background: #f6f8fa; color: #24292f; }}
    main {{ max-width: 960px; margin: 40px auto; padding: 0 20px; }}
    .card {{ background: white; border: 1px solid #d0d7de; border-radius: 8px; padding: 24px; }}
    table {{ border-collapse: collapse; width: 100%; margin-top: 20px; }}
    th, td {{ border-bottom: 1px solid #d8dee4; padding: 12px; text-align: left; }}
    th {{ background: #f6f8fa; }}
    .status {{ border-radius: 999px; padding: 4px 10px; font-weight: 700; }}
    .passed {{ background: #dafbe1; color: #116329; }}
    .failed {{ background: #ffebe9; color: #cf222e; }}
  </style>
</head>
<body>
  <main>
    <div class="card">
      <h1>Travel App CI Test Results</h1>
      <p>Run #{run_id} &middot; Commit <code>{sha[:12]}</code></p>
      <p><a href="{run_url}">View GitHub Actions run</a></p>
      <table>
        <thead><tr><th>Suite</th><th>Tests</th><th>Failures</th><th>Errors</th><th>Skipped</th><th>Status</th></tr></thead>
        <tbody>{''.join(rows) or '<tr><td colspan="6">No test reports found</td></tr>'}</tbody>
      </table>
    </div>
  </main>
</body>
</html>
""",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
