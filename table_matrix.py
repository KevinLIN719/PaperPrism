import re
from dataclasses import dataclass
from unicodedata import normalize

import m1_parse

Rect = m1_parse.pymupdf.Rect


@dataclass
class Cell:
    box: Rect
    text: str
    vertical: bool = False

    @property
    def x(self):
        return (self.box.x0 + self.box.x1) / 2

    @property
    def y(self):
        return (self.box.y0 + self.box.y1) / 2


def content(line):
    values = []
    for span in line["spans"]:
        s = span["text"]
        if span["font"] in ("Dingbats", "ZapfDingbats"):
            s = s.translate(str.maketrans({"3": "✓", "7": "✗"}))
        if re.fullmatch(r"CMSY\d+", span["font"]):
            s = s.replace("⇠", "∼")
        if span["flags"] & 1 and re.fullmatch(r"[−+\-\d]+", s):
            s = s.translate(str.maketrans("−-+0123456789", "⁻⁻⁺⁰¹²³⁴⁵⁶⁷⁸⁹"))
        values.append(s)
    # Preserve literal units and superscripts while expanding typographic ligatures.
    return " ".join(
        "".join(
            normalize("NFKC", c) if 0xFB00 <= ord(c) <= 0xFB06 else c
            for c in "".join(values)
        ).split()
    )


def separators(page, region, caption):
    strokes = [d["rect"] for d in page.get_drawings()]
    aligned = [
        r
        for r in strokes
        if r.height < 1.5
        and abs(r.x0 - region.x0) < 3
        and abs(r.x1 - region.x1) < 3
        and region.y0 - 2 <= r.y0 <= region.y1 + 18
    ]
    if len(aligned) < 3:
        return None
    left, right = region.x0, region.x1
    if caption.y0 > region.y0:
        bottoms = [
            r
            for r in aligned
            if 0 < caption.y0 - r.y0 < 16 and abs(region.y1 - r.y0) < 18
        ]
        if len(bottoms) != 1:
            return None
        end = bottoms[0]
        left, right = end.x0, end.x1
        # Exclude a running page header of nearly, but not exactly, the table width.
        aligned = [
            r
            for r in aligned
            if r.y0 <= end.y0 and abs(r.x0 - left) < 1 and abs(r.x1 - right) < 1
        ]
    elif 0 <= region.y0 - caption.y1 < 6:
        aligned = [r for r in aligned if r.y0 <= region.y1 + 2]
    else:
        return None
    ys = sorted(set(round(r.y0, 2) for r in aligned))
    if len(ys) < 3 or min(b - a for a, b in zip(ys, ys[1:])) < 5:
        return None
    return Rect(left, ys[0], right, ys[-1]), ys


def cells_in(page, box):
    cells = []
    for block in page.get_text("dict", flags=0)["blocks"]:
        for line in block.get("lines", []):
            rect = Rect(line["bbox"])
            if not box.contains((rect.tl + rect.br) * 0.5):
                continue
            text = content(line)
            if not text:
                continue
            # TeX symbol fonts can have large empty descenders. A matching
            # baseline in the same cell gives a tighter row extent.
            spans = line["spans"]
            if any(s["font"].startswith("CMSY") for s in spans):
                regular = [s for s in spans if not s["font"].startswith("CMSY")]
                if regular and all(
                    abs(s["origin"][1] - regular[0]["origin"][1]) < 0.5 for s in spans
                ):
                    rect.y0 = min(s["bbox"][1] for s in regular)
                    rect.y1 = max(s["bbox"][3] for s in regular)
            if not (box + (-1, -1, 1, 1)).contains(rect):
                return []
            vertical = line["dir"][1] < -0.99
            if not vertical and line["dir"][0] < 0.99:
                return []
            cells.append(Cell(rect, text, vertical))
    return cells


def group_rows(cells):
    rows = []
    for c in sorted(cells, key=lambda a: a.y):
        if not rows or c.y - rows[-1][0].y > 2.5:
            rows.append([])
        rows[-1].append(c)
    return [sorted(row, key=lambda c: c.x) for row in rows]


