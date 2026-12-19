import re

from table_centered_metrics import center
from table_measurement_panels import rows_of

POWER = str.maketrans("0123456789−-+", "⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁻⁺")


def line_text(spans):
    if not spans or spans[0]["size"] <= 0:
        return None
    parts = []
    base = spans[0]
    for span in spans:
        value = span["text"]
        shift = (span["origin"][1] - base["origin"][1]) / base["size"]
        if span["flags"] & 1:
            if shift > -0.15 or not re.fullmatch(r"[0123456789−+\-]+", value):
                return None
            value = value.translate(POWER)
        elif shift < -0.15:
            return None
        elif shift > 0.13 and span["size"] < base["size"] * 0.85:
            if not re.fullmatch(r"[a-zA-Z0-9]+", value):
                return None
            value = "_" + value
        parts.append(value)
    return " ".join("".join(parts).split())


def aligned(column):
    for anchor in (lambda w: w[0], center, lambda w: w[2]):
        xs = list(map(anchor, column))
        if max(xs) - min(xs) < 1.5:
            return True
    return False


def wrap_labels(lines):
    rows = []
    for line in lines:
        if len(line) != 1:
            rows.append(line)
            continue
        if not rows or len(rows[-1]) < 2:
            return None
        label = rows[-1][0]
        tail = line[0]
        if (
            "\n" in label[4]
            or not (
                re.fullmatch(r"(?:19|20)\d{2}", tail[4])
                or (
                    ")" in tail[4]
                    and re.search(r"\([A-Za-z0-9+ ]+\)", label[4] + " " + tail[4])
                )
            )
            or abs(center(label) - center(tail)) > 1
            or tail[2] >= rows[-1][1][0]
            or not -3 <= tail[1] - label[3] <= 3
        ):
            return None
        rows[-1][0] = (
            min(label[0], tail[0]),
            label[1],
            max(label[2], tail[2]),
            tail[3],
            label[4] + "\n" + tail[4],
        )
    return rows


def grid(head, body, *, allow_narrow=False):
    rows = wrap_labels(rows_of(body)) if allow_narrow else rows_of(body)
    if (
        not rows
        or not 4 <= len(rows) <= 200
        or not (3 if allow_narrow else 5) <= len(rows[0]) <= 24
    ):
        return None
    if any(len(row) != len(rows[0]) for row in rows):
        return None
    columns = list(zip(*rows))
    if any(not aligned(col) for col in columns):
        return None
    if any(not any(re.search(r"\d", w[4]) for w in row[1:]) for row in rows):
        return None
    limits = [(min(w[0] for w in col), max(w[2] for w in col)) for col in columns]
    if any(a[1] + 1 >= b[0] for a, b in zip(limits, limits[1:])):
        return None
    headings = [[] for _ in columns]
    for word in sorted(head, key=lambda w: w[1]):
        hits = [
            i
            for i, (lo, hi) in enumerate(limits)
            if lo - 2 <= center(word) <= hi + 2
            or word[0] <= (lo + hi) / 2 <= word[2]
            or (allow_narrow and (abs(word[0] - lo) < 1 or abs(word[2] - hi) < 1))
        ]
        if len(hits) != 1:
            return None
        headings[hits[0]].append(word)
    if any(not 1 <= len(group) <= (3 if allow_narrow else 2) for group in headings):
        return None
    if any(
        len(group) >= 2
        and (
            not aligned(group) or any(b[1] - a[1] < 4 for a, b in zip(group, group[1:]))
        )
        for group in headings
    ):
        return None
    names = [
        re.sub(r"(?<=\w)-\n(?=\w)", "-", "\n".join(w[4] for w in group)).replace(
            "\n", " "
        )
        for group in headings
    ]
    if allow_narrow and len(names) % 2 == 0:
        half = len(names) // 2
        keys = ["".join(name.split()) for name in names]
        if keys[:half] == keys[half:] and all(
            re.fullmatch(r"\d+(?:\.\d+)?%", row[i][4])
            for row in rows
            for i in (half - 1, -1)
        ):
            names = names[:half]
            rows = [row[:half] for row in rows] + [row[half:] for row in rows]
    if len(set(names)) != len(names) or not all(
        re.search(r"[^\W\d_]", name) for name in names
    ):
        return None
    return names, rows


