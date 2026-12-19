from dataclasses import dataclass
import re

import m1_parse

Rect = m1_parse.pymupdf.Rect


@dataclass
class Rule:
    y: float
    weight: float
    edges: list

    def aligned(self, other):
        return (
            abs(self.edges[0] - other.edges[0]) <= 1
            and abs(self.edges[-1] - other.edges[-1]) <= 1
        )


def rules(page):
    groups = {}
    bridges = {}
    for path in page.get_drawings():
        weight = path.get("width") or 0
        if not 0 < weight <= 2:
            continue
        for item in path.get("items", []):
            if item[0] != "l":
                continue
            a, b = item[1:3]
            if abs(a.y - b.y) > 0.15 or abs(a.x - b.x) < 2:
                continue
            target = bridges if abs(a.x - b.x) < 6 else groups
            target.setdefault((round(a.y, 1), round(weight, 2)), set()).add(
                tuple(sorted((a.x, b.x)))
            )
    result = []
    for (y, weight), strokes in sorted(groups.items()):
        for left, right in sorted(strokes):
            # A short explicit connector at a group boundary is a spacer,
            # never a data column. Do not bridge empty gaps of the same size.
            if result and result[-1].y == y and result[-1].weight == weight:
                prev = result[-1].edges[-1]
                if any(
                    abs(a - prev) < 0.2 and abs(b - left) < 0.2
                    for a, b in bridges.get((y, weight), ())
                ):
                    result[-1].edges.append(right)
                    continue
            if (
                result
                and result[-1].y == y
                and result[-1].weight == weight
                and -0.5 <= left - result[-1].edges[-1] <= 1.6
            ):
                result[-1].edges.append(right)
            else:
                result.append(Rule(y, weight, [left, right]))
    return result


def locate(page, caption, captions):
    # Bilingual captions often have a trailing unit against the right margin.
    # A heavier top and bottom with an intervening segmented header rule
    # distinguish the table from nearby diagrams or a column of running text.
    if not re.search(r"表\s*\d", caption["text"]):
        return None
    cap = Rect(caption["bbox"])
    lines = rules(page)
    candidates = []
    for top in lines:
        if not (
            0 < top.y - cap.y1 < 14
            and len(top.edges) >= 3
            and top.edges[0] - 3 <= cap.x0
            and cap.x1 <= top.edges[-1] + 3
        ):
            continue
        aligned = [r for r in lines if r.y > top.y and top.aligned(r)]
        bottom = next((r for r in aligned if r.weight >= 0.9 * top.weight), None)
        if not bottom or not 24 <= bottom.y - top.y <= page.rect.height * 0.7:
            continue
        mid = [r for r in aligned if r.y < bottom.y]
        if (
            not mid
            or not 7 <= mid[0].y - top.y <= 50
            or len(mid[0].edges) < 3
            or mid[0].weight > top.weight * 0.8
            or len(bottom.edges) < 3
        ):
            continue
        box = Rect(top.edges[0], top.y, top.edges[-1], bottom.y)
        if any(
            (box & Rect(c["bbox"])).get_area() > 1 for c in captions if c is not caption
        ):
            continue
        if not page.get_text("text", clip=box).strip():
            continue
        candidates.append(list(box))
    return candidates[0] if len(candidates) == 1 else None


def text_lines(page, box):
    lines = []
    for block in page.get_text("dict", flags=0)["blocks"]:
        for line in block.get("lines", []):
            rect = Rect(line["bbox"])
            text = " ".join("".join(s["text"] for s in line["spans"]).split())
            if not text or not box.contains((rect.tl + rect.br) * 0.5):
                continue
            if (
                not (box + (-3, -1, 3, 1)).contains(rect)
                or line.get("dir", (1, 0))[0] < 0.99
            ):
                return []
            lines.append((rect, text))
    return lines