def matches(cell, head):
    a, b = cell.box, head.box
    tolerance = 4 if cell.text.endswith(" / -") and a.width > 20 else 3
    return min(abs(cell.x - head.x), abs(a.x0 - b.x0), abs(a.x1 - b.x1)) <= tolerance


def heading(band):
    if any(c.vertical for c in band):
        return sorted(band, key=lambda c: c.x) if all(c.vertical for c in band) else []
    rows = group_rows(band)
    if len(rows) == 1:
        return rows[0]
    if len(rows) != 2:
        return []
    upper, lower = rows
    if len(lower) == 1 and lower[0].box.x1 < upper[0].box.x0:
        return lower + upper
    if len(upper) == len(lower) and all(matches(a, b) for a, b in zip(upper, lower)):
        return [
            Cell(a.box | b.box, a.text + " " + b.text) for a, b in zip(upper, lower)
        ]
    return []


def multi_heading(page, bands, ys):
    if len(bands) < 3:
        return None
    lines = group_rows(bands[0])
    units = sorted(bands[1], key=lambda c: c.x)
    if (
        len(lines) != 3
        or len(lines[1]) != 1
        or len(lines[0]) < 2
        or len(lines[2]) + 1 != len(units)
    ):
        return None
    parents, key, leaves = lines
    if key[0].box.x1 >= leaves[0].box.x0 or not matches(key[0], units[0]):
        return None
    rules = sorted(
        [
            d["rect"]
            for d in page.get_drawings()
            if ys[0] + 1 < d["rect"].y0 < ys[1] - 1
            and d["rect"].height < 1
            and d["rect"].width > 10
            and d["rect"].x1 > leaves[0].box.x0
            and d["rect"].x0 < leaves[-1].box.x1
        ],
        key=lambda r: r.x0,
    )
    if len(rules) != len(parents):
        return None
    heads = [Cell(key[0].box, key[0].text + " / " + units[0].text)]
    for parent, r in zip(parents, rules):
        if not (r.x0 <= parent.x <= r.x1 and parent.box.y1 <= r.y0 + 1):
            return None
        children = [leaf for leaf in leaves if r.x0 <= leaf.x <= r.x1]
        if not children:
            return None
        for leaf in children:
            if len(heads) >= len(units) or leaf is not leaves[len(heads) - 1]:
                return None
            unit = units[len(heads)]
            if not matches(leaf, unit) or leaf.box.y0 < r.y0 - 1:
                return None
            heads.append(
                Cell(leaf.box, " / ".join((parent.text, leaf.text, unit.text)))
            )
    return heads if len(heads) == len(units) else None


def pair_fragments(row):
    merged = []
    for c in row:
        if (
            merged
            and c.text in ("-", "−", "–")
            and re.fullmatch(r"\d+(?:\.\d+)?\s*/", merged[-1].text)
        ):
            prev = merged.pop()
            if c.box.x0 - prev.box.x1 > 9:
                return []
            c = Cell(prev.box | c.box, prev.text + " " + c.text)
        merged.append(c)
    return merged


def rotated_values(page, row, header):
    if len(row) != 1:
        return row
    words = sorted(
        page.get_text("words", clip=row[0].box + (-0.2, -0.2, 0.2, 0.2)),
        key=lambda w: w[0],
    )
    if len(words) <= len(header):
        return []
    labels = words[: -len(header)]
    metrics = words[-len(header) :]
    if not all(re.fullmatch(r"[-−]?\d+(?:\.\d+)?", w[4]) for w in metrics):
        return []
    return [
        Cell(Rect(labels[0][:4]) | Rect(labels[-1][:4]), " ".join(w[4] for w in labels))
    ] + [Cell(Rect(w[:4]), w[4]) for w in metrics]