def grouped(head, body, rules):
    labels, data = [], []
    for lo, hi in zip(rules[1:], rules[2:]):
        band = sorted(w for w in body if lo < (w[1] + w[3]) / 2 < hi)
        if len(band) < 7:
            return None
        label = band[0]
        rows = rows_of(band[1:])
        if len(rows) < 2 or label[2] + 2 >= band[1][0]:
            return None
        if abs((label[1] + label[3]) / 2 - (lo + hi) / 2) > max(3, (hi - lo) * 0.05):
            return None
        labels.append(label)
        for row in rows:
            # A repeated label belongs in the cell, while the source jump
            # stays on the physical data line.
            data.append([(label[0], row[0][1], label[2], row[0][3], label[4]), *row])
    if not aligned(labels) or len({w[4] for w in labels}) != len(labels):
        return None
    if not 4 <= len(data[0]) <= 16 or any(len(row) != len(data[0]) for row in data):
        return None
    if not all(any(re.search(r"\d", cell[4]) for cell in row[1:]) for row in data):
        return None
    columns = list(zip(*data))
    if not all(aligned(col) for col in columns):
        return None
    if any(
        max(a[2] for a in left) >= min(b[0] for b in right)
        for left, right in zip(columns, columns[1:])
    ):
        return None
    headings = sorted(head)
    missing = len(columns) - len(headings)
    if missing not in (0, 2) or len(headings) < 2 or len(rows_of(head)) != 1:
        return None
    if missing and not all(h[4].endswith(("↑", "↓")) for h in headings):
        return None
    if any(not aligned([h, *col]) for h, col in zip(headings, columns[missing:])):
        return None
    names = [h[4] for h in headings]
    if len(names) == len(set(names)):
        return [""] * missing + names, data


def locate(page, cap, others):
    lines = [
        r
        for draw in page.get_drawings()
        if (r := draw["rect"]).height < 1 and r.width > 100 and r.y0 < cap[1]
    ]
    ends = [
        r
        for r in lines
        if cap[1] - r.y0 < 16 and abs(r.x0 + r.x1 - cap[0] - cap[2]) < 10
    ]
    if len(ends) != 1:
        return None
    end = ends[0]
    floor = max(
        (b[3] for b in others if b[3] < cap[1] and b[0] < end.x1 and b[2] > end.x0),
        default=0,
    )
    ys = sorted(
        r.y0
        for r in lines
        if floor < r.y0 <= end.y0 and abs(r.x0 - end.x0) < 1 and abs(r.x1 - end.x1) < 1
    )
    if not 3 <= len(ys) <= 32 or not 8 < ys[1] - ys[0] < 36:
        return None
    box = [end.x0, ys[0], end.x1, end.y0]
    if any(
        b[0] < box[2] and b[2] > box[0] and b[1] < box[3] and b[3] > box[1]
        for b in others
    ):
        return None
    if page.get_text("words", clip=(end.x0, end.y0, end.x1, cap[1]), flags=0):
        return None
    if extract(page, box, ys, True):
        return box


def read(page, item, normalize):
    if len(item["regions"]) != 1:
        return None
    box = [
        v * (page.rect.width if i % 2 == 0 else page.rect.height)
        for i, v in enumerate(item["regions"][0]["bounds"])
    ]
    rules = sorted(
        r.y0
        for draw in page.get_drawings()
        if (r := draw["rect"]).height < 1
        and box[1] - 0.01 <= r.y0 <= box[3] + 0.01
        and abs(r.x0 - box[0]) < 3
        and abs(r.x1 - box[2]) < 3
    )
    if not 3 <= len(rules) <= 32 or rules[0] - box[1] > 3 or box[3] - rules[-1] > 3:
        return None
    result = extract(page, box, rules, item.get("dense_grid", False))
    if not result:
        return None
    header, lines = result
    result = segment(page, item, normalize, box, header, lines)
    if len(rules) > 3:
        result["extraction"] = "native_grouped_settings"
        result["warning"] = "首列按横线分组展开，请核对原页。"
        if not header[0]:
            result["warning"] += "原表前两列没有列名，按列号展示。"
    return result


def extract(page, box, rules, allow_narrow):
    head, body = [], []
    for block in page.get_text("dict", clip=box, flags=0)["blocks"]:
        for line in block.get("lines", []):
            if line["dir"] != (1, 0):
                return None
            value = line_text(line["spans"])
            if not value or "�" in value:
                return None
            bounds = line["bbox"]
            mid = (bounds[1] + bounds[3]) / 2
            if not rules[0] < mid < rules[-1] or mid in rules:
                return None
            (head if mid < rules[1] else body).append((*bounds, value))
    if len(rules) > 3:
        return grouped(head, body, rules)
    return grid(head, body, allow_narrow=allow_narrow)


def segment(page, item, normalize, box, header, lines):
    rows = [
        dict(
            cells=[w[4] for w in line],
            page=item["page"],
            bounds=normalize(
                [
                    line[0][0],
                    min(w[1] for w in line),
                    line[-1][2],
                    max(w[3] for w in line),
                ],
                page,
            ),
        )
        for line in lines
    ]
    return dict(
        idx=item["idx"],
        page=item["page"],
        caption=item["caption"],
        bounds=normalize(box, page),
        extraction="native_dense_settings",
        warning="",
        header=header,
        rows=rows,
    )
