import re
from itertools import pairwise
from table_centered_metrics import center


def extend_grid(page, box, cap, others):
    x0, y0, x1, y1 = box
    if not 10 < y0 - cap[3] < 42 or x1 - x0 < 160:
        return None
    limit = min(
        (b[1] for b in others if b[1] > cap[3] and b[0] < x1 and b[2] > x0),
        default=page.rect.height,
    )
    strokes = [
        obj["rect"] for obj in page.get_drawings() if cap[3] < obj["rect"].y0 < limit
    ]
    edges = sorted(
        {
            r.y0
            for r in strokes
            if r.height <= 1 and abs(r.x0 - x0) < 1 and abs(r.x1 - x1) < 1
        }
    )
    if (
        not 4 <= len(edges) <= 32
        or abs(edges[1] - y0) > 1
        or edges[0] - cap[3] > 18
        or not any(abs(y1 - e) < 1 for e in edges[2:])
    ):
        return None
    separators = None
    for a, b in pairwise(edges):
        if not 8 < b - a < 120:
            return None
        vertical = [
            r
            for r in strokes
            if r.width <= 1
            and r.height >= 5
            and x0 < r.x0 < x1
            and a <= r.y0 < r.y1 <= b
        ]
        cuts = sorted(set(round(r.x0, 1) for r in vertical))
        if not 2 <= len(cuts) <= 20 or (separators is not None and cuts != separators):
            return None
        for cut in cuts:
            spans = sorted((r.y0, r.y1) for r in vertical if round(r.x0, 1) == cut)
            if (
                spans[0][0] - a > 5
                or b - spans[-1][1] > 5
                or any(y - u > 2 for (_, u), (y, _) in pairwise(spans))
            ):
                return None
        separators = cuts
    return [x0, edges[0], x1, edges[-1]]


def numbered_grid(page, box, cap, others):
    x0, y0, x1, y1 = box
    if not 0 < y0 - cap[3] < 18 or any(
        b[1] < y1 and b[3] > y0 and b[0] < x1 and b[2] > x0 for b in others
    ):
        return None
    rules = sorted(
        {
            r.y0
            for obj in page.get_drawings()
            if (r := obj["rect"]).height <= 1
            and abs(r.x0 - x0) < 2
            and abs(r.x1 - x1) < 2
            and y0 - 2 < r.y0 < y1 + 2
        }
    )
    if (
        len(rules) != 3
        or abs(rules[0] - y0) > 2
        or abs(rules[-1] - y1) > 2
        or not 8 < rules[1] - rules[0] < 28
    ):
        return None
    words = page.get_text("words", clip=box, flags=0)
    markers = numbered_markers(words, x0)
    if markers and markers[0][1] > rules[1] and y1 - markers[-1][3] < 28:
        return [x0, rules[0], x1, rules[-1]]


def numbered_markers(words, x0):
    markers = sorted(
        (w for w in words if re.match("[➀-➉①-⑳]", w[4])), key=lambda w: w[1]
    )
    if markers:
        first = ord(markers[0][4][0])
        if (
            len(markers) < 3
            or first not in (ord("➀"), ord("①"))
            or markers[0][0] - x0 > 18
        ):
            return []
        if any(
            ord(w[4][0]) != first + i or abs(w[0] - markers[0][0]) > 1
            for i, w in enumerate(markers)
        ):
            return []
        if any(b[1] - a[1] < 5 for a, b in pairwise(markers)):
            return []
    return markers


def preview_targets(page, bounds):
    x0, y0, x1, y1 = [
        v * (page.rect.width if i % 2 == 0 else page.rect.height)
        for i, v in enumerate(bounds)
    ]
    if y1 <= y0 or x1 <= x0:
        return []
    words = page.get_text("words", clip=(x0, y0, x1, y1), flags=0)
    markers = numbered_markers(words, x0)
    if markers:
        return [
            dict(label=f"第 {i + 1} 行", position=((w[1] + w[3]) / 2 - y0) / (y1 - y0))
            for i, w in enumerate(markers)
        ]
    # A single centered method name per split row can locate a complex formula.
    dividers = [
        r
        for obj in page.get_drawings()
        if (r := obj["rect"]).width <= 1
        and r.height >= 5
        and x0 < r.x0 < x1
        and y0 < r.y0 < r.y1 < y1
    ]
    cuts = sorted(set(round(r.x0, 1) for r in dividers))
    if len(cuts) != 2:
        return []
    spans = sorted((r.y0, r.y1) for r in dividers if round(r.x0, 1) == cuts[0])
    if not 4 <= len(spans) <= 41 or spans != sorted(
        (r.y0, r.y1) for r in dividers if round(r.x0, 1) == cuts[1]
    ):
        return []
    targets = []
    for a, b in spans[1:]:
        parts = sorted(
            w
            for w in words
            if cuts[0] < w[0] < w[2] < cuts[1] and a < (w[1] + w[3]) / 2 < b
        )
        if not parts or max(w[1] for w in parts) - min(w[1] for w in parts) > 2:
            return []
        label = " ".join(w[4] for w in parts)
        if not re.fullmatch(r"[\w -]+ \[\d+\]", label):
            return []
        targets.append(dict(label=label, position=((a + b) / 2 - y0) / (y1 - y0)))
    return targets if len({t["label"] for t in targets}) == len(targets) else []