def columns(lines, edges):
    cells = [[] for _ in edges[1:]]
    for rect, text in lines:
        slots = [
            i
            for i, (left, right) in enumerate(zip(edges, edges[1:]))
            if left - 2 <= rect.x0 and rect.x1 <= right + 3
        ]
        if len(slots) != 1:
            return None
        cells[slots[0]].append((rect, text))
    if not all(cells):
        return None
    result = []
    for cell in cells:
        # Keep superscript reference numbers next to the label they qualify.
        cell.sort(key=lambda part: part[0].x0)
        if len(cell) > 1 and not all(
            re.fullmatch(r"\[\d+\]|[*†‡]", t) for _, t in cell[1:]
        ):
            return None
        result.append("".join(text for _, text in cell))
    return result


def parallel_header(heads, strokes, top, divider):
    groups = top.edges[1:]
    splits = [
        r
        for r in strokes
        if top.y < r.y < divider.y
        and top.edges[0] - 1 <= r.edges[0]
        and r.edges[-1] <= top.edges[-1] + 1
    ]
    splits.sort(key=lambda r: r.edges[0])
    if len(splits) != len(groups) - 1 or len(splits) < 2:
        return None
    if abs(top.edges[1] - divider.edges[1]) > 1:
        return None
    index = 1
    for split, left, right in zip(splits, groups, groups[1:]):
        if (
            abs(split.y - splits[0].y) > 0.5
            or len(split.edges) < 3
            or not -1 <= split.edges[0] - left <= 5
            or abs(split.edges[-1] - right) > 1
        ):
            return None
        for boundary in split.edges[1:]:
            index += 1
            if index >= len(divider.edges) or abs(boundary - divider.edges[index]) > 1:
                return None
    if index != len(divider.edges) - 1:
        return None
    cut = splits[0].y
    upper = [(r, t) for r, t in heads if r.x0 >= groups[0] and r.y1 <= cut]
    parent = columns(upper, groups)
    if not parent:
        return None
    lower = []
    for rect, text in sorted(heads, key=lambda p: p[0].x0):
        if (rect, text) in upper:
            continue
        if rect.x0 >= groups[0] and rect.y0 < cut:
            return None
        # Some mathematical labels use a different font for the unit.
        if lower and re.fullmatch(r"\([^()]+\)", text):
            previous, label = lower.pop()
            if abs(previous.x1 - rect.x0) > 2 or abs(previous.y1 - rect.y1) > 2:
                return None
            rect, text = previous | rect, label + " " + text
        lower.append((rect, text))
    names = columns(lower, divider.edges)
    if not names:
        return None
    labels = [p for p, s in zip(parent, splits) for _ in s.edges[1:]]
    return [names[0]] + [p + " / " + n for p, n in zip(labels, names[1:])]


def bands(lines, separators):
    result = []
    for top, bottom in zip(separators, separators[1:]):
        band = [(r, t) for r, t in lines if top <= (r.y0 + r.y1) / 2 < bottom]
        if not band or any(r.y0 < top - 0.5 or r.y1 > bottom + 0.5 for r, _ in band):
            return []
        result.append(band)
    return result


def extract_rows(grouped, edges):
    rows = []
    for band in grouped:
        groups = []
        for rect, text in sorted(band, key=lambda cell: cell[0].y1):
            if not groups or rect.y1 - groups[-1][0][0].y1 > 6:
                groups.append([])
            groups[-1].append((rect, text))
        for group in groups:
            cells = columns(group, edges)
            if not cells:
                return []
            rows.append(
                (cells, min(r.y0 for r, _ in group), max(r.y1 for r, _ in group))
            )
    return rows


def paired_rows(grouped, edges):
    if len(grouped) < 2 or len(edges) < 4:
        return []
    result = []
    for band in grouped:
        label = [(r, t) for r, t in band if r.x1 <= edges[1] + 1]
        if len(label) != 1:
            return []
        values = extract_rows([[line for line in band if line not in label]], edges[1:])
        if len(values) != 2:
            return []
        rect, text = label[0]
        center = (rect.y0 + rect.y1) / 2
        if not values[0][2] - 1 < center < values[1][1] + 1:
            return []
        for n, (cells, y0, y1) in enumerate(values):
            result.append(([text if not n else "", *cells], y0, y1))
    return result


