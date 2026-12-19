import re

from table_centered_metrics import center
from table_dense_settings import aligned
from table_measurement_panels import fields, rows_of
from table_nested_bands import nested
from table_checklist_bands import checklist


def mid(word):
    return (word[1] + word[3]) / 2


def circled(chars):
    digits = sorted((c for c in chars if re.fullmatch("[1-9]", c[4])), key=center)
    rings = [c for c in chars if c[4] == "\u20dd"]
    if not digits or len(digits) != len(rings) or len(chars) != len(digits) * 2:
        return None
    if any(a[2] >= b[0] for a, b in zip(digits, digits[1:])):
        return None
    result = []
    for d in digits:
        hits = [
            r
            for r in rings
            if r[0] <= d[0]
            and r[2] >= d[2]
            and abs(mid(r) - mid(d)) < 1
            and abs(center(r) - center(d)) < 1
        ]
        if len(hits) != 1:
            return None
        rings.remove(hits[0])
        result.append(chr(0x245F + int(d[4])))
    return "".join(result)


def numbered_band(words, marks, head):
    group = [w for w in words if w[2] < head[1][0] - 2]
    text = [w for w in words if w[0] >= head[1][0] - 2 and w[2] < head[2][0] - 2]
    if not group or len(group) + len(text) != len(words) or len(rows_of(group)) != 1:
        return None
    if (
        abs((min(w[0] for w in group) + max(w[2] for w in group)) / 2 - center(head[0]))
        > 3
    ):
        return None
    title = " ".join(w[4] for w in sorted(group))
    rows = []
    prefix = None
    pending = list(marks)
    for line in rows_of(text):
        if abs(line[0][0] - head[1][0]) > 2:
            return None
        value = " ".join(w[4] for w in line)
        match = re.match(r"^([A-Z])\s*(\d{1,3})\s*\.\s+\S", value)
        if match:
            if prefix is None:
                prefix = match[1]
            if prefix != match[1] or int(match[2]) != len(rows) + 1:
                return None
            symbols = [c for c in pending if abs(mid(c) - mid(line[0])) <= 2]
            label = circled(symbols)
            if not label:
                return None
            for c in symbols:
                pending.remove(c)
            rows.append(([title, value, label], list(line) + symbols))
        elif rows and not re.match(r"^[A-Z]\s*\d+\s*\.", value):
            rows[-1][0][1] += "\n" + value
            rows[-1][1].extend(line)
        else:
            return None
    return rows if rows and not pending else None


def numbered_lists(page, box, rules, words):
    head = fields(sorted((w for w in words if mid(w) < rules[1]), key=lambda w: w[0]))
    if len(head) != 3 or len(rows_of(head)) != 1 or len({h[4] for h in head}) != 3:
        return None
    if not any("\u20dd" in w[4] for w in words):
        return None
    edge = head[2][0] - 2
    markers = []
    for b in page.get_text("rawdict", clip=box, flags=0)["blocks"]:
        for line in b.get("lines", []):
            for s in line["spans"]:
                for c in s["chars"]:
                    char = (*c["bbox"], c["c"])
                    if (
                        not char[4].isspace()
                        and char[0] >= edge
                        and mid(char) > rules[1]
                    ):
                        markers.append(char)
    records = []
    for lo, hi in zip(rules[1:], rules[2:]):
        band = [w for w in words if lo < mid(w) < hi and w[0] < edge]
        marks = [c for c in markers if lo < mid(c) < hi]
        rows = numbered_band(band, marks, head)
        if not rows:
            return None
        records.extend(rows)
    return [h[4] for h in head], records, "native_numbered_lists"


def stacked_header(words, rules):
    if len(rules) < 2 or any(
        a.x1 >= b.x0 or abs(a.y0 - b.y0) > 1 for a, b in zip(rules, rules[1:])
    ):
        return None
    parts = fields(sorted(words, key=lambda w: (w[5], w[6], w[0])))
    plain = []
    for word in sorted(parts, key=center):
        if word[2] >= rules[0].x0:
            continue
        if not plain or center(word) - center(plain[-1][0]) > 2:
            plain.append([])
        plain[-1].append(word)
    if len(plain) < 2 or any(len(group) > 2 for group in plain):
        return None
    leaves = []
    for group in plain:
        group.sort(key=mid)
        if len(group) == 2 and mid(group[1]) - mid(group[0]) < 4:
            return None
        leaves.append(
            (
                min(w[0] for w in group),
                max(w[2] for w in group),
                " ".join(w[4] for w in group),
            )
        )
    used = sum(map(len, plain))
    for rule in rules:
        group = sorted(w for w in parts if rule.x0 - 1 <= w[0] and w[2] <= rule.x1 + 1)
        high = [w for w in group if mid(w) < rule.y0]
        low = [w for w in group if mid(w) > rule.y0]
        if (
            len(high) != 1
            or not low
            or abs(center(high[0]) - (rule.x0 + rule.x1) / 2) > 4
        ):
            return None
        used += 1 + len(low)
        leaves.extend((w[0], w[2], high[0][4] + " / " + w[4]) for w in low)
    if used != len(parts) or any(a[1] >= b[0] for a, b in zip(leaves, leaves[1:])):
        return None
    if len({h[2] for h in leaves}) == len(leaves):
        return leaves


