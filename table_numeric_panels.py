import re

import m1_parse
import table_glyphs

NUMBER = re.compile(r"[+−-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?%?")
PERIOD = re.compile(r"(?:19|20)\d\d(?:\s*[-–—/]\s*\d{2,4})?")


def center(word):
    return (word[0] + word[2]) / 2


def lines(words):
    result = []
    for word in sorted(words, key=lambda w: (w[1] + w[3]) / 2):
        if not result or abs(sum(word[1:4:2]) - sum(result[-1][0][1:4:2])) > 6:
            result.append([])
        result[-1].append(word)
    return [sorted(row, key=center) for row in result]


def text(words):
    return " ".join(w[4] for row in lines(words) for w in row)


def decimal_aligned(column, points):
    if not all("." in w[4] for w in column):
        return False
    positions = []
    for x0, y0, x1, y1, *_ in column:
        matches = [x for x, y in points if x0 <= x <= x1 and y0 <= y <= y1]
        if len(matches) != 1:
            return False
        positions.append(matches[0])
    return max(positions) - min(positions) < 1


def pair_statistics(records, stats, points):
    pattern = None
    result = []
    for (_, values, _), line in zip(records, stats):
        if not line or not 0 < min(w[1] for w in line) - min(w[1] for w in values) < 20:
            return None
        slots = {}
        for w in line:
            matches = [
                i for i, v in enumerate(values) if decimal_aligned([w, v], points)
            ]
            if len(matches) != 1 or matches[0] in slots:
                return None
            slots[matches[0]] = w
        if pattern is not None and pattern != set(slots):
            return None
        pattern = set(slots)
        result.append(slots)
    return result


def label_text(words, powers):
    parts = []
    for w in words:
        value = w[4]
        for x, y, suffix in powers:
            if w[0] <= x < w[2] and w[1] <= y <= w[3] and value.endswith(suffix):
                value = value[: -len(suffix)] + suffix.translate(
                    str.maketrans(
                        "0123456789abcdefghijklmnoprstuvwxyz",
                        "⁰¹²³⁴⁵⁶⁷⁸⁹ᵃᵇᶜᵈᵉᶠᵍʰⁱʲᵏˡᵐⁿᵒᵖʳˢᵗᵘᵛʷˣʸᶻ",
                    )
                )
        parts.append(re.sub(r"([≤≥])(?=\w)", r"\1 ", value))
    return " ".join(parts)


def read_headers(head, spans, ranges, label_end):
    parents = [""] * len(ranges)
    for span in spans:
        children = [
            i
            for i, (lo, hi) in enumerate(ranges)
            if span.x0 - 2 <= (lo + hi) / 2 <= span.x1 + 2
        ]
        if len(children) < 2 or any(parents[i] for i in children):
            return None
        words = [
            w
            for w in head
            if w[3] <= span.y0 + 1 and span.x0 - 1 <= w[0] and w[2] <= span.x1 + 1
        ]
        if not words:
            return None
        for i in children:
            parents[i] = text(words)
        head = [w for w in head if w not in words]
    centers = [(a + b) / 2 for a, b in ranges]
    boundary = (label_end + ranges[0][0]) / 2
    slots = [[] for _ in ranges]
    label = []
    for word in head:
        if center(word) < boundary:
            label.append(word)
            continue
        i = min(range(len(centers)), key=lambda k: abs(centers[k] - center(word)))
        slots[i].append(word)
    result = [text(label)]
    for i, words in enumerate(slots):
        if not words:
            return None
        mid = (min(w[0] for w in words) + max(w[2] for w in words)) / 2
        if abs(mid - centers[i]) > max(7, (ranges[i][1] - ranges[i][0]) * 0.4):
            return None
        result.append(" / ".join(filter(None, [parents[i], text(words)])))
    if len(set(result)) != len(result) or not any(
        ch.isalpha() for ch in " ".join(result)
    ):
        return None
    return result


