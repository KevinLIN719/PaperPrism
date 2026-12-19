import m1_parse

Rect = m1_parse.pymupdf.Rect


def strokes(page):
    horizontal, vertical = [], []
    for kind, bounds in page.get_bboxlog():
        if kind != "fill-imgmask":
            continue
        r = Rect(bounds)
        if 0 < r.height <= 1 and r.width > 6:
            horizontal.append(r)
        elif 0 < r.width <= 1 and r.height > 5:
            vertical.append(r)
    return horizontal, vertical


def locate(page, caption):
    cap = Rect(caption)
    horizontal, vertical = strokes(page)
    candidates = []
    for top in horizontal:
        if not (
            -3 <= top.y0 - cap.y1 <= 6
            and top.width > 80
            and abs(top.x0 + top.x1 - cap.x0 - cap.x1) < 24
        ):
            continue
        ends = []
        for x in (top.x0, top.x1):
            end = top.y0
            for line in sorted(vertical, key=lambda r: r.y0):
                if abs(line.x0 - x) < 1.5 and -0.5 <= line.y0 - end <= 4:
                    end = line.y1
            ends.append(end)
        if abs(ends[0] - ends[1]) > 1.5 or min(ends) - top.y0 < 16:
            continue
        borders = [
            r
            for r in horizontal
            if abs(r.x0 - top.x0) < 1.5
            and abs(r.x1 - top.x1) < 1.5
            and top.y0 <= r.y0 <= min(ends) + 1
        ]
        if len(borders) < 3 or abs(max(r.y0 for r in borders) - min(ends)) > 1:
            continue
        box = Rect(top.x0, top.y0, top.x1, max(ends))
        if not any(
            box.x0 + 5 < r.x0 < box.x1 - 5 and box.y0 <= r.y0 < box.y1 for r in vertical
        ):
            continue
        if len(page.get_text("words", clip=box)) >= 4:
            candidates.append(list(box))
    return candidates[0] if len(candidates) == 1 else None


def read(page, region):
    box = Rect(region)
    area = box + (-1.5, -1.5, 1.5, 1.5)
    horizontal, vertical = strokes(page)
    lines = [(r.tl, r.tr) for r in horizontal if area.contains(r)]
    lines.extend((r.tl, r.bl) for r in vertical if area.contains(r))
    if not lines:
        return None
    tables = [
        t
        for t in page.find_tables(add_lines=lines).tables
        if all(abs(a - b) < 2 for a, b in zip(t.bbox, box))
    ]
    if len(tables) != 1:
        return None
    table = tables[0]
    data = table.extract()
    if len(data) < 2 or table.col_count < 2:
        return None
    header = [s or "" for s in data[0]]
    start = 1
    if None in data[0]:
        # Match subheaders to the actual horizontal extent of their parent.
        for j, leaf in enumerate(data[1]):
            if leaf is None:
                continue
            sub = table.rows[1].cells[j]
            parents = [
                data[0][k]
                for k, c in enumerate(table.rows[0].cells)
                if c and c[0] <= sub[0] + 0.5 and c[2] >= sub[2] - 0.5
            ]
            if len(parents) != 1 or not parents[0]:
                return None
            header[j] = parents[0] + " / " + leaf
        start = 2
    if not all(header) or start >= len(data):
        return None
    result = []
    for index in range(start, len(data)):
        row = table.rows[index]
        cells = [s or "" for s in data[index]]
        if not any(cells):
            return None
        y0 = row.bbox[1]
        y1 = min(c[3] for c in row.cells if c)
        bounds = [box.x0, max(y0, box.y0), box.x1, min(y1, box.y1)]
        label = ""
        if row.cells[0] is None:
            for k in range(index - 1, start - 1, -1):
                prev = table.rows[k].cells[0]
                if prev and prev[3] >= y1 - 0.5:
                    label = data[k][0] or ""
                    break
            if not label:
                return None
        result.append((cells, bounds, "", label, header))
    return list(box), header, result
