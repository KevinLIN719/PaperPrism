from collections import defaultdict
import re

import m1_parse


NUMBER = re.compile(
    r"(?:[-+−]?(?:\d+(?:\.\d+)?|\.\d+)(?:[kKMG%]|/\d+(?:\.\d+)?)?|[-−–])"
)
CHECK = {"✓", "✔", "✗", "✘"}


def center(word):
    return (word[0] + word[2]) / 2


def lines(words):
    result = []
    for word in sorted(words, key=lambda w: (w[1] + w[3], w[0])):
        if not result or word[1] + word[3] - sum(result[-1][0][1:4:2]) > 6:
            result.append([])
        result[-1].append(word)
    return [sorted(row, key=lambda w: w[0]) for row in result]


def header_names(rows):
    if not 1 <= len(rows) <= 2:
        return None
    leaves = rows[-1]
    if not 5 <= len(leaves) <= 24 or any(
        center(b) - center(a) < 14 for a, b in zip(leaves, leaves[1:])
    ):
        return None
    names = [w[4] for w in leaves]
    if len(rows) == 1:
        return names
    parents = defaultdict(list)
    for word in rows[0]:
        parents[word[5:7]].append(word)
    covered = set()
    for group in parents.values():
        midpoint = (group[0][0] + group[-1][2]) / 2
        spans = [
            (i, j)
            for i in range(len(leaves))
            for j in range(i, len(leaves))
            if abs((center(leaves[i]) + center(leaves[j])) / 2 - midpoint) < 3
            and not covered.intersection(range(i, j + 1))
            and (i == 0 or center(leaves[i - 1]) < group[0][0])
            and (j + 1 == len(leaves) or group[-1][2] < center(leaves[j + 1]))
        ]
        if len(spans) != 1:
            return None
        a, b = spans[0]
        for n in range(a, b + 1):
            names[n] = " ".join(w[4] for w in group) + " / " + names[n]
            covered.add(n)
    return names


def read_cells(heads, rows):
    names = header_names(heads)
    if not names or len(rows) < 3:
        return None
    xs = [center(w) for w in heads[-1]]
    # Count only numeric suffixes with a matching header directly above each
    # value. A left aligned numeric model name remains a row identifier.
    n_values = 0
    for k in range(1, len(xs)):
        if not all(
            len(row) > k
            and NUMBER.fullmatch(row[-k][4])
            and abs(center(row[-k]) - xs[-k]) <= 3
            for row in rows
        ):
            break
        n_values = k
    prefix = len(xs) - n_values
    if n_values < 4 or not 1 <= prefix <= 3:
        return None
    if any(
        not any(re.search(r"\d", row[-k][4]) for row in rows)
        for k in range(1, n_values + 1)
    ):
        return None
    if any(not re.search(r"[^\W\d_]|[∆Δ]", name) for name in names):
        return None
    ticks = all(w[4] in CHECK for row in rows for w in row[:-n_values])
    result = []
    for row in rows:
        label, values = row[:-n_values], row[-n_values:]
        if not label or label[-1][2] > values[0][0] - 1:
            return None
        fields = [[] for _ in range(prefix)]
        if (
            prefix == 2
            and not ticks
            and len(label) == 2
            and abs(label[0][0] - heads[-1][0][0]) < 2
            and label[0][2] + 3 < label[1][0]
            and abs(center(label[1]) - xs[1]) < 3
        ):
            result.append([w[4] for w in row])
            continue
        for word in label:
            idx = min(range(prefix), key=lambda i: abs(center(word) - xs[i]))
            if ticks and (fields[idx] or abs(center(word) - xs[idx]) > 3):
                return None
            if prefix > 1 and (
                idx
                and word[0] < (xs[idx - 1] + xs[idx]) / 2 - 4
                or idx + 1 < prefix
                and word[2] > (xs[idx] + xs[idx + 1]) / 2 + 4
            ):
                return None
            fields[idx].append(word[4])
        if not ticks and not all(fields):
            return None
        result.append([" ".join(parts) for parts in fields] + [w[4] for w in values])
    if any(not any(r[i] for r in result) for i in range(prefix)):
        return None
    return names, result


def detect(page, caption, others):
    cap = m1_parse.pymupdf.Rect(caption)
    if cap.width < page.rect.width * 0.35:
        return None
    rules = []
    for path in page.get_drawings():
        box = path["rect"]
        if (
            box.height < 0.2
            and len(path["items"]) == 1
            and path["items"][0][0] == "l"
            and abs(box.x0 - cap.x0) < 10
            and abs(box.x1 - cap.x1) < 10
            and cap.y1 - 0.5 <= box.y0 <= cap.y1 + page.rect.height * 0.5
        ):
            rules.append((box.y0, path.get("width") or 0, box))
    rules.sort(key=lambda r: r[0])
    if len(rules) < 3 or rules[0][0] - cap.y1 > 6:
        return None
    top, weight, edge = rules[0]
    stop = next((i for i, r in enumerate(rules[1:], 1) if r[1] >= 0.9 * weight), None)
    if not stop or not 2 <= stop <= 8:
        return None
    rules = rules[: stop + 1]
    if any(abs(r.x0 - edge.x0) > 1 or abs(r.x1 - edge.x1) > 1 for _, _, r in rules):
        return None
    divider = rules[1][0]
    bottom = rules[-1][0]
    if (
        not 8 <= divider - top <= 35
        or bottom - divider < 23
        or abs(rules[-1][1] - weight) > 0.1
    ):
        return None
    region = m1_parse.pymupdf.Rect(edge.x0, top, edge.x1, bottom)
    if any((region & m1_parse.pymupdf.Rect(other)).get_area() > 1 for other in others):
        return None
    words = [
        w
        for w in page.get_text("words")
        if region.contains((center(w), (w[1] + w[3]) / 2))
    ]
    if any(
        w[0] < region.x0 - 1
        or w[2] > region.x1 + 1
        or any(w[1] + 0.6 < y < w[3] - 0.6 for y, _, _ in rules)
        for w in words
    ):
        return None
    heads = lines([w for w in words if w[3] <= divider + 0.6])
    data = lines([w for w in words if w[1] >= divider - 0.6])
    if sum(map(len, heads + data)) != len(words):
        return None
    cells = read_cells(heads, data)
    if not cells:
        return None
    header, values = cells
    return (
        list(region),
        header,
        [
            (
                row,
                [edge.x0, min(w[1] for w in group), edge.x1, max(w[3] for w in group)],
            )
            for row, group in zip(values, data)
        ],
    )


def read(page, item, normalize):
    if not item.get("centered_metrics"):
        return None
    caption = [
        x * (page.rect.height if i % 2 else page.rect.width)
        for i, x in enumerate(item["caption_bounds"])
    ]
    layout = detect(page, caption, [])
    if not layout:
        return None
    box, header, rows = layout
    return {
        "idx": item["idx"],
        "page": item["page"],
        "caption": item["caption"],
        "bounds": normalize(box, page),
        "extraction": "native_centered_metrics",
        "header": header,
        "rows": [
            {"cells": cells, "page": item["page"], "bounds": normalize(bounds, page)}
            for cells, bounds in rows
        ],
        "warning": "按列中心对齐读取。空白、勾选符和短横线按原表保留，请核对原文。",
    }
