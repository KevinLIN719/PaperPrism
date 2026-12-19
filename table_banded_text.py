import re
import unicodedata
import m1_parse
import table_matrix as matrix
import table_mask_grid

Rect = matrix.Rect


def compound_value(cells):
    cells = sorted(cells, key=lambda c: (c.box.y0, c.box.x0))
    if len(cells) not in (5, 6):
        return None
    title = cells[0]
    left = [c for c in cells if c.text.startswith("[")]
    right = [c for c in cells if c.text == "]"]
    repeat = [c for c in cells if re.fullmatch(r"×\s*\d+", c.text)]
    if (
        len(left) != 1
        or len(right) != 1
        or len(repeat) != 1
        or right[0].x >= repeat[0].x
    ):
        return None
    inside = [c for c in cells[1:] if c not in right + repeat]
    if left[0].text == "[" and len(inside) == 3 and inside[0] is left[0]:
        inside[1] = matrix.Cell(inside[1].box, "[" + inside[1].text)
        inside = inside[1:]
        left = [inside[0]]
    if len(inside) != 2 or left[0] not in inside or inside[0].box.y0 < title.box.y0 + 3:
        return None
    body = "\n".join(c.text.lstrip("[").strip() for c in inside)
    return f"{title.text}\n[{body}] {repeat[0].text}"


def compound_grid(page, caption):
    cap = Rect(caption)
    strokes = [p["rect"] for p in page.get_drawings()]
    horizontal = sorted(
        [
            r
            for r in strokes
            if r.height < 1 and r.width > page.rect.width * 0.55 and r.y0 < cap.y0
        ],
        key=lambda r: r.y0,
    )
    lines = [r for r in strokes if r.width < 1 and r.height > 5 and r.y1 <= cap.y0 + 1]
    ends = [r for r in lines if 0 <= cap.y0 - r.y1 < 5]
    if not 3 <= len(ends) <= 12:
        return None
    end = max(r.y1 for r in ends)
    if any(abs(r.y1 - end) > 1 for r in ends):
        return None
    starts = [
        a
        for a, b in zip(horizontal, horizontal[1:])
        if 1 < b.y0 - a.y0 < 4 and abs(a.x0 - b.x0) < 1 and abs(a.x1 - b.x1) < 1
    ]
    if len(starts) != 1:
        return None
    edge = starts[0]
    xs = [edge.x0, *sorted(r.x0 for r in ends), edge.x1]
    if min(b - a for a, b in zip(xs, xs[1:])) < 18:
        return None
    tops = []
    for x in xs[1:-1]:
        start = end
        for r in sorted(lines, key=lambda r: -r.y1):
            if abs(r.x0 - x) < 0.5 and -0.5 <= start - r.y1 <= 4:
                start = r.y0
        tops.append(start)
    if max(tops) - min(tops) > 1 or not 8 < edge.y0 - min(tops) < 40:
        return None
    rules = [
        r.y0
        for r in horizontal
        if r.y0 >= edge.y0 and abs(r.x0 - edge.x0) < 1 and abs(r.x1 - edge.x1) < 1
    ]
    if len(rules) < 4 or rules[1] - rules[0] > 4:
        return None
    ys = [min(tops), *rules[1:], end]
    box = Rect(xs[0], ys[0], xs[-1], end)
    grid = [[[] for _ in xs[1:]] for _ in ys[1:]]
    for block in page.get_text("dict", flags=m1_parse.pymupdf.TEXTFLAGS_TEXT)["blocks"]:
        for line in block.get("lines", []):
            r = Rect(line["bbox"])
            if not box.contains((r.tl + r.br) * 0.5):
                continue
            for s in line["spans"]:
                if re.fullmatch(r"CMEX\d+", s["font"]):
                    s["text"] = s["text"].translate({20: "[", 21: "]"})
            text = matrix.content(line)
            if not text:
                continue
            if "�" in text or any(ord(c) < 32 for c in text):
                return None
            cell = matrix.Cell(r, text)
            slots = [
                (i, j)
                for i, (a, b) in enumerate(zip(ys, ys[1:]))
                for j, (l, h) in enumerate(zip(xs, xs[1:]))
                if a <= cell.y < b and l - 1 <= r.x0 and r.x1 <= h + 1
            ]
            if len(slots) != 1:
                return None
            i, j = slots[0]
            grid[i][j].append(cell)
    header = [line_text(col) for col in grid[0]]
    if grid[0][0] or not all(header[1:]):
        return None
    records = []
    for row, y0, y1 in zip(grid[1:], ys[1:], ys[2:]):
        split = [
            r
            for r in horizontal
            if y0 < r.y0 < y1 and abs(r.x0 - xs[2]) < 1 and abs(r.x1 - xs[-1]) < 1
        ]
        if len(split) != 1:
            return None
        values = [
            line_text(row[0]),
            line_text(row[1]),
            *[compound_value(group) for group in row[2:]],
        ]
        if not all(values):
            return None
        records.append((values, [xs[0], y0, xs[-1], y1], "", "", header))
    return list(box), header, records