def prose_rows(grouped, edges):
    if len(grouped) < 3 or len(edges) != 3:
        return []
    result = []
    for band in grouped:
        key = [(r, t) for r, t in band if r.x1 <= edges[1] + 1]
        value = sorted(
            ((r, t) for r, t in band if r.x0 >= edges[1] - 1),
            key=lambda line: line[0].y0,
        )
        if len(key) != 1 or not value or len(value) + 1 != len(band):
            return []
        if any(a[0].y1 > b[0].y0 + 1 for a, b in zip(value, value[1:])):
            return []
        center = (key[0][0].y0 + key[0][0].y1) / 2
        if not value[0][0].y0 <= center <= value[-1][0].y1:
            return []
        result.append(
            (
                [key[0][1], "\n".join(t for _, t in value)],
                min(r.y0 for r, _ in band),
                max(r.y1 for r, _ in band),
            )
        )
    return result


def hierarchical_header(heads, strokes, top, divider, edges):
    partial = [
        r
        for r in strokes
        if top.y < r.y < divider.y
        and abs(r.edges[0] - top.edges[-2]) <= 1
        and abs(r.edges[-1] - top.edges[-1]) <= 1
        and len(r.edges) > 2
    ]
    if len(partial) != 1:
        return None
    split = partial[0]
    if any(min(abs(edge - x) for x in edges) > 1.6 for edge in top.edges + split.edges):
        return None
    nested = [(r, t) for r, t in heads if r.y0 > split.y and r.x0 >= split.edges[0] - 1]
    parent = columns([line for line in heads if line not in nested], top.edges)
    child = columns(nested, split.edges)
    if not parent or not child:
        return None
    labels = []
    for left, right in zip(edges, edges[1:]):
        groups = [
            i
            for i, (a, b) in enumerate(zip(top.edges, top.edges[1:]))
            if a - 1.6 <= left and right <= b + 1.6
        ]
        if len(groups) != 1:
            return None
        label = parent[groups[0]]
        if groups[0] == len(parent) - 1:
            sub = [
                i
                for i, (a, b) in enumerate(zip(split.edges, split.edges[1:]))
                if a - 1.6 <= left and right <= b + 1.6
            ]
            if len(sub) != 1:
                return None
            label += " / " + child[sub[0]]
        labels.append(label)
    return labels


def grouped_rows(grouped, edges, header):
    rows = []
    for band in grouped:
        cells = [[] for _ in header]
        for rect, text in band:
            at = [
                i
                for i, (left, right) in enumerate(zip(edges, edges[1:]))
                if left - 1 <= rect.x0 and rect.x1 <= right + 1
            ]
            if len(at) != 1:
                return []
            cells[at[0]].append((rect, text))
        count = max(map(len, cells))
        if count < 1 or any(len(col) not in (1, count) for col in cells):
            return []
        shared = [n for n, col in enumerate(cells) if len(col) == 1 and count > 1]
        if len(header) - len(shared) < 3:
            return []
        for col in cells:
            col.sort(key=lambda cell: cell[0].y1)
        baseline = []
        for i in range(count):
            row = [col[i] for col in cells if len(col) == count]
            if max(r.y1 for r, _ in row) - min(r.y1 for r, _ in row) > 3:
                return []
            y0, y1 = min(r.y0 for r, _ in row), max(r.y1 for r, _ in row)
            if baseline and baseline[-1][1] > y0 + 1:
                return []
            baseline.append((y0, y1))
        middle = (baseline[0][0] + baseline[-1][1]) / 2
        for n in shared:
            rect, text = cells[n][0]
            if abs((rect.y0 + rect.y1) / 2 - middle) > 3 or re.fullmatch(
                r"[\s\d.,+%−-]+", text
            ):
                return []
        context = " · ".join(header[n] + " " + cells[n][0][1] for n in shared)
        for i, (y0, y1) in enumerate(baseline):
            values = [col[i][1] if i < len(col) else "" for col in cells]
            rows.append((values, y0, y1, context if i else ""))
    return rows