def build_rows(page, box, bands, heads):
    rotated = all(h.vertical for h in heads)
    records = []
    group = ""
    pending = False
    offset = None
    columns = [[] for _ in heads]
    for band in bands:
        if (
            len(band) == 1
            and band[0].box.width > box.width * 0.32
            and band[0].x < heads[-1].x
            and not rotated
        ):
            if pending or not band[0].text[0].isalpha() or band[0].box.x0 > box.x0 + 12:
                return None
            group = band[0].text
            pending = True
            continue
        pending = False
        label = ""
        rows = group_rows(band)
        if (
            len(rows) >= 3
            and len(rows[0]) == 1
            and re.match(r"[^:]+:\s*\S", rows[0][0].text)
        ):
            title = rows.pop(0)[0]
            if title.box.x0 > box.x0 + 12 or not title.text[0].isalpha():
                return None
            group = title.text
        for pos, row in enumerate(rows):
            if rotated:
                row = rotated_values(page, row, heads)
            elif len(row) > len(heads):
                row = pair_fragments(row)
            if not row or any(c.vertical for c in row):
                return None
            if offset is None:
                offset = len(row) - len(heads)
            if offset not in (0, 1, 2):
                return None
            skip = 1 if offset == 2 and pos > 0 else 0
            if len(row) + skip != len(heads) + offset:
                return None
            if any(a.box.x1 > b.box.x0 + 0.8 for a, b in zip(row, row[1:])):
                return None
            if not all(matches(c, h) for c, h in zip(row[offset - skip :], heads)):
                return None
            for column, cell in zip(columns, row[offset - skip :]):
                column.append((cell.box.x0, cell.x, cell.box.x1))
            if offset and row[offset - skip - 1].box.x1 >= heads[0].box.x0:
                return None
            if offset == 2 and pos == 0:
                label = row[0].text
            if not any(
                re.search(r"\d", c.text) or c.text in ("-", "−", "–", "N/A")
                for c in row[1:]
            ):
                return None
            y0 = min(c.box.y0 for c in row)
            y1 = max(c.box.y1 for c in row)
            if records and records[-1][1][3] > y0 + 2:
                return None
            records.append(
                (
                    [""] * skip + [c.text for c in row],
                    [box.x0, y0, box.x1, y1],
                    group,
                    label if skip else "",
                )
            )
    if len(records) < 2 or pending:
        return None
    # Each column needs a stable alignment across its data, even when two
    # separate rows happen to line up with different edges of a long header.
    for column, head in zip(columns, heads):
        column.append((head.box.x0, head.x, head.box.x1))
        if min(max(axis) - min(axis) for axis in zip(*column)) > 4:
            return None
    header = [""] * offset + [h.text for h in heads]
    if len(set(h for h in header if h)) != len(heads):
        return None
    return header, records


def split_heading(page, band, heads):
    rows = group_rows(band)
    if len(heads) != 2 or len(rows) < 3 or len(rows[0]) < 3:
        return heads
    count = len(rows[0]) - 1
    if any(len(row) != count + 1 for row in rows):
        return heads
    rect = heads[-1].box
    words = sorted(
        page.get_text("words", clip=rect + (-0.2, -0.2, 0.2, 0.2)), key=lambda w: w[0]
    )
    if len(words) % count or not 1 <= len(words) // count <= 4:
        return heads
    step = len(words) // count
    parts = [words[i : i + step] for i in range(0, len(words), step)]
    if step > 1 and not all(len(group) == 3 and group[1][4] == "=" for group in parts):
        return heads
    labels = [
        Cell(Rect(g[0][:4]) | Rect(g[-1][:4]), " ".join(w[4] for w in g)) for g in parts
    ]
    if not all(abs(c.x - h.x) < 3 for row in rows for c, h in zip(row[1:], labels)):
        return heads
    return [heads[0], *labels]


