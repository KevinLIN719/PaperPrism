"""Compare two evaluate_pdf_catalogue reports by PDF digest and stable item ID."""

import argparse
import json
from pathlib import Path


def index(records, key):
    result = {}
    for record in records:
        value = record[key]
        if value in result:
            raise ValueError(f"Duplicate {key}: {value}")
        result[value] = record
    return result


def bounds(item):
    return sorted(
        (region["page"], *(round(v, 6) for v in region["bounds"]))
        for region in item["regions"]
    )


def compare(before, after):
    old = index(before["papers"], "sha256")
    new = index(after["papers"], "sha256")
    result = {
        "removed_papers": sorted(old[k]["path"] for k in old.keys() - new.keys()),
        "added_papers": sorted(new[k]["path"] for k in new.keys() - old.keys()),
        "compared_papers": 0,
        "unchanged_items": 0,
        "errors": [],
        "changes": [],
    }
    for digest in sorted(old.keys() & new.keys()):
        a, b = old[digest], new[digest]
        if "error" in a or "error" in b:
            result["errors"].append(b["path"])
            continue
        result["compared_papers"] += 1
        left, right = index(a["items"], "id"), index(b["items"], "id")
        for key in sorted(left.keys() | right.keys()):
            previous, current = left.get(key), right.get(key)
            item = current or previous
            changes = []
            if previous is None:
                changes.append("added")
            elif current is None:
                changes.append("removed")
            else:
                for field in (
                    "page",
                    "label",
                    "rotation",
                    "caption",
                    "caption_bounds",
                    "continuation_ids",
                ):
                    if previous.get(field) != current.get(field):
                        changes.append(field)
                if bounds(previous) != bounds(current):
                    if not current["regions"]:
                        changes.append("lost_region")
                    elif not previous["regions"]:
                        changes.append("new_region")
                    else:
                        changes.append("bounds")
            if not changes:
                result["unchanged_items"] += 1
                continue
            result["changes"].append(
                {
                    "paper": b["path"],
                    "id": key,
                    "label": item["label"],
                    "page": item["page"],
                    "fields": changes,
                    "before": bounds(previous) if previous else [],
                    "after": bounds(current) if current else [],
                }
            )
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = compare(
        *(json.loads(p.read_text(encoding="utf8")) for p in (args.before, args.after))
    )
    report = json.dumps(result, ensure_ascii=False, indent=2)
    if args.output:
        if args.output.resolve() in (args.before.resolve(), args.after.resolve()):
            parser.error("Choose an output path separate from both inputs")
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(report, encoding="utf8")
        print(
            f"{result['compared_papers']} papers, {len(result['changes'])} changed entries"
        )
    else:
        print(report)
    return int(
        bool(
            result["errors"]
            or not result["compared_papers"]
            or result["removed_papers"]
            or any(
                set(c["fields"]) & {"removed", "lost_region"} for c in result["changes"]
            )
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
