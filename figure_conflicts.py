import re
from math import ceil, floor
from m1_parse import pymupdf

Rect = pymupdf.Rect
INK = re.compile(rb"[\x00-\xeb]")


def conflict(a, b):
    area = min(a.get_area(), b.get_area())
    return area > 0 and (a & b).get_area() > 0.12 * area


def ink_box(pix, lane):
    x0, y0, x1, y1 = ceil(lane.x0), ceil(lane.y0), floor(lane.x1), floor(lane.y1)
    if x1 - x0 < 60 or y1 - y0 < 28:
        return None
    data = pix.samples_mv
    lines = []
    for y in range(y0, y1):
        start = y * pix.stride + x0
        row = bytes(data[start : start + x1 - x0])
        hit = INK.search(row)
        if hit:
            lines.append((y, x0 + hit.start(), x1 - INK.search(row[::-1]).start()))
    if not lines or y1 - lines[-1][0] > 35:
        return None
    top = lines[-1][0]
    kept = []
    for line in reversed(lines):
        if top - line[0] > 36:
            break
        kept.append(line)
        top = line[0]
    if len(kept) < 18:
        return None
    # Ignore isolated folios and hairline page headers above a visual gap.
    for i in range(1, len(kept)):
        if kept[i - 1][0] - kept[i][0] >= 7 and kept[i][0] - top <= 9 and top <= 40:
            kept = kept[:i]
            top = kept[-1][0]
            break
    box = Rect(min(r[1] for r in kept), top, max(r[2] for r in kept), kept[0][0] + 1)
    if box.height >= 30 and box.width >= lane.width * 0.4:
        return box


def isolate(pix, cap, regions, other_caps, table_boxes, blocks):
    # Mid-column gutters separate parallel figures, including asymmetric captions.
    middle = pix.width / 2
    left = max(0, cap.x0 - 18) if cap.x0 >= middle - 4 else 0
    right = min(pix.width, cap.x1 + 18) if cap.x1 <= middle + 4 else pix.width
    if left:
        left = max(left, middle)
    if right < pix.width:
        right = min(right, middle)
    # The two columns may have different widths. Prefer the observed gutter
    # when two captions share a baseline.
    for peer in other_caps:
        if abs(peer.y0 - cap.y0) > 10:
            continue
        if 0 < peer.x0 - cap.x1 < 60:
            right = (peer.x0 + cap.x1) / 2
        if 0 < cap.x0 - peer.x1 < 60:
            left = (cap.x0 + peer.x1) / 2
    above = [
        r for r in regions if r.y0 < cap.y0 - 20 and min(r.x1, right) > max(r.x0, left)
    ]
    if not above:
        return None
    top = max(0, min(r.y0 for r in above) - 2)
    for r in [*other_caps, *table_boxes]:
        if r.y1 < cap.y0 and min(r.x1, right) - max(r.x0, left) > 10:
            top = max(top, r.y1 + 1)
    bottom = cap.y0 - 1
    for block in blocks:
        for line in block.get("lines", []):
            x, y, r, z = line["bbox"]
            if z < top or y >= bottom or min(right, r) - max(x, left) < 15:
                continue
            title = "".join(s["text"] for s in line["spans"]).strip()
            if not title:
                continue
            if re.match(r"^图\s*\d+", title) and z >= bottom - 12:
                bottom = min(bottom, y - 1)
            elif (
                y <= top + 9
                and z < bottom - 35
                and max(s["size"] for s in line["spans"]) >= 9.5
                and (re.search("[一-龥]", title) or re.match(r"^[A-Z]\.\d+ ", title))
            ):
                top = max(top, z + 1)
    lane = Rect(left, top, right, bottom)
    box = ink_box(pix, lane)
    if not box or any((box & r).get_area() > 1 for r in other_caps + table_boxes):
        return None
    if not any(conflict(box, r) for r in above):
        return None
    return box


def table_above(page, cap):
    rules = sorted(
        r.y0
        for obj in page.get_drawings()
        if (r := obj["rect"]).height < 1
        and abs(r.x0 - cap.x0) < 2
        and abs(r.x1 - cap.x1) < 2
        and 0 < cap.y0 - r.y0 < 160
    )
    if len(rules) != 2 or rules[1] - rules[0] < 24 or cap.y0 - rules[1] > 20:
        return None
    words = page.get_text(
        "words", clip=(cap.x0, rules[0] - 14, cap.x1, cap.y0 - 1), flags=0
    )
    head = [w for w in words if w[3] <= rules[0] + 1]
    if len(head) < 4 or not any(w[1] > rules[1] for w in words):
        return None
    values = [w for w in words if re.fullmatch(r"\d+\.\d+", w[4])]
    if len(values) < 6 or len({round(w[0] / 4) for w in values}) < 3:
        return None
    return Rect(
        cap.x0, min(w[1] for w in words) - 1, cap.x1, max(w[3] for w in words) + 1
    )


def correct(page, entries, blocks, caption_key, normalize):
    if (
        len(entries) < 2
        or page.rotation
        or page.rect.get_area() > 1800000
        or max(page.rect.width, page.rect.height) > 2400
    ):
        return

    def rect(coords):
        return Rect(
            [
                v * (page.rect.width if j % 2 == 0 else page.rect.height)
                for j, v in enumerate(coords)
            ]
        )

    caps = [rect(i["caption_bounds"]) for i in entries]
    regions = [[rect(r["bounds"]) for r in i["native_regions"]] for i in entries]
    kinds = [caption_key(i["caption"])[0] for i in entries]
    conflicts = {
        j
        for j, group in enumerate(regions)
        if any(
            conflict(a, b)
            for a in group
            for k, other in enumerate(regions)
            if j != k
            for b in other
        )
    }
    for j, item in enumerate(entries):
        if (
            kinds[j] != "table"
            or item["text_grid_proven"]
            or item["rotation"]
            or len(regions[j]) != 1
        ):
            continue
        candidate = regions[j][0]
        if candidate.y0 < caps[j].y1 or not any(
            kinds[k] == "figure" and any(conflict(candidate, b) for b in group)
            for k, group in enumerate(regions)
        ):
            continue
        box = table_above(page, caps[j])
        if box and not any(conflict(box, c) for c in caps):
            item["native_regions"] = [
                {"page": item["page"], "bounds": normalize(box, page)}
            ]
            item["text_grid_proven"] = True
            regions[j] = [box]
    tables = [
        r
        for j, group in enumerate(regions)
        if kinds[j] == "table"
        for r in group
        if r.y1 <= caps[j].y0 + 1 or r.y0 >= caps[j].y1 - 1
    ]
    pix = None
    for j, item in enumerate(entries):
        if kinds[j] != "figure" or item["text_grid_proven"] or item["rotation"]:
            continue
        if j not in conflicts:
            continue
        if pix is None:
            try:
                pix = page.get_pixmap(
                    colorspace=pymupdf.csGRAY, alpha=False, annots=False
                )
            except (RuntimeError, ValueError):
                # A broken image stream must not make the text catalogue unavailable.
                return
        box = isolate(
            pix, caps[j], regions[j], caps[:j] + caps[j + 1 :], tables, blocks
        )
        if box:
            item["native_regions"] = [
                {"page": item["page"], "bounds": normalize(box, page)}
            ]
            item["text_grid_proven"] = True