def read(page, item, normalize):
    if not item.get("segmented_rules") or len(item["regions"]) != 1:
        return None
    box = Rect(
        [
            v * (page.rect.width if i % 2 == 0 else page.rect.height)
            for i, v in enumerate(item["regions"][0]["bounds"])
        ]
    )
    strokes = rules(page)
    aligned = [
        r
        for r in strokes
        if abs(r.edges[0] - box.x0) < 1
        and abs(r.edges[-1] - box.x1) < 1
        and box.y0 - 0.5 <= r.y <= box.y1 + 0.5
    ]
    if (
        len(aligned) < 3
        or abs(aligned[0].y - box.y0) > 1
        or abs(aligned[-1].y - box.y1) > 1
    ):
        return None
    top, divider = aligned[:2]
    edges = divider.edges
    if any(
        len(r.edges) != len(edges)
        or any(abs(x - y) > 1 for x, y in zip(r.edges, edges))
        for r in aligned[2:]
    ):
        return None
    lines = text_lines(page, box)
    heads = [(r, t) for r, t in lines if r.y1 <= divider.y]
    body = [(r, t) for r, t in lines if r.y0 >= divider.y]
    if not body or len(heads) + len(body) != len(lines):
        return None
    note = ""
    parent = None
    header = None
    if 3 < len(top.edges) < len(edges):
        header = parallel_header(heads, strokes, top, divider)
    if header:
        pass
    elif 3 < len(top.edges) < len(edges) and len(aligned) >= 4:
        parent = hierarchical_header(heads, strokes, top, divider, edges)
        if not parent:
            return None
        data_start = aligned[2].y
        heads = [line for line in body if line[0].y1 <= data_start]
        values = [line for line in body if line[0].y0 >= data_start]
        if len(values) + len(heads) != len(body):
            return None
        body = values
        aligned = aligned[1:]
    elif len(top.edges) != len(edges):
        # One spanning title above all value columns. Preserve its exact text.
        if len(top.edges) != 3 or abs(top.edges[1] - edges[1]) > 1:
            return None
        subrules = [
            r
            for r in strokes
            if top.y < r.y < divider.y
            and len(r.edges) == len(edges) - 1
            and all(abs(x - y) <= 1 for x, y in zip(r.edges, edges[1:]))
        ]
        if len(subrules) != 1:
            return None
        spanning = [
            (r, t) for r, t in heads if r.x0 >= edges[1] and r.y1 <= subrules[0].y
        ]
        if len(spanning) != 1:
            return None
        head = spanning[0]
        heads.remove(head)
        if any(r.y0 < subrules[0].y for r, _ in heads if r.x0 >= edges[1]):
            return None
        note = head[1]
    elif any(abs(a - b) > 1 for a, b in zip(top.edges, edges)):
        return None
    header = header or columns(heads, edges)
    if not header:
        return None
    grouped = bands(body, [r.y for r in aligned[1:]])
    warning = "依据原表分段横线定位各列，请对照原页核对表头和单位。"
    if parent:
        rows = grouped_rows(grouped, edges, header)
        header = [group + " / " + name for group, name in zip(parent, header)]
        warning = "多层表头按原文分组顺序展开，跨行标签只在每组首行显示。"
    else:
        rows = extract_rows(grouped, edges) or prose_rows(grouped, edges)
        if not rows:
            paired = paired_rows(grouped, edges)
            rows = [
                (*row, paired[i - 1][0][0] if i % 2 else "")
                for i, row in enumerate(paired)
            ]
            warning = "首列为跨行标签，每组仅在第一行显示，第二行留空。请核对原表单位。"
        else:
            rows = [(*row, "") for row in rows]
    if len(rows) < 2:
        return None
    unit = re.search(r"\s([%％]|ms|s)\s*$", item["caption"])
    if unit:
        note = (note + " " + unit[1]).strip()
    return {
        "idx": item["idx"],
        "page": item["page"],
        "caption": item["caption"],
        "header": header,
        "header_note": note,
        "bounds": normalize(box, page),
        "rows": [
            {
                "cells": cells,
                "page": item["page"],
                "bounds": normalize([box.x0, y0, box.x1, y1], page),
                **({"group_label": group} if group else {}),
            }
            for cells, y0, y1, group in rows
        ],
        "extraction": "native_segmented_rules",
        "warning": warning,
    }
