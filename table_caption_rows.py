import re
from itertools import pairwise
from table_measurement_panels import rows_of
from table_centered_metrics import center
from table_above_caption import Rect


def numeric(lines, words):
    groups = rows_of(lines)
    if len(groups) < 4:
        return None
    head = groups[0]
    body = groups[1:]
    if (
        len(groups) == 4
        and len(groups[-1]) == len(groups[-2]) >= 3
        and len(head) != len(groups[-1])
    ):
        # Two stacked headings, e.g. benchmark and shot count.
        stacked = rows_of(words)
        if len(stacked) != 4:
            return None
        top, lower, *body = stacked
        if (
            len(top) != len(lower)
            or len(top) != len(body[0])
            or any(
                abs(center(a) - center(b)) > 2
                or not re.fullmatch(r"\(\d+-shot\)", b[4])
                for a, b in zip(top[1:], lower[1:])
            )
        ):
            return None
        head = [(*a[:4], a[4] + " " + b[4]) for a, b in zip(top, lower)]
    if (
        not 3 <= len(head) <= 16
        or len({w[4] for w in head}) != len(head)
        or any(len(row) != len(head) for row in body)
    ):
        return None
    if any(not re.search("[A-Za-z]", h[4]) for h in head):
        return None
    if any(
        not re.fullmatch(r"(?:\d+(?:\.\d+)?%?(?: \[\d+\][†‡]?)?|[–—-])", w[4])
        for row in body
        for w in row[1:]
    ):
        return None
    columns = list(zip(head, *body))
    if any(max(w[2] for w in a) >= min(w[0] for w in b) for a, b in pairwise(columns)):
        return None
    if any(
        min(
            max(map(anchor, col)) - min(map(anchor, col))
            for anchor in (center, lambda w: w[0], lambda w: w[2])
        )
        > 3
        for col in columns[1:]
    ):
        return None
    return [w[4] for w in head], [([w[4] for w in row], row) for row in body]


def labeled_text(lines, rules):
    if not 5 <= len(rules) <= 50:
        return None
    result = []
    left = None
    used = 0
    for a, b in pairwise(rules):
        parts = sorted(
            (w for w in lines if a < (w[1] + w[3]) / 2 < b), key=lambda w: (w[1], w[0])
        )
        if len(parts) < 2:
            return None
        label = min(parts, key=lambda w: w[0])
        value = [w for w in parts if w is not label]
        if left is None:
            left = value[0][0]
        if (
            label[2] >= left - 2
            or not label[4].endswith(":")
            or abs(value[0][1] - label[1]) > 3
            or any(abs(w[0] - left) > 2 for w in value)
        ):
            return None
        if any(v[1] - u[1] < 4 for u, v in pairwise(value)):
            return None
        used += len(parts)
        result.append(([label[4], "\n".join(w[4] for w in value)], parts))
    keys = [cells[0] for cells, _ in result]
    if used == len(lines) and any(
        len(keys) % n == 0
        and keys == keys[:n] * (len(keys) // n)
        and len(set(keys[:n])) == n
        for n in (2, 3)
    ):
        return ["原表标签", "原文"], result


def grid_segment(page, item, normalize, extract_segment, grid):
    segment = extract_segment(page, item, [grid])
    cells = grid.extract()
    if len(cells) < 3 or not cells[0] or not cells[0][0] or None not in cells[0]:
        return segment
    parents, leaves, *body = cells
    if (
        len(set(filter(None, parents))) < 2
        or not all(leaves)
        or any(not all(row) for row in body)
    ):
        return segment
    names = []
    for index, (parent, leaf) in enumerate(zip(parents, leaves)):
        if parent:
            span = grid.rows[0].cells[index]
            group = parent
        child = grid.rows[1].cells[index]
        if (
            not child
            or not span
            or child[0] < span[0] - 1
            or child[2] > span[2] + 1
            or not re.search("[a-zA-Z]", leaf)
            or not any(re.search(r"\d", row[index]) for row in body)
        ):
            return segment
        names.append(group + " / " + " ".join(leaf.replace("\u00ad", "").split()))
    if len(set(names)) != len(names) or len(segment["rows"]) != len(cells):
        return segment
    segment.update(
        header=names,
        rows=segment["rows"][2:],
        extraction="native_grouped_grid",
        warning="已按原表跨列范围展开两级表头，请对照原表核对单位。",
    )
    return segment


def read(page, item, normalize, extract_segment):
    if not item.get("above_caption") or len(item["regions"]) != 1:
        return None
    bounds = item["regions"][0]["bounds"]
    box = Rect(
        [
            v * (page.rect.width if j % 2 == 0 else page.rect.height)
            for j, v in enumerate(bounds)
        ]
    )
    base = dict(
        idx=item["idx"],
        page=item["page"],
        caption=item["caption"],
        bounds=bounds,
        header=[],
        rows=[],
        warning="请对照原表核对内容。",
    )
    rules = sorted(
        {
            r.y0
            for obj in page.get_drawings()
            if (r := obj["rect"]).height <= 1.5
            and box.y0 <= r.y0 <= box.y1
            and abs(r.x0 - box.x0) < 2
            and abs(r.x1 - box.x1) < 2
        }
    )
    if (
        len(rules) == 1
        and box.y0 < page.rect.height * 0.15
        and box.width
        > 2 * (item["caption_bounds"][2] - item["caption_bounds"][0]) * page.rect.width
    ):
        base["warning"] = "仅定位到本页末段，请向前翻页核对完整表格。"
        return base
    if any((box & Rect(i["bbox"])).get_area() > 10 for i in page.get_image_info()):
        base["warning"] = "原表含图片，已保留图文排版。"
        return base
    if not rules:
        # Never promote an embedded sub-table to the complete table.
        grids = [
            t
            for t in page.find_tables().tables
            if all(abs(a - b) < 1 for a, b in zip(t.bbox, box))
        ]
        if len(grids) == 1:
            return grid_segment(page, item, normalize, extract_segment, grids[0])
    lines = [
        (*l["bbox"], "".join(s["text"] for s in l["spans"]).strip())
        for b in page.get_text("dict", clip=box, flags=0)["blocks"]
        for l in b.get("lines", [])
    ]
    if any(not w[4] or "\ufffd" in w[4] for w in lines):
        return base
    result = labeled_text(lines, rules) or numeric(
        lines, page.get_text("words", clip=box, flags=0)
    )
    if result:
        base["header"], records = result
        base["extraction"] = "native_caption_rows"
        for cells, parts in records:
            rect = [box.x0, min(w[1] for w in parts), box.x1, max(w[3] for w in parts)]
            base["rows"].append(
                dict(cells=cells, page=item["page"], bounds=normalize(rect, page))
            )
    return base
