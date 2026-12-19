import re

import table_glyphs
from table_cells import Cell, Rect, source_row


def split_columns(cells, edges):
    columns = [[] for _ in edges[1:]]
    for c in cells:
        slots = [
            i
            for i, (a, b) in enumerate(zip(edges, edges[1:]))
            if a - 1 <= c.box.x0 and c.box.x1 <= b + 1
        ]
        if len(slots) != 1:
            return None
        columns[slots[0]].append(c)
    return columns if all(columns) else None


def heading(cells):
    text = ""
    for cell in sorted(cells, key=lambda c: c.y):
        text += ("" if not text or cell.value.startswith("-") else " ") + cell.value
    return text


def locate(page, caption, others, normalize, page_number):
    cap = Rect(caption)
    rules = sorted(
        (
            r
            for r in (d["rect"] for d in page.get_drawings())
            if r.height < 1
            and r.width >= cap.width * 0.95
            and abs(r.x0 - cap.x0) < 3
            and r.y0 < cap.y0
        ),
        key=lambda r: r.y0,
    )
    if (
        len(rules) < 4
        or cap.y0 - rules[-1].y0 > 50
        or any(abs(r.x1 - rules[0].x1) > 2 for r in rules)
    ):
        return None
    box = Rect(rules[0].x0, rules[0].y0 - 1, rules[0].x1, rules[-1].y0 + 1)
    if any(box.intersects(Rect(other)) for other in others):
        return None
    probe = {
        "idx": None,
        "page": page_number,
        "caption": "",
        "rotation": 90,
        "regions": [{"page": page_number, "bounds": normalize(box, page)}],
    }
    return list(box) if read(page, probe, normalize) else None