def rtl_line(line):
    # Some PDFs store RTL words in visual order while each word's glyphs
    # are already in logical order. Preserve the exact presentation forms.
    parts = [s for s in line["spans"] if s["text"].strip()]
    if not parts or not all(
        unicodedata.bidirectional(s["text"].strip()[0]) in ("AL", "R") for s in parts
    ):
        return matrix.content(line)
    return " ".join(
        s["text"].strip() for s in sorted(parts, key=lambda s: -s["bbox"][0])
    )


def parallel_examples(page, box, ys):
    if len(ys) < 4:
        return None
    heads = matrix.heading(matrix.cells_in(page, Rect(box.x0, ys[0], box.x1, ys[1])))
    if len(heads) != 3 or any(c.vertical for c in heads):
        return None
    a, b, c = heads
    mid = (a.x + b.x) / 2
    end = c.box.x0 - 1
    if (
        end - b.x < 15
        or box.x1 - end < box.width * 0.3
        or abs((a.x - box.x0) - (mid - a.x)) > 6
    ):
        return None
    columns = [[], [], []]
    for block in page.get_text("dict", flags=0)["blocks"]:
        for line in block.get("lines", []):
            r = Rect(line["bbox"])
            if (
                not box.x0 <= (r.x0 + r.x1) / 2 < box.x1
                or not ys[1] <= (r.y0 + r.y1) / 2 < ys[-1]
            ):
                continue
            groups = [[], [], []]
            for span in line["spans"]:
                if not span["text"].strip():
                    continue
                rect = Rect(span["bbox"])
                if rect.x0 < box.x0 - 1 or rect.x1 > box.x1 + 1:
                    return None
                i = (
                    0
                    if rect.x1 <= mid
                    else 1
                    if rect.x0 >= mid and rect.x1 <= end
                    else 2
                    if rect.x0 >= end
                    else -1
                )
                if i < 0:
                    return None
                groups[i].append(span)
            for i, g in enumerate(groups):
                if not g:
                    continue
                rect = Rect(g[0]["bbox"])
                for s in g[1:]:
                    rect |= Rect(s["bbox"])
                columns[i].append(matrix.Cell(rect, rtl_line({"spans": g})))
    left, right, notes = [sorted(group, key=lambda c: c.y) for group in columns]
    if len(left) < 3 or len(left) != len(right) or len(notes) <= len(left):
        return None
    if any(abs(n.box.x0 - c.box.x0) > 1.5 for n in notes):
        return None
    header = [h.text for h in heads]
    rows = []
    for i, (first, second) in enumerate(zip(left, right)):
        if (
            abs(first.x - a.x) > 3
            or abs(second.x - b.x) > 3
            or abs(first.y - second.y) > 2
        ):
            return None
        y0 = max(
            [v for v in ys if v <= first.y]
            + ([(first.y + left[i - 1].y) / 2] if i else [])
        )
        y1 = min(
            [v for v in ys if v > first.y]
            + ([(first.y + left[i + 1].y) / 2] if i + 1 < len(left) else [])
        )
        group = [n for n in notes if y0 <= n.y < y1]
        if not group or abs((group[0].y + group[-1].y) / 2 - first.y) > 3:
            return None
        rows.append(
            (
                [first.text, second.text, line_text(group)],
                [box.x0, y0, box.x1, y1],
                "",
                "",
                header,
            )
        )
    return list(box), header, rows