def spanning_prefix(page, box, bands, heads):
    if len(bands) < 2 or len(heads) < 5:
        return None
    last = group_rows(bands[-1])
    if (
        len(last) != 3
        or len(last[0]) != len(last[2])
        or not 2 <= len(last[0]) < len(heads) - 1
    ):
        return None
    start = len(heads) - len(last[0])
    if len(last[1]) != len(heads) or not all(
        matches(c, h) for c, h in zip(last[1], heads)
    ):
        return None
    previous = build_rows(page, box, bands[:-1], heads)
    if not previous or len(previous[0]) != len(heads):
        return None
    header, rows = previous
    context = " · ".join(h.text + " " + c.text for h, c in zip(heads, last[1][:start]))
    for i, row in enumerate(last):
        if not all(
            matches(c, h) and re.fullmatch(r"[\d.,]+", c.text)
            for c, h in zip(row[-len(last[0]) :], heads[start:])
        ):
            return None
        values = [c.text for c in row]
        bounds = [
            box.x0,
            min(c.box.y0 for c in row),
            box.x1,
            max(c.box.y1 for c in row),
        ]
        rows.append(
            (
                [""] * (len(heads) - len(row)) + values,
                bounds,
                "",
                context if i != 1 else "",
            )
        )
    return header, rows


def stacked_panels(page, box, bands):
    if len(bands) < 5 or len(bands) % 5:
        return None
    records = []
    reference = None
    for start in range(0, len(bands), 5):
        first, title, body, second, continuation = bands[start : start + 5]
        a, b = heading(first), heading(second)
        if len(a) < 4 or len(b) < 3 or len(title) != 1:
            return None
        left = build_rows(page, box, [title, body], a)
        right = build_rows(page, box, [title, continuation], b)
        if not left or not right or not left[0][0] or right[0][0]:
            return None
        if [r[0][0] for r in left[1]] != [r[0][0] for r in right[1]]:
            return None
        if set(left[0]) & set(right[0]):
            return None
        if reference and reference != (left[0], right[0]):
            return None
        reference = (left[0], right[0])
        records.extend((*r, left[0]) for r in left[1])
        records.extend((*r, right[0]) for r in right[1])
    return reference[0], records


def parallel_lists(page, caption):
    cap = Rect(caption)
    strokes = [d["rect"] for d in page.get_drawings()]
    endings = [
        r
        for r in strokes
        if r.height < 1
        and 0 < cap.y0 - r.y0 < 16
        and r.width > page.rect.width * 0.5
        and abs(r.x0 + r.x1 - cap.x0 - cap.x1) < 12
    ]
    if len(endings) != 1:
        return None
    end = endings[0]
    starts = [
        r
        for r in strokes
        if r.height < 1
        and r.y0 < end.y0 - 50
        and abs(r.x0 - end.x0) < 1
        and abs(r.x1 - end.x1) < 1
    ]
    if not starts:
        return None
    start = max(starts, key=lambda r: r.y0)
    box = Rect(start.x0, start.y0, end.x1, end.y1)
    middle = [
        r
        for r in strokes
        if r.height < 1
        and start.y0 + 8 < r.y0 < end.y0 - 1
        and box.width * 0.38 < r.width < box.width * 0.55
    ]
    if len(middle) != 2:
        return None
    left, right = sorted(middle, key=lambda r: r.x0)
    if (
        abs(left.y0 - right.y0) > 1
        or abs(left.x0 - box.x0) > 1
        or abs(right.x1 - box.x1) > 1
        or not 1 < right.x0 - left.x1 < 20
    ):
        return None
    vertical = [
        r
        for r in strokes
        if r.width < 1
        and left.x1 < r.x0 < right.x0
        and start.y0 <= r.y0 < r.y1 <= end.y0
    ]
    if sum(r.height for r in vertical) < box.height * 0.8:
        return None
    cells = cells_in(page, box)
    if not cells or any(
        c.vertical or not (c.box.x1 <= left.x1 + 1 or c.box.x0 >= right.x0 - 1)
        for c in cells
    ):
        return None
    headers = []
    records = []
    counts = []
    for edge in (left, right):
        inside = [c for c in cells if edge.x0 <= c.x <= edge.x1]
        tiers = group_rows([c for c in inside if c.y < edge.y0])
        body = group_rows([c for c in inside if c.y >= edge.y0])
        if len(tiers) != 2 or len(tiers[1]) < 3 or len(body) < 3:
            return None
        parents, heads = tiers
        names = []
        for h in heads:
            matches_above = [p for p in parents if matches(p, h)]
            if len(matches_above) > 1:
                return None
            names.append(" ".join([p.text for p in matches_above] + [h.text]))
        if any(sum(matches(p, h) for h in heads) != 1 for p in parents):
            return None
        headers.append(names)
        counts.append(len(body))
        for row in body:
            if len(row) != len(heads) or not all(
                matches(c, h) for c, h in zip(row, heads)
            ):
                return None
            if not any(re.fullmatch(r"[\d,.]+", c.text) for c in row):
                return None
            bounds = [
                edge.x0,
                min(c.box.y0 for c in row),
                edge.x1,
                max(c.box.y1 for c in row),
            ]
            records.append(([c.text for c in row], bounds, "", "", names))
    if headers[0] != headers[1] or counts[0] - counts[1] not in (0, 1):
        return None
    return list(box), headers[0], records