def read(page, item, normalize):
    regions = [r for r in item["regions"] if r["page"] == item["page"]]
    if len(regions) != 1:
        return None
    box = m1_parse.pymupdf.Rect(
        [
            v * (page.rect.width if i % 2 == 0 else page.rect.height)
            for i, v in enumerate(regions[0]["bounds"])
        ]
    )
    rules = [
        d["rect"]
        for d in page.get_drawings()
        if d["rect"].height <= 1.5
        and d["rect"].width > 10
        and (box + (-2, -2, 2, 2)).contains(d["rect"])
    ]
    full = sorted(
        r.y0 for r in rules if abs(r.x0 - box.x0) < 3 and abs(r.x1 - box.x1) < 3
    )
    if len(full) != 3 or abs(full[0] - box.y0) > 3 or abs(full[-1] - box.y1) > 3:
        return None
    top, middle, bottom = full
    spans = [r for r in rules if r.y0 not in full]
    if any(not top < r.y0 < middle for r in spans):
        return None
    # Default "words" flags can silently omit undecodable math signs.
    words = page.get_text("words", clip=box + (-1, -1, 1, 1), flags=0)
    if not words or len(words) > 5000:
        return None
    restored = any("\ufffd" in w[4] for w in words)
    if restored:
        words = table_glyphs.restore(page, words)
        if not words:
            return None
    head = [w for w in words if (w[1] + w[3]) / 2 < middle]
    body = [w for w in words if middle <= (w[1] + w[3]) / 2 <= bottom]
    if not head or len(head) + len(body) != len(words):
        return None
    records, section, pending = [], "", False
    stats = []
    for line in lines(body):
        if all(
            w[4].startswith("(") and w[4].endswith(")") and NUMBER.fullmatch(w[4][1:-1])
            for w in line
        ):
            if pending or not records or stats[-1]:
                return None
            stats[-1] = line
            continue
        if PERIOD.fullmatch(text(line)) and abs(line[0][0] - box.x0) < 4:
            if pending:
                return None
            section, pending = text(line), True
            continue
        n = len(line)
        while n and NUMBER.fullmatch(line[n - 1][4]):
            if n >= 2 and line[n - 2][4] in ("<", ">", "≤", "≥"):
                break
            n -= 1
        if (
            not n
            or not 2 <= len(line) - n <= 20
            or not (
                any(c.isalpha() for c in text(line[:n]))
                or re.fullmatch(r"\(\d+\) (?:19|20)\d\d[–-]\d{4}", text(line[:n]))
            )
        ):
            return None
        # A numeric suffix alone is insufficient. A large gutter inside the
        # presumed label can conceal a dataset, parameter or another metric.
        if any(
            right[0] - left[2] > 0.65 * max(left[3] - left[1], right[3] - right[1])
            for left, right in zip(line[:n], line[1:n])
        ):
            return None
        records.append((line[:n], line[n:], section))
        stats.append([])
        pending = False
    if (
        pending
        or len(records) < 3
        or len({len(values) for _, values, _ in records}) != 1
    ):
        return None
    columns = list(zip(*(values for _, values, _ in records)))
    ranges = [(min(w[0] for w in col), max(w[2] for w in col)) for col in columns]
    label_end = max(w[2] for label, _, _ in records for w in label)
    spans_raw = [
        s
        for b in page.get_text("rawdict", clip=box, flags=0)["blocks"]
        for line in b.get("lines", [])
        for s in line["spans"]
    ]
    points = [
        (c["bbox"][0], (c["bbox"][1] + c["bbox"][3]) / 2)
        for s in spans_raw
        for c in s["chars"]
        if c["c"] == "."
    ]
    powers = []
    for span in spans_raw:
        if span["flags"] & 1:
            suffix = "".join(c["c"] for c in span["chars"])
            if span["origin"][0] >= ranges[0][0] or not re.fullmatch(
                "[0-9]+|[a-pr-z]", suffix
            ):
                return None
            powers.append((*span["origin"], suffix))
    paired = (
        pair_statistics(records, stats, points) if any(stats) else [{} for _ in records]
    )
    if not paired:
        return None
    for col in columns:
        if (
            min(
                max(fn(w) for w in col) - min(fn(w) for w in col)
                for fn in (center, lambda w: w[0], lambda w: w[2])
            )
            > 2
        ):
            if not decimal_aligned(col, points):
                return None
    if any(
        lo - previous < 3
        for (lo, _), previous in zip(ranges, [label_end] + [b for a, b in ranges])
    ):
        return None
    header = read_headers(head, spans, ranges, label_end)
    if not header:
        return None
    rows = []
    for (label, values, section), extra in zip(records, paired):
        row_words = label + values + list(extra.values())
        bounds = [
            min(w[0] for w in row_words),
            min(w[1] for w in row_words),
            max(w[2] for w in row_words),
            max(w[3] for w in row_words),
        ]
        rows.append(
            {
                "cells": [label_text(label, powers)]
                + [
                    w[4] + (" " + extra[i][4] if i in extra else "")
                    for i, w in enumerate(values)
                ],
                "page": item["page"],
                "bounds": normalize(bounds, page),
                "section": section,
            }
        )
    return {
        "idx": item["idx"],
        "page": item["page"],
        "caption": item["caption"],
        "header": header,
        "rows": rows,
        "bounds": normalize(box, page),
        "extraction": "native_numeric_outlines"
        if restored
        else "native_numeric_panels",
        "warning": (
            "部分符号按原页矢量字形匹配，请核对比较符号和正负号。" if restored else ""
        )
        + ("括号内数值按小数点对齐保留，含义请参阅原表注释。" if any(stats) else "")
        + "按原表各页的对齐位置读取，请核对列标题、期间和单位。",
    }