def double_rule(page, caption, region=None):
    cap = Rect(caption)
    strokes = [d["rect"] for d in page.get_drawings()]
    horizontal = [r for r in strokes if r.width > 90 and r.height < 1]
    vertical = [r for r in strokes if r.height > 5 and r.width < 1]
    candidates = []
    for edge in horizontal:
        if region is not None:
            if (
                abs(edge.x0 - region[0]) > 3
                or abs(edge.x1 - region[2]) > 3
                or not 5 < edge.y0 - region[1] < 26
            ):
                continue
        elif not (0 < cap.x0 - edge.x1 < 30 and cap.y0 < edge.y0 < cap.y1):
            continue
        if not any(
            1 < r.y0 - edge.y0 < 4
            and abs(edge.x0 - r.x0) < 1
            and abs(edge.x1 - r.x1) < 1
            for r in horizontal
        ):
            continue
        dividers = [
            r for r in vertical if edge.x0 < r.x0 < edge.x1 and abs(r.y1 - edge.y0) < 1
        ]
        if not dividers:
            continue
        ranges = []
        for divider in dividers:
            end = divider.y1
            for r in sorted(vertical, key=lambda r: r.y0):
                if abs(divider.x0 - r.x0) < 0.5 and end - 0.5 <= r.y0 <= end + 4:
                    end = r.y1
            ranges.append((divider.y0, end))
        top, end = ranges[0]
        if end - top < 30 or any(
            abs(a - top) > 1 or abs(b - end) > 1 for a, b in ranges
        ):
            continue
        if region is None:
            if not cap.y0 - 5 <= top < end <= cap.y1 + 5:
                continue
        elif abs(region[3] - end) > 3 or not 0 < cap.y0 - end < 16:
            continue
        box = Rect(edge.x0, top - 1, edge.x1, end + 1)
        cells = matrix.cells_in(page, box)
        heads = matrix.heading([c for c in cells if c.y < edge.y0])
        values = [c for c in cells if c.y > edge.y0]
        if len(heads) < 3 or any(c.vertical for c in heads):
            continue
        if any(any(c.box.x0 < r.x0 < c.box.x1 for c in cells) for r in dividers):
            continue
        data = matrix.build_rows(page, box, [values], heads)
        if data and len(data[0]) == len(heads):
            header, rows = data
            candidates.append((list(box), header, [(*row, header) for row in rows]))
    return candidates[0] if len(candidates) == 1 else None


def line_text(cells):
    rows = matrix.group_rows(cells)
    if not rows or any(len(row) != 1 for row in rows):
        return ""
    return "\n".join(row[0].text for row in rows)


def prose_pairs(box, bands):
    if len(bands) < 4:
        return None
    records = []
    starts = set()
    for band in bands:
        if len(band) < 4:
            return None
        x = min(c.box.x0 for c in band)
        left = [c for c in band if c.box.x0 < x + 2]
        right = [c for c in band if c not in left]
        if len(left) < 2 or len(right) < 2:
            return None
        y = min(c.box.x0 for c in right)
        starts.add((round(x), round(y)))
        if max(c.box.x1 for c in left) > y - 2 or max(c.box.x0 for c in right) > y + 2:
            return None
        values = [line_text(left), line_text(right)]
        if not all(values):
            return None
        bounds = [
            box.x0,
            min(c.box.y0 for c in band),
            box.x1,
            max(c.box.y1 for c in band),
        ]
        records.append((values, bounds, "", "", ["", ""]))
    if len(starts) != 1:
        return None
    return list(box), ["", ""], records


def prose_subrows(page, box, bands, ys):
    heads = matrix.heading(bands[0])
    if len(heads) != 3 or len(bands) < 4:
        return None
    header = [c.text for c in heads]
    cuts = [
        d["rect"]
        for d in page.get_drawings()
        if d["rect"].height < 1
        and abs(d["rect"].x0 - heads[1].box.x0) < 3
        and abs(d["rect"].x1 - box.x1) < 10
    ]
    records = []
    for band, top, bottom in zip(bands[1:], ys[1:], ys[2:]):
        dividers = [r.y0 for r in cuts if top < r.y0 < bottom]
        if len(dividers) != 1:
            return None
        divider = dividers[0]
        columns = [[c for c in band if abs(c.box.x0 - h.box.x0) < 2] for h in heads]
        labels, types, prose = columns
        if len(labels) != 1 or len(types) != 2 or sum(map(len, columns)) != len(band):
            return None
        if labels[0].box.x1 >= heads[1].box.x0 or any(
            c.box.x1 >= heads[2].box.x0 for c in types
        ):
            return None
        for i, (start, stop) in enumerate(((top, divider), (divider, bottom))):
            group = [c for c in types if start <= c.y < stop]
            lines = [c for c in prose if start <= c.y < stop]
            value = line_text(lines)
            if (
                len(group) != 1
                or not value
                or any(
                    c.box.y0 < start - 1 or c.box.y1 > stop + 1 for c in lines + group
                )
            ):
                return None
            name = labels[0].text
            cells = [name if not i else "", group[0].text, value]
            records.append(
                (cells, [box.x0, start, box.x1, stop], "", name if i else "", header)
            )
    return list(box), header, records


def read(page, region, caption, layout_kind=None):
    if layout_kind == "mask":
        return table_mask_grid.read(page,region)
    if layout_kind == "compound":
        return compound_grid(page, caption)
    if layout_kind == "side":
        return double_rule(page, caption)
    layout = matrix.separators(page, Rect(region), Rect(caption))
    if not layout:
        return double_rule(page, caption, region)
    box, ys = layout
    cells = matrix.cells_in(page, box)
    if not cells or any(c.vertical for c in cells):
        return None
    bands = [[c for c in cells if a <= c.y < b] for a, b in zip(ys, ys[1:])]
    if not all(bands):
        return None
    return (
        prose_subrows(page, box, bands, ys)
        or prose_pairs(box, bands)
        or parallel_examples(page, box, ys)
    )