def complexity(spans):
    if not spans:
        return None
    base = spans[0]["origin"][1]
    size = spans[0]["size"]
    value = ""
    for part in spans:
        text = part["text"].strip()
        if not text:
            continue
        dy = base - part["origin"][1]
        if abs(dy) < 0.6 and abs(size - part["size"]) < 0.6:
            value += text
        elif (
            0.2 * size < dy < 0.65 * size
            and part["size"] < 0.9 * size
            and re.fullmatch("[0-9]+", text)
            and re.search(r"[A-Za-z)]$", value)
        ):
            value += text.translate(str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹"))
        else:
            return None
    if not re.fullmatch(r"O\([A-Za-z⁰¹²³⁴⁵⁶⁷⁸⁹()+ ×·−-]+\)", value):
        return None
    depth = 0
    for i, c in enumerate(value[1:], 1):
        depth += (c == "(") - (c == ")")
        if depth <= 0 and i != len(value) - 1:
            return None
    return re.sub(r"log(?=[A-Z])", "log ", value) if depth == 0 else None


def read(page, item, normalize):
    if len(item["regions"]) != 1:
        return None
    bounds = item["regions"][0]["bounds"]
    box = [
        x * (page.rect.width if i % 2 == 0 else page.rect.height)
        for i, x in enumerate(bounds)
    ]
    x0, y0, x1, y1 = box
    strokes = [
        r
        for obj in page.get_drawings()
        if (r := obj["rect"]).height <= 1
        and y0 - 1 <= r.y0 <= y1 + 1
        and x0 - 1 <= r.x0 < r.x1 <= x1 + 1
    ]
    if len(strokes) != 3 or any(r.width < x1 - x0 - 2 for r in strokes):
        return None
    top, divider, bottom = sorted(r.y0 for r in strokes)
    if abs(top - y0) > 1 or abs(bottom - y1) > 1:
        return None
    lines = [
        line
        for b in page.get_text("dict", clip=box, flags=0)["blocks"]
        for line in b.get("lines", [])
    ]
    lines.sort(key=lambda l: (round(l["spans"][0]["origin"][1], 1), l["bbox"][0]))
    groups = []
    for line in lines:
        y = line["spans"][0]["origin"][1]
        if not groups or y - groups[-1][0]["spans"][0]["origin"][1] > 1:
            groups.append([])
        groups[-1].append(line)
    if (
        len(groups) < 4
        or not 3 <= len(groups[0]) <= 12
        or any(len(g) != len(groups[0]) for g in groups)
    ):
        return None
    head = sorted(groups[0], key=lambda l: l["bbox"][0])

    def label(line):
        return "".join(s["text"] for s in line["spans"]).strip()

    header = list(map(label, head))
    if (
        len(set(header)) != len(head)
        or not all(header)
        or any(h["bbox"][3] > divider for h in head)
    ):
        return None
    rows = []
    for group in groups[1:]:
        row = sorted(group, key=lambda l: l["bbox"][0])
        if (
            any(a["bbox"][2] >= b["bbox"][0] for a, b in pairwise(row))
            or abs(row[0]["bbox"][0] - head[0]["bbox"][0]) > 2
        ):
            return None
        if any(
            abs(center(l["bbox"]) - center(h["bbox"])) > 3
            for l, h in zip(row[1:], head[1:])
        ):
            return None
        cells = [label(row[0]), *[complexity(l["spans"]) for l in row[1:]]]
        if not all(cells) or any("\ufffd" in c for c in cells):
            return None
        rect = [x0, min(l["bbox"][1] for l in row), x1, max(l["bbox"][3] for l in row)]
        if rect[1] < divider:
            return None
        rows.append(dict(cells=cells, page=item["page"], bounds=normalize(rect, page)))
    return dict(
        header=header,
        rows=rows,
        bounds=bounds,
        page=item["page"],
        idx=item["idx"],
        caption=item["caption"],
        extraction="native_complexity",
        warning="已按原文位置还原数字上标，请对照原表核对。",
    )
