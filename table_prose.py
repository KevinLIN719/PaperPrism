from table_segmented_rules import Rect, bands, rules, text_lines


def shaded_panels(page, cap, strokes, others):
    tops = [
        s
        for s in strokes
        if 0 < s.y - cap.y1 < 16
        and abs(s.edges[0] - cap.x0) < 2
        and cap.width * 0.98 <= s.edges[-1] - s.edges[0] <= cap.width * 1.05
    ]
    if len(tops) != 1:
        return None
    top = tops[0]
    aligned = [s for s in strokes if s.y >= top.y and top.aligned(s)]
    if len(aligned) < 4 or len(aligned) % 2 or any(len(s.edges) != 2 for s in aligned):
        return None
    if (
        abs(aligned[-1].weight - top.weight) > 0.05
        or aligned[-1].y - top.y > page.rect.height * 0.8
    ):
        return None
    if any(
        not 1 <= b.y - a.y <= 4 or a.weight != b.weight
        for a, b in zip(aligned[1::2], aligned[2::2])
    ):
        return None
    box = Rect(top.edges[0], top.y, top.edges[1], aligned[-1].y)
    if any(box.intersects(Rect(c)) for c in others) or any(
        box.intersects(Rect(im["bbox"])) for im in page.get_image_info()
    ):
        return None
    fills = []
    for path in page.get_drawings():
        r = path["rect"]
        if not box.contains((r.tl + r.br) * 0.5):
            continue
        if r.height < 1 and abs(r.width - box.width) < 1:
            continue
        if (
            path["type"] != "f"
            or len(path["items"]) != 1
            or path["items"][0][0] != "re"
        ):
            return None
        if abs(r.width - box.width) < 1:
            fills.append(r)
    lines = text_lines(page, box)
    result = []
    used = 0
    for a, b in zip(aligned[::2], aligned[1::2]):
        area = Rect(box.x0, a.y, box.x1, b.y)
        if not any(area.contains(r) for r in fills):
            return None
        group = sorted(
            [(r, t) for r, t in lines if area.contains(r)], key=lambda pair: pair[0].y0
        )
        if len(group) < 3 or not any(r.width > box.width * 0.55 for r, _ in group):
            return None
        used += len(group)
        rows = []
        for r, t in group:
            if rows and abs(rows[-1][0].y0 - r.y0) < 1:
                prev, value = rows[-1]
                if r.x0 < prev.x1:
                    return None
                rows[-1] = (prev | r, value + "\t" + t)
            elif r.x0 > box.x0 + 12 or (rows and rows[-1][0].y1 > r.y0 + 1):
                return None
            else:
                rows.append((r, t))
        result.append(("\n".join(t for _, t in rows), list(area)))
    return (list(box), result) if used == len(lines) else None


def framed_text(page, cap, others):
    frames = [
        d["rect"]
        for d in page.get_drawings()
        if d["type"] == "f"
        and d["rect"].height > 30
        and 1 < cap.y0 - d["rect"].y1 < 22
        and d["rect"].x0 <= cap.x0
        and d["rect"].x1 >= cap.x1
        and abs(d["rect"].x0 + d["rect"].x1 - cap.x0 - cap.x1) < 5
    ]
    if len(frames) != 2:
        return None
    box, inside = sorted(frames, key=lambda r: r.width, reverse=True)
    if not box.contains(inside) or not all(
        0.2 < abs(a - b) < 3 for a, b in zip(box, inside)
    ):
        return None
    if any(box.intersects(Rect(c)) for c in others) or any(
        box.intersects(Rect(im["bbox"])) for im in page.get_image_info()
    ):
        return None
    lines = sorted(text_lines(page, inside), key=lambda pair: pair[0].y0)
    if not 3 <= len(lines) <= 40 or any(
        abs(r.x0 - lines[0][0].x0) > 2
        or r.width < inside.width * 0.65
        or r.y1 > after.y0 + 1
        for (r, _), (after, _) in zip(lines, lines[1:])
    ):
        return None
    if any("�" in t for _, t in lines):
        return None
    return list(box), [("\n".join(t for _, t in lines), list(box))]


def detect(page, caption, others):
    cap = Rect(caption)
    framed = framed_text(page, cap, others)
    if framed:
        return framed
    strokes = rules(page)
    panels = shaded_panels(page, cap, strokes, others)
    if panels:
        return panels
    tops = [
        r
        for r in strokes
        if len(r.edges) == 2
        and 0 < r.y - cap.y1 < 12
        and r.edges[0] - 2 <= cap.x0
        and cap.x1 <= r.edges[1] + 2
        and abs(sum(r.edges) - cap.x0 - cap.x1) < 10
    ]
    if len(tops) != 1:
        return None
    top = tops[0]
    aligned = [r for r in strokes if r.y > top.y and top.aligned(r)]
    bottom = next((r for r in aligned if r.weight >= top.weight * 0.9), None)
    if not bottom or not 30 <= bottom.y - top.y <= page.rect.height * 0.6:
        return None
    box = Rect(top.edges[0], top.y, top.edges[1], bottom.y)
    # Equally heavy separators with no intervening caption are ambiguous.
    if any(0 < r.y - bottom.y < 30 and r.weight >= top.weight * 0.9 for r in aligned):
        return None
    if any(box.intersects(Rect(c)) for c in others):
        return None
    if any(box.intersects(Rect(im["bbox"])) for im in page.get_image_info()):
        return None
    for path in page.get_drawings():
        r = path["rect"]
        if r.height > 2 and (box + (1, 1, -1, -1)).contains((r.tl + r.br) * 0.5):
            return None
    inner = [
        r
        for r in strokes
        if top.y < r.y < bottom.y
        and r.edges[-1] > box.x0 + 1
        and r.edges[0] < box.x1 - 1
    ]
    if (
        any(not top.aligned(r) or len(r.edges) != 2 for r in inner)
        or len(bottom.edges) != 2
    ):
        return None
    lines = text_lines(page, box)
    if len(lines) < 3 or max((r.width for r, _ in lines), default=0) < box.width * 0.6:
        return None
    if any(r.x0 > box.x0 + box.width * 0.15 for r, _ in lines):
        return None
    separators = [top.y, *[r.y for r in inner], bottom.y]
    groups = bands(sorted(lines, key=lambda pair: pair[0].y0), separators)
    if not groups or any(
        a[0].y1 > b[0].y0 + 1 for g in groups for a, b in zip(g, g[1:])
    ):
        return None
    return list(box), [
        ("\n".join(t for _, t in g), [box.x0, y0, box.x1, y1])
        for g, y0, y1 in zip(groups, separators, separators[1:])
    ]


def read(page, item, normalize):
    if not item.get("prose_table"):
        return None
    caption = [
        v * (page.rect.height if i % 2 else page.rect.width)
        for i, v in enumerate(item["caption_bounds"])
    ]
    layout = detect(page, caption, [])
    if not layout:
        return None
    box, groups = layout
    return {
        "idx": item["idx"],
        "page": item["page"],
        "caption": item["caption"],
        "bounds": normalize(box, page),
        "header": ["原表文本"],
        "header_note": "",
        "rows": [
            {"cells": [text], "page": item["page"], "bounds": normalize(bounds, page)}
            for text, bounds in groups
        ],
        "extraction": "native_single_column",
        "warning": "单列文本表，仅按原表横线分段，保留原文换行。「原表文本」为阅读标签。",
    }