def detect(page, region, caption):
    layout = separators(page, Rect(region), Rect(caption))
    if not layout:
        return None
    box, ys = layout
    cells = cells_in(page, box)
    bands = [
        [c for c in cells if top <= c.y < bottom] for top, bottom in zip(ys, ys[1:])
    ]
    if not all(bands) or any(
        c.box.y0 + 1 < y < c.box.y1 - 1 for c in cells for y in ys[1:-1]
    ):
        return None
    heads = heading(bands[0])
    first = 1
    if not heads:
        heads = multi_heading(page, bands, ys)
        first = 2
    if not heads or not 2 <= len(heads) <= 48:
        return None
    if len(heads) == 2:
        heads = split_heading(page, bands[first], heads)
        if len(heads) == 2 and not all(
            len(row) == 2 for b in bands[first:] for row in group_rows(b)
        ):
            return None
    data = build_rows(page, box, bands[first:], heads)
    if not data:
        data = spanning_prefix(page, box, bands[first:], heads)
    if not data:
        panels = stacked_panels(page, box, bands)
        return (list(box), *panels) if panels else None
    header, rows = data
    return list(box), header, [(*r, header) for r in rows]


def read(page, item, normalize_box, fallback=None):
    if item.get("rotation") or len(item["regions"]) != 1:
        return None

    def scale(b):
        return [
            v * (page.rect.width if n % 2 == 0 else page.rect.height)
            for n, v in enumerate(b)
        ]

    caption = scale(item["caption_bounds"])
    region = scale(item["regions"][0]["bounds"])
    if item.get("parallel_lists"):
        layout = parallel_lists(page, caption)
    elif item.get("matrix_layout") and fallback:
        layout = fallback(page, region, caption, item["matrix_layout"])
    else:
        layout = detect(page, region, caption)
        if not layout and fallback:
            layout = fallback(page, region, caption)
    if not layout:
        return None
    box, header, records = layout
    return {
        "idx": item["idx"],
        "page": item["page"],
        "caption": item["caption"],
        "bounds": normalize_box(box, page),
        "header": header,
        "extraction": "native_text_matrix",
        "rows": [
            {
                "cells": values,
                "page": item["page"],
                "bounds": normalize_box(bounds, page),
                **({"header": names} if names != header else {}),
                **({"section": section} if section else {}),
                **({"group_label": label} if label else {}),
            }
            for values, bounds, section, label, names in records
        ],
        "warning": (
            "按原表网格分行，单元格里的多行文字整体保留。合并区域仅在起始格显示，请对照原表。"
            if item.get("matrix_layout") == "mask"
            else "按横线与原文列对齐读取。未标明的列标题使用列号，分组与空白请对照原表。"
        ),
    }
