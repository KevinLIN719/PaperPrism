import re
from table_centered_metrics import center

REFERENCE = re.compile(r"^(?:Fig(?:ure)?s?\.?)\s+\d+", re.I)
TUPLE = re.compile(r"\(\s*\d+(?:,\s*\d+){1,15}\s*\)")


def parse_lines(lines, box):
    if len(lines) < 7 or any(not w[4] or "\ufffd" in w[4] for w in lines):
        return None
    header, *body = sorted(lines, key=lambda w: (w[1], w[0]))
    if center(header) < center(box) or header[3] >= min(w[1] for w in body):
        return None
    values = [w for w in body if TUPLE.fullmatch(w[4])]
    if len(values) < 3 or any(abs(center(w) - center(header)) > 2 for w in values):
        return None
    labels = [w for w in body if w not in values]
    if not labels or max(w[2] for w in labels) >= min(w[0] for w in values):
        return None
    records = []
    pending = list(labels)
    for i, value in enumerate(values):
        limit = values[i + 1][1] - 1 if i + 1 < len(values) else box[3]
        group = [w for w in pending if value[1] - 1 <= w[1] < limit]
        if (
            not 1 <= len(group) <= 3
            or not REFERENCE.match(group[0][4])
            or abs(group[0][1] - value[1]) > 1
            or abs(group[0][0] - box[0]) > 2
            or any(w[0] < box[0] + 3 or REFERENCE.match(w[4]) for w in group[1:])
        ):
            return None
        for w in group:
            pending.remove(w)
        records.append(
            (
                [" ".join(w[4] for w in group), value[4]],
                [
                    box[0],
                    min(group[0][1], value[1]),
                    box[2],
                    max(group[-1][3], value[3]),
                ],
            )
        )
    if not pending:
        return ["图号及说明", header[4]], records


def detect(page, cap):
    strokes = [
        r
        for o in page.get_drawings()
        if (r := o["rect"]).height <= 1
        and r.width >= 140
        and abs(r.x0 - cap[0]) < 2
        and r.x1 >= cap[2] - 1
        and r.y0 > cap[3]
    ]
    strokes.sort(key=lambda r: r.y0)
    if not strokes or strokes[0].y0 - cap[3] > 8:
        return None
    first = strokes[0]
    rules = [r for r in strokes if abs(r.x1 - first.x1) < 1][:4]
    if (
        len(rules) != 4
        or not 1 < rules[1].y0 - first.y0 < 4
        or not 1 < rules[3].y0 - rules[2].y0 < 4
    ):
        return None
    box = [first.x0, first.y0, first.x1, rules[3].y1]
    lines = [
        (*l["bbox"], "".join(s["text"] for s in l["spans"]).strip())
        for b in page.get_text("dict", clip=box, flags=0)["blocks"]
        for l in b.get("lines", [])
    ]
    result = parse_lines(lines, box)
    if result:
        return box, *result


def read(page, item, normalize):
    if not item.get("reference_rows"):
        return None
    cap = [
        v * (page.rect.width if i % 2 == 0 else page.rect.height)
        for i, v in enumerate(item["caption_bounds"])
    ]
    result = detect(page, cap)
    if not result:
        return None
    box, header, records = result
    rows = [
        dict(cells=cells, page=item["page"], bounds=normalize(bounds, page))
        for cells, bounds in records
    ]
    return dict(
        idx=item["idx"],
        page=item["page"],
        caption=item["caption"],
        bounds=normalize(box, page),
        header=header,
        rows=rows,
        extraction="native_reference_rows",
        warning="首列标题按图号和说明补充，请对照原表核对。",
    )