def read(page, item, normalize):
    regions = [r for r in item["regions"] if r["page"] == item["page"]]
    if len(regions) != 1:
        return None
    box = Rect(
        [
            v * (page.rect.height if i % 2 else page.rect.width)
            for i, v in enumerate(regions[0]["bounds"])
        ]
    )
    strokes = [
        d["rect"]
        for d in page.get_drawings()
        if (box + (-2, -2, 2, 2)).contains(d["rect"])
    ]
    full = sorted(
        r.y0
        for r in strokes
        if r.height < 1 and abs(r.x0 - box.x0) < 2 and abs(r.x1 - box.x1) < 2
    )
    if (
        not 4 <= len(full) <= 20
        or abs(full[0] - box.y0) > 3
        or abs(full[-1] - box.y1) > 3
    ):
        return None
    cuts = sorted(
        {
            round(r.x0, 1)
            for r in strokes
            if r.height > 5 and r.width < 1 and full[0] < r.y0 < full[1]
        }
    )
    if not 3 <= len(cuts) <= 24 or cuts[0] - box.x0 < 30:
        return None
    edges = [box.x0, *cuts, box.x1]
    sections = {}
    titles = []
    values = []
    symbols = None
    folio = False
    for block in page.get_text("dict", clip=box, flags=0)["blocks"]:
        for line in block.get("lines", []):
            text = "".join(s["text"] for s in line["spans"]).strip()
            if not text:
                continue
            c = Cell(Rect(line["bbox"]), text)
            # The original upright page number may overprint a landscape table.
            if (
                item.get("rotation") == 90
                and not folio
                and line["dir"][1] < -0.99
                and text == str(item["page"])
                and abs(c.y - page.rect.height / 2) < 1
                and c.x > page.rect.width * 0.86
            ):
                folio = True
                continue
            band = next(
                (i for i, (a, b) in enumerate(zip(full, full[1:])) if a < c.y < b), None
            )
            if "�" in text:
                if band != 0 or not text.startswith("�") or text.count("�") != 1:
                    return None
                if symbols is None:
                    symbols = table_glyphs.page_symbols(page)
                x, y = line["spans"][0]["origin"]
                if [
                    s
                    for gx, gy, s in symbols
                    if abs(gx - x) < 0.01 and abs(gy - y) < 0.01
                ] != ["∑"]:
                    return None
                c.value = "∑" + text[1:]
            if (
                band is None
                or c.box.y0 < full[band] - 1
                or c.box.y1 > full[band + 1] + 1
            ):
                return None
            if abs(line["dir"][1]) > 0.99 and band and c.box.x1 < cuts[0]:
                if band in sections or not any(ch.isalpha() for ch in text):
                    return None
                sections[band] = c
            elif line["dir"][0] > 0.99:
                (values if band else titles).append(c)
            else:
                return None
    if len(sections) < 2 or len(values) > 5000:
        return None
    columns = split_columns(titles, edges)
    if not columns:
        return None
    subrules = [
        r.y0
        for r in strokes
        if r.height < 1
        and abs(r.x0 - cuts[0]) < 2
        and abs(r.x1 - box.x1) < 2
        and full[0] < r.y0 < full[1]
    ]
    header = [heading(columns[0])]
    coarse = [header[0]]
    limits = [box.x0, cuts[0]]
    pattern = None
    for col, a, b in zip(columns[1:], edges[1:], edges[2:]):
        if not subrules:
            if any(abs(c.x - (a + b) / 2) > 4 for c in col):
                return None
            header.append(heading(col))
        else:
            if len(subrules) != 1:
                return None
            parents = [c for c in col if c.y < subrules[0]]
            leaves = sorted([c for c in col if c.y >= subrules[0]], key=lambda c: c.x)
            if (
                len(parents) != 1
                or abs(parents[0].x - (a + b) / 2) > 3
                or len(leaves) < 2
            ):
                return None
            coarse.append(parents[0].value)
            clusters = []
            for leaf in leaves:
                if not clusters or leaf.x - clusters[-1][0].x > 2:
                    clusters.append([])
                clusters[-1].append(leaf)
            if len(clusters) < 2 or any(
                len(group) != len(clusters[0]) for group in clusters
            ):
                return None
            names = [heading(group) for group in clusters]
            leaves = [
                Cell(
                    Rect(min(c.box.x0 for c in g), 0, max(c.box.x1 for c in g), 1), name
                )
                for g, name in zip(clusters, names)
            ]
            if pattern and names != pattern:
                return None
            pattern = names
            for left, right in zip(leaves, leaves[1:]):
                if left.box.x1 >= right.box.x0:
                    return None
                limits.append((left.x + right.x) / 2)
            header.extend(parents[0].value + " / " + name for name in names)
        limits.append(b)
    if len(set(header)) != len(header):
        return None
    lines = []
    for cell in sorted(values, key=lambda c: c.y):
        if not lines or cell.y - lines[-1][0].y > 2:
            lines.append([])
        lines[-1].append(cell)
    records = []
    for line in lines:
        ranked = bool(pattern and len(line) == len(coarse) and line[0].y > full[-2])
        cols = split_columns(line, edges if ranked else limits)
        if not cols or any(len(col) != 1 for col in cols):
            return None
        row = [col[0] for col in cols]
        metric = (
            r"\d+(?:\.\d+)? \(rank=\d+\)" if ranked else r"(?:[+−-]\s*)?\d+(?:\.\d+)?%?"
        )
        if not any(ch.isalpha() for ch in row[0].value) or any(
            not re.fullmatch(metric, c.value) for c in row[1:]
        ):
            return None
        i = next(
            (i for i, (a, b) in enumerate(zip(full, full[1:])) if a < row[0].y < b),
            None,
        )
        record = source_row(row, coarse if ranked else header, item, normalize, page)
        if i in sections:
            if sections[i].box.x1 >= row[0].box.x0:
                return None
            record["section"] = sections[i].value
        records.append(record)
    if not all(
        sum(r.get("section") == s.value for r in records) >= 2
        for s in sections.values()
    ):
        return None
    return {
        "idx": item["idx"],
        "page": item["page"],
        "caption": item["caption"],
        "header": header,
        "rows": records,
        "bounds": normalize(box, page),
        "extraction": "native_section_matrix",
        "warning": (
            "原页页码与表格重叠，已排除独立页码，请核对覆盖处的数值。" if folio else ""
        )
        + ("表头求和符号按原页字形匹配。" if symbols else "")
        + "按竖排分组和原表列线读取，保留各组标题。粗体和下划线等强调样式请对照原表。",
    }
