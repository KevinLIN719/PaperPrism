import re

from table_glyphs import page_symbols
from table_segmented_rules import Rect


def parts(line):
    return [s for s in line["spans"] if s["text"].strip()]


def string(spans):
    return "".join(s["text"] for s in spans).strip()


def measurement(upper, lower, symbols):
    u, l = parts(upper), parts(lower)
    if not u or not l:
        return None
    size = u[0]["size"]
    base = u[0]["origin"][1]
    i = next((i for i, s in enumerate(u) if s["size"] < 0.85 * size), len(u))
    j = next((j for j, s in enumerate(l) if s["size"] >= 0.85 * size), len(l))
    if not 0 < i < len(u) or not j:
        return None
    x, y = u[i]["origin"]
    if abs(x - l[0]["origin"][0]) > 1 or not 0.15 * size < base - y < 0.8 * size:
        return None
    if not 0.1 * size < l[0]["origin"][1] - base < 0.8 * size:
        return None
    for spans in (u[:i], u[i:], l[:j]):
        if any(
            abs(s["origin"][1] - spans[0]["origin"][1]) > 1
            or abs(s["size"] - spans[0]["size"]) > 1
            for s in spans
        ):
            return None
    value, up, down, unit = string(u[:i]), string(u[i:]), string(l[:j]), string(l[j:])
    if up.startswith("þ"):
        matches = [
            sign
            for gx, gy, sign in symbols
            if abs(gx - x) < 0.01 and abs(gy - y) < 0.01
        ]
        if matches != ["+"]:
            return None
        up = "+" + up[1:]
    number = r"\d+(?:\.\d+)?"
    if not (
        re.fullmatch(r"[−+-]?" + number, value)
        and re.fullmatch(r"\+" + number, up)
        and re.fullmatch(r"[−-]" + number, down)
    ):
        return None
    if unit and (
        not re.fullmatch(r"[A-Za-zμΩ⊙%]+", unit) or abs(l[j]["origin"][1] - base) > 1
    ):
        return None
    return [value, up, down, unit], x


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
    ys = sorted(
        s.y0
        for s in (d["rect"] for d in page.get_drawings())
        if box.y0 - 1 < s.y0 < box.y1 + 1
        and s.height < 1
        and abs(s.x0 - box.x0) < 2
        and abs(s.x1 - box.x1) < 2
    )
    if (
        len(ys) != 4
        or not 0 < ys[1] - ys[0] < 4
        or not 0 < ys[3] - ys[2] < 4
        or abs(ys[0] - box.y0) > 3
        or abs(ys[3] - box.y1) > 3
    ):
        return None
    lines = [
        l
        for b in page.get_text("dict", clip=box, flags=0)["blocks"]
        for l in b.get("lines", [])
        if parts(l)
    ]
    if (
        not 9 <= len(lines) <= 300
        or len(lines) % 3
        or any(l["dir"][0] < 0.99 for l in lines)
    ):
        return None
    labels = sorted(
        [l for l in lines if abs(l["bbox"][0] - box.x0) < 3], key=lambda l: l["bbox"][1]
    )
    if len(labels) * 3 != len(lines):
        return None
    right = sorted(
        [l for l in lines if l not in labels], key=lambda l: parts(l)[0]["origin"][1]
    )
    if min(l["bbox"][0] for l in right) - max(l["bbox"][2] for l in labels) < 10:
        return None
    symbols = page_symbols(page) if any("þ" in string(parts(l)) for l in right) else []
    rows = []
    anchors = []
    for label, u, l in zip(labels, right[::2], right[1::2]):
        name = string(parts(label))
        if (
            "�" in name
            or not any(ch.isalpha() for ch in name)
            or abs(parts(label)[0]["origin"][1] - parts(u)[0]["origin"][1]) > 3
        ):
            return None
        data = measurement(u, l, symbols)
        if not data:
            return None
        values, x = data
        anchors.append(x)
        bounds = Rect(label["bbox"]) | Rect(u["bbox"]) | Rect(l["bbox"])
        rows.append(
            {
                "cells": [name, *values],
                "page": item["page"],
                "bounds": normalize(bounds, page),
            }
        )
    if max(anchors) - min(anchors) > 3:
        return None
    return {
        "idx": item["idx"],
        "page": item["page"],
        "caption": item["caption"],
        "header": ["量", "数值", "上偏差", "下偏差", "单位"],
        "rows": rows,
        "bounds": normalize(box, page),
        "extraction": "native_asymmetric_errors",
        "warning": "列名为阅读标签。上下偏差按原式上下标拆分，保留符号，未换算为区间端点。请对照原表核对单位。",
    }
