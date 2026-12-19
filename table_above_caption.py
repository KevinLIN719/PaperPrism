import re
from itertools import pairwise
from m1_parse import pymupdf

Rect = pymupdf.Rect


def panels(page, cap, floor, rules):
    if cap.width < 0.7 * page.rect.width:
        return None
    clip = Rect(0, floor, page.rect.width, cap.y0 - 1)
    lines = [
        (*line["bbox"], "".join(s["text"] for s in line["spans"]))
        for b in page.get_text("dict", clip=clip, flags=0)["blocks"]
        for line in b.get("lines", [])
    ]
    labels = [l for l in lines if re.match(r"^\([a-z]\)\s+\w", l[4])]
    labels.sort(key=lambda l: l[4][1])
    if not 3 <= len(labels) <= 12 or any(
        l[4][1] != chr(97 + i) for i, l in enumerate(labels)
    ):
        return None
    if any(
        a[1] > b[1] + 4 or (abs(a[1] - b[1]) < 4 and a[0] >= b[0])
        for a, b in pairwise(labels)
    ):
        return None
    starts = []
    for label in labels:
        mid = (label[0] + label[2]) / 2
        above = [
            r
            for r in rules
            if r.x0 < mid < r.x1
            and 8 < label[1] - r.y0 < 90
            and r.width < cap.width * 0.6
        ]
        if not above:
            return None
        first = min(above, key=lambda r: r.y0)
        if (
            sum(
                bool(re.search(r"\d+\.\d+", l[4]))
                for l in lines
                if first.y0 < l[1] < label[1] and first.x0 <= l[0] < first.x1
            )
            < 2
        ):
            return None
        starts.append(first.y0)
    top = min(starts)
    content = [l for l in lines if l[1] >= top - 16]
    if (
        not content
        or min(l[1] for l in content) >= top
        or cap.y0 - max(l[3] for l in content) > 24
    ):
        return None
    return [
        min(l[0] for l in content) - 1,
        min(l[1] for l in content) - 1,
        max(l[2] for l in content) + 1,
        max(l[3] for l in content) + 1,
    ]


def open_rows(page, cap, rules, floor):
    # A single header rule needs tightly spaced, multi-column numerical rows.
    candidates = [
        r
        for r in rules
        if 24 < cap.y0 - r.y0 < 100
        and 0.3 * cap.width < r.width < 1.1 * cap.width
        and abs(r.x0 + r.x1 - cap.x0 - cap.x1) < 12
    ]
    if len(candidates) != 1:
        return None
    r = candidates[0]
    words = page.get_text(
        "words", clip=(r.x0 - 1, max(floor, r.y0 - 16), r.x1 + 1, cap.y0 - 1), flags=0
    )
    head = [w for w in words if (w[1] + w[3]) / 2 < r.y0]
    numeric = [
        w for w in words if w[1] > r.y0 and re.fullmatch(r"\d+(?:\.\d+|%)", w[4])
    ]
    if len(head) < 3 or len(numeric) < 6 or cap.y0 - max(w[3] for w in numeric) > 18:
        return None
    if len({round(w[1] / 5) for w in numeric}) < 3:
        return None
    end = max(w[3] for w in words) + 1
    closing = [
        s.y1
        for s in rules
        if abs(s.x0 - r.x0) < 1 and abs(s.x1 - r.x1) < 1 and 0 < s.y0 - end < 6
    ]
    return [
        r.x0,
        min(w[1] for w in words) - 1,
        r.x1,
        max(closing) + 1 if closing else end,
    ]


def locate(page, caption, others):
    box = candidate(page, caption, others)
    if box and not any(
        (Rect(box) & Rect(b)).get_area() > 1 for b in [caption, *others]
    ):
        return box


def candidate(page, caption, others):
    cap = Rect(caption)
    floor = max(
        (b[3] for b in others if b[3] < cap.y0 and b[0] < cap.x1 and b[2] > cap.x0),
        default=0,
    )
    rules = [
        r
        for obj in page.get_drawings()
        if (r := obj["rect"]).height <= 1.5
        and floor < r.y0 < cap.y0
        and r.width >= 25
        and r.x1 > cap.x0
        and r.x0 < cap.x1
    ]
    if not rules:
        return None
    # Some PDF writers draw the horizontal borders one cell at a time.
    if sum(0 < cap.y0 - r.y0 < 12 for r in rules) >= 2:
        tables = [
            Rect(t.bbox)
            for t in page.find_tables().tables
            if 0 < cap.y0 - t.bbox[3] < 12
            and t.bbox[1] > floor
            and t.row_count >= 3
            and t.col_count >= 2
            and min(t.bbox[2], cap.x1) - max(t.bbox[0], cap.x0)
            > 0.4 * min(cap.width, t.bbox[2] - t.bbox[0])
        ]
        if len(tables) == 1:
            return list(tables[0])
    bottom = [
        r
        for r in rules
        if 1 < cap.y0 - r.y1 < 16
        and r.width >= 120
        and abs(r.x0 + r.x1 - cap.x0 - cap.x1) < 0.35 * r.width
    ]
    if bottom:
        last = max(bottom, key=lambda r: r.y0)
        edges = sorted(
            {
                r.y0
                for r in rules
                if abs(r.x0 - last.x0) < 1.5 and abs(r.x1 - last.x1) < 1.5
            }
        )
        if len(edges) >= 3 and edges[-1] - edges[0] > 35:
            box = [last.x0, edges[0] - 1, last.x1, last.y1 + 1]
            words = page.get_text("words", clip=box, flags=0)
            if len(words) >= 10 and all(
                any(a < (w[1] + w[3]) / 2 < b for w in words)
                for a, b in pairwise(edges)
                if b - a > 5
            ):
                return box
        if len(edges) == 1 and last.width > 2 * cap.width:
            # A single final row above a caption may be the end of a long table.
            cuts = [
                v
                for o in page.get_drawings()
                if (v := o["rect"]).width < 1
                and v.height > 24
                and last.x0 + 30 < v.x0 < last.x1 - 30
                and 0 < last.y0 - v.y1 < 4
            ]
            if len(cuts) == 1 and floor < cuts[0].y0 < page.rect.height * 0.15:
                cut = cuts[0]
                box = [last.x0, cut.y0 - 2, last.x1, last.y1 + 1]
                words = page.get_text("words", clip=box, flags=0)
                if (
                    sum(w[2] < cut.x0 for w in words) >= 5
                    and any(w[0] > cut.x0 for w in words)
                    and not any(w[0] < cut.x0 < w[2] for w in words)
                ):
                    return box
    return panels(page, cap, floor, rules) or open_rows(page, cap, rules, floor)
