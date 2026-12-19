"""Structural checks on a PDF manifest. The default sample is a development set."""

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import figure_catalogue
import m1_parse
import table_reader


def valid(bounds):
    return (
        isinstance(bounds, (list, tuple))
        and len(bounds) == 4
        and all(0 <= bounds[i] < bounds[i + 2] <= 1 for i in (0, 1))
    )


def inspect_segment(segment):
    findings = set()
    rows = segment["rows"]
    if not rows:
        return ["no_rows", segment["issue"]] if segment.get("issue") else ["no_rows"]
    box = segment.get("bounds")
    if not valid(box):
        findings.add("invalid_table")
    for record in rows:
        bounds = record.get("bounds")
        if not valid(bounds) or record.get("page") != segment["page"]:
            findings.add("invalid_row")
        elif valid(box) and any(
            bounds[i] < box[i] - 0.002 or bounds[i + 2] > box[i + 2] + 0.002
            for i in (0, 1)
        ):
            findings.add("outside_table")
        cells = record["cells"]
        header = record.get("header", segment["header"])
        if not header:
            findings.add("missing_header")
        elif len(cells) != len(header):
            findings.add("column_count")
        if not any(str(c or "").strip() for c in cells):
            findings.add("empty_row")
        if any("\ufffd" in str(c) for c in [*header, *cells]):
            findings.add("unknown_glyph")
        if sum("\n" in str(c) for c in cells) >= 2:
            findings.add("multiline")
    return sorted(findings)


def validate_cases(cases, development=None):
    if not cases:
        raise ValueError("Empty evaluation manifest")
    known = {case["sha256"] for case in development or []}
    seen = set()
    for case in cases:
        digest = case["sha256"]
        if digest in seen:
            raise ValueError(f"Duplicate PDF in evaluation: {case['path']}")
        if digest in known:
            raise ValueError(f"PDF already in the development sample: {case['path']}")
        seen.add(digest)


def shape_changes(records, expected):
    """Compare the shape of previously readable segments, including lost rows."""
    by_key = {(r["number"], r["page"]): r for r in records}
    changes = []
    for number, page, rows, cells in expected:
        record = by_key.get((number, page))
        actual = [record["rows"], record.get("cells", 0)] if record else None
        if actual != [rows, cells]:
            changes.append(
                {
                    "number": number,
                    "page": page,
                    "expected": [rows, cells],
                    "actual": actual,
                }
            )
    return changes


def cell_changes(segment, anchors):
    """Check one-based row and column against the effective panel heading and value."""
    changes = []
    for row, column, heading, value in anchors:
        if row < 1 or column < 1:
            raise ValueError("Cell coordinates must be positive")
        records = segment["rows"]
        record = records[row - 1] if row <= len(records) else None
        actual = None
        if record:
            names = record.get("header", segment["header"])
            if column <= min(len(names), len(record["cells"])):
                actual = [names[column - 1], record["cells"][column - 1]]
        if actual != [heading, value]:
            changes.append(
                dict(row=row, column=column, expected=[heading, value], actual=actual)
            )
    return changes


def run_case(case):
    pdf = ROOT / case["path"]
    if hashlib.sha256(pdf.read_bytes()).hexdigest() != case["sha256"]:
        raise ValueError(f"Source differs from manifest: {pdf.name}")
    parsed = {"paras": m1_parse.parse_pdf(str(pdf))}
    tables = [
        it for it in figure_catalogue.catalogue(pdf, parsed) if it["kind"] == "table"
    ]
    expected = Counter(map(tuple, case["baseline"]))
    for number, page, reason in case.get("excluded", []):
        if not reason.strip() or expected[number, page] != 1:
            raise ValueError(f"Invalid reviewed exclusion in {pdf.name}")
        del expected[number, page]
    actual = Counter((it["number"], it["page"]) for it in tables)
    anchors = {}
    for number, page, cells in case.get("anchors", []):
        if expected[number, page] != 1 or (number, page) in anchors or not cells:
            raise ValueError(f"Invalid cell reference in {pdf.name}")
        anchors[number, page] = cells
    records = []
    for item in tables:
        record = {
            "number": item["number"],
            "page": item["page"],
            "located": bool(item["regions"]),
        }
        try:
            result = table_reader.read_table(pdf, parsed, item_id=item["id"])
            segment = next(s for s in result["segments"] if s["item_id"] == item["id"])
            checks = anchors.get((item["number"], item["page"]), [])
            record.update(
                checked_cells=len(checks),
                cell_changes=cell_changes(segment, checks),
                rows=len(segment["rows"]),
                cells=sum(len(row["cells"]) for row in segment["rows"]),
                flags=inspect_segment(segment),
                extraction=segment.get("extraction"),
                warning=bool(segment.get("warning")),
            )
        except (ValueError, RuntimeError, StopIteration) as exc:
            record.update(rows=0, flags=["error"], error=str(exc))
        records.append(record)
    return {
        "paper": pdf.name,
        "excluded": case.get("excluded", []),
        "shape_changes": shape_changes(records, case.get("shapes", [])),
        "missing": list((expected - actual).elements()),
        "extra": list((actual - expected).elements()),
        "records": records,
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", default="test-results/reading-validation/holdout.json")
    cli.add_argument(
        "--manifest",
        type=Path,
        help="Evaluate another manifest and reject overlap with the default six PDFs",
    )
    cli.add_argument(
        "--strict",
        action="store_true",
        help="Fail on label drift or structural issues in extracted rows",
    )
    opts = cli.parse_args()
    default = ROOT / "tools/fixtures/table_holdout.json"
    manifest = (ROOT / opts.manifest).resolve() if opts.manifest else default
    cases = json.loads(manifest.read_text(encoding="utf8"))
    validate_cases(
        cases,
        json.loads(default.read_text(encoding="utf8")) if manifest != default else None,
    )
    dest = ROOT / opts.output
    dest.parent.mkdir(parents=True, exist_ok=True)
    results = []
    for case in cases:
        result = run_case(case)
        results.append(result)
        print(
            result["paper"],
            len(result["records"]),
            sum(r["rows"] > 0 for r in result["records"]),
            flush=True,
        )
    records = [r for paper in results for r in paper["records"]]
    flags = Counter(f for r in records for f in r["flags"])
    summary = {
        "tables": len(records),
        "located": sum(r["located"] for r in records),
        "nonempty": sum(r["rows"] > 0 for r in records),
        "rows": sum(r["rows"] for r in records),
        "cells": sum(r.get("cells", 0) for r in records),
        "missing": sum(len(p["missing"]) for p in results),
        "extra": sum(len(p["extra"]) for p in results),
        "shape_changes": sum(len(p["shape_changes"]) for p in results),
        "checked_cells": sum(r.get("checked_cells", 0) for r in records),
        "cell_changes": sum(len(r.get("cell_changes", [])) for r in records),
        "flags": dict(flags),
    }
    dest.write_text(
        json.dumps(
            {
                "manifest_sha256": hashlib.sha256(manifest.read_bytes()).hexdigest(),
                "sample": "development" if manifest == default else "custom",
                "summary": summary,
                "results": results,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf8",
    )
    print(summary)
    failed = any(flags[f] for f in ("error", "invalid_row", "invalid_table"))
    if opts.strict:
        failed |= bool(
            summary["missing"]
            or summary["extra"]
            or summary["shape_changes"]
            or summary["cell_changes"]
            or any(r["rows"] and r["flags"] for r in records)
        )
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