def repeated_metrics(strokes, rules, words):
    lines = sorted(
        (r for r in strokes if rules[0] < r.y0 < rules[1]), key=lambda r: r.x0
    )
    if not lines:
        return None
    head = stacked_header([w for w in words if mid(w) < rules[1]], lines)
    if not head or not 5 <= len(head) <= 24:
        return None
    records = []
    labels = []
    baseline = None
    for lo, hi in zip(rules[1:], rules[2:]):
        rows = [fields(r) for r in rows_of([w for w in words if lo < mid(w) < hi])]
        if (
            len(rows) < 3
            or len(rows[0]) != len(head)
            or any(len(r) != len(head) - 1 for r in rows[1:])
        ):
            return None
        label = rows[0].pop(0)
        if abs(label[0] - head[0][0]) > 2 or label[2] >= min(r[0][0] for r in rows):
            return None
        labels.append(label[4])
        keys = [r[0][4] for r in rows]
        if baseline is None:
            baseline = keys
        if keys != baseline:
            return None
        columns = list(zip(*rows))
        for col, (left, right, _) in zip(columns, head[1:]):
            if (
                not aligned(col)
                or max(w[2] for w in col) <= left
                or min(w[0] for w in col) >= right
            ):
                return None
        if any(
            max(w[2] for w in a) >= min(w[0] for w in b)
            for a, b in zip(columns, columns[1:])
        ):
            return None
        for row in rows:
            if any(
                not re.fullmatch(
                    r"(?:[+−-]?\d+(?:,\d{3})*(?:\.\d+)?%?|/[∗*]?|[-–—])", w[4]
                )
                for w in row[1:]
            ):
                return None
            records.append(([label[4]] + [w[4] for w in row], row))
    if len(set(labels)) == len(labels):
        return [h[2] for h in head], records, "native_repeated_metrics"


def detect(page, region, cap, others=(), limit_y=None):
    x0, y0, x1, y1 = region
    if not 0 <= y0 - cap[3] <= 22 or x1 - x0 < 160:
        return None
    limit = min(
        (b[1] for b in others if b[1] > cap[3] and b[0] < x1 and b[2] > x0),
        default=page.rect.height,
    )
    if limit_y is not None:
        limit = min(limit, limit_y)
    strokes = [
        r
        for obj in page.get_drawings()
        if (r := obj["rect"]).height <= 1
        and y0 - 3 <= r.y0 < limit
        and r.x0 >= x0 - 3
        and r.x1 <= x1 + 3
        and r.width > 12
    ]
    rules = sorted(
        {r.y0 for r in strokes if abs(r.x0 - x0) <= 3 and abs(r.x1 - x1) <= 3}
    )
    if (
        not 4 <= len(rules) <= 32
        or abs(rules[0] - y0) > 3
        or not 9 < rules[1] - rules[0] < 45
        or rules[-1] < y1 - 3
    ):
        return None
    box = [x0, rules[0], x1, rules[-1]]
    words = page.get_text("words", clip=box, flags=0)
    if not words or any("\ufffd" in w[4] or mid(w) in rules for w in words):
        return None
    result = (
        numbered_lists(page, box, rules, words)
        or (
            repeated_metrics(strokes, rules, words)
            if any(rules[1] < r.y0 < rules[-1] and r.x0 > x0 + 3 for r in strokes)
            else None
        )
        or nested(page, box, strokes, rules, words)
        or checklist(rules, words)
    )
    if result:
        return box, *result


def read(page, item, normalize):
    if not item.get("grouped_bands") or len(item["regions"]) != 1:
        return None

    def rect(values):
        return [
            v * (page.rect.width if i % 2 == 0 else page.rect.height)
            for i, v in enumerate(values)
        ]

    region = rect(item["regions"][0]["bounds"])
    result = detect(page, region, rect(item["caption_bounds"]), limit_y=region[3] + 0.1)
    if not result:
        return None
    box, header, records, kind = result
    rows = []
    for cells, parts in records:
        bounds = [
            box[0],
            max(box[1], min(w[1] for w in parts)),
            box[2],
            min(box[3], max(w[3] for w in parts)),
        ]
        rows.append(
            dict(cells=cells, page=item["page"], bounds=normalize(bounds, page))
        )
    return dict(
        idx=item["idx"],
        page=item["page"],
        caption=item["caption"],
        bounds=normalize(box, page),
        extraction=kind,
        header=header,
        rows=rows,
        warning="首列按横线分组展开，请对照原页核对。",
    )
