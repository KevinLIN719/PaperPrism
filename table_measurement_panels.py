from itertools import groupby
import re

from table_centered_metrics import center

NUMBER = r"[+−-]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+−-]?\d+)?"
VALUE = re.compile(rf"(?:NaN|{NUMBER}(?:\s*±{NUMBER})?)\s*\*?")
UNSIGNED_PAIR = re.compile(rf"{NUMBER}\s+{NUMBER}")


def rows_of(words):
    rows = []
    for word in sorted(words, key=lambda w: w[1] + w[3]):
        if not rows or sum(word[1:4:2]) - sum(rows[-1][0][1:4:2]) > 10:
            rows.append([])
        rows[-1].append(word)
    return [sorted(row, key=lambda w: w[0]) for row in rows]


def fields(row):
    result = []
    for _, group in groupby(row, key=lambda w: w[5:7]):
        parts = list(group)
        result.append(
            (
                parts[0][0],
                min(w[1] for w in parts),
                parts[-1][2],
                max(w[3] for w in parts),
                " ".join(w[4] for w in parts),
            )
        )
    return result


def headers(parents, leaves, rules):
    if len(parents) != len(rules) or not 3 <= len(leaves) <= 32:
        return None
    names = [leaves[0][4]]
    if leaves[0][2] >= rules[0].x0:
        return None
    for parent, rule in zip(parents, rules):
        if abs(center(parent) - (rule.x0 + rule.x1) / 2) > 3:
            return None
        children = [w for w in leaves[1:] if rule.x0 <= center(w) <= rule.x1]
        if (
            not children
            or (parent[1] + parent[3]) / 2 >= rule.y0
            or any(
                (w[1] + w[3]) / 2 <= rule.y0 or w[0] < rule.x0 - 1 or w[2] > rule.x1 + 1
                for w in children
            )
        ):
            return None
        names.extend(f"{parent[4]} / {w[4]}" for w in children)
    if len(names) == len(leaves) == len(set(names)):
        return names


def panel(words, rules, offset):
    lines = rows_of(words)
    if len(lines) < 5:
        return None
    leaves = fields(lines[1])
    names = headers(fields(lines[0]), leaves, rules)
    if not names:
        return None
    records, issues = [], []
    data = [fields(line) for line in lines[2:]]
    if any(len(row) != len(names) for row in data):
        return None
    previous = max(row[0][2] for row in data)
    for i, leaf in enumerate(leaves[1:], 1):
        xs = [row[i][0] for row in data]
        right = max(row[i][2] for row in data)
        if (
            min(xs) <= previous
            or max(xs) - min(xs) > 2
            or not min(xs) - 2 <= center(leaf) <= right + 3
        ):
            return None
        previous = right
    for row, line in zip(data, lines[2:]):
        if len(row) != len(names) or abs(row[0][0] - leaves[0][0]) > 2:
            return None
        cells = [w[4] for w in row]
        if not any("±" in value for value in cells[1:]):
            return None
        for i, w in enumerate(row[1:], 1):
            if UNSIGNED_PAIR.fullmatch(w[4]):
                issues.append(f"第{offset + len(records) + 1}行 {names[i]}（{w[4]}）")
            elif not VALUE.fullmatch(w[4]):
                return None
        records.append(
            (
                cells,
                names,
                [
                    row[0][0],
                    min(w[1] for w in line),
                    row[-1][2],
                    max(w[3] for w in line),
                ],
            )
        )
    return records, issues


def detect(page, caption, others, minimum_y=0):
    rules = [
        r
        for draw in page.get_drawings()
        if (r := draw["rect"]).height < 1 and r.width >= 12 and r.y0 < caption[1]
    ]
    ends = [
        r
        for r in rules
        if caption[1] - r.y0 < 18
        and r.width >= 0.75 * (caption[2] - caption[0])
        and abs(r.x0 - caption[0]) < 12
    ]
    if len(ends) != 1:
        return None
    end = ends[0]
    floor = max(
        (b[3] for b in others if b[0] < end.x1 and b[2] > end.x0 and b[3] < end.y0),
        default=minimum_y,
    )
    full = sorted(
        (
            r
            for r in rules
            if floor < r.y0 <= end.y0
            and abs(r.x0 - end.x0) < 1
            and abs(r.x1 - end.x1) < 1
        ),
        key=lambda r: r.y0,
    )
    bands = []
    for top, bottom in zip(full, full[1:]):
        inner = sorted(
            (
                r
                for r in rules
                if top.y0 < r.y0 < bottom.y0 and end.x0 <= r.x0 and r.x1 <= end.x1
            ),
            key=lambda r: r.x0,
        )
        if (
            len(inner) >= 2
            and bottom.y0 - top.y0 < 48
            and all(
                a.x1 < b.x0 and abs(a.y0 - b.y0) < 1 for a, b in zip(inner, inner[1:])
            )
        ):
            bands.append((top.y0, inner))
    if not bands:
        return None
    box = [end.x0 - 1, bands[0][0] - 1, end.x1 + 1, end.y0 + 1]
    if any(
        b[0] < box[2] and b[2] > box[0] and b[1] < box[3] and b[3] > box[1]
        for b in others
    ):
        return None
    words = page.get_text("words", clip=box, flags=0)
    if not any("±" in w[4] for w in words) or any("�" in w[4] for w in words):
        return None
    records, issues = [], []
    first = []
    for (y, group), stop in zip(bands, [b[0] for b in bands[1:]] + [end.y0]):
        result = panel(
            [w for w in words if y <= (w[1] + w[3]) / 2 < stop], group, len(records)
        )
        if not result:
            return None
        rows, alerts = result
        if records and [r[0][0] for r in rows] != [r[0][0] for r in first]:
            return None
        if not records:
            first = rows
        records.extend(rows)
        issues.extend(alerts)
    return box, records, issues


def read(page, item, normalize):
    if not item.get("measurement_panels"):
        return None
    cap = [
        v * (page.rect.width if i % 2 == 0 else page.rect.height)
        for i, v in enumerate(item["caption_bounds"])
    ]
    data = detect(page, cap, [], item["regions"][0]["bounds"][1] * page.rect.height)
    if not data:
        return None
    box, records, issues = data
    warning = (
        "、".join(issues) + " 原文两个数字间未见运算符，按原样保留，请核对。"
        if issues
        else ""
    )
    rows = []
    baseline = ""
    for cells, names, bounds in records:
        row = dict(
            cells=cells, header=names, page=item["page"], bounds=normalize(bounds, page)
        )
        if not cells[0].startswith("+"):
            baseline = cells[0]
        elif baseline:
            row["section"] = baseline
            if len(rows) and rows[-1]["cells"][0] == baseline:
                rows[-1]["section"] = baseline
        rows.append(row)
    return dict(
        idx=item["idx"],
        page=item["page"],
        caption=item["caption"],
        bounds=normalize(box, page),
        extraction="native_measurement_panels",
        warning=warning,
        header=records[0][1],
        rows=rows,
    )
