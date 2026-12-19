from table_measurement_panels import fields, rows_of


def decode(words, rules):
    top, divider, *rest = rules
    header = fields(
        sorted((w for w in words if top < mid(w) < divider), key=lambda w: w[0])
    )
    if not 2 <= len(header) <= 16 or len({w[4] for w in header}) != len(header):
        return None
    if any(not any(c.isalpha() for c in w[4]) for w in header):
        return None
    if any(b[0] - a[2] < 3 for a, b in zip(header, header[1:])):
        return None
    if max(mid(w) for w in header) - min(mid(w) for w in header) > 2:
        return None
    rows = []
    single = len(rest) == 1
    for lo, hi in zip(rules[1:], rest):
        lines = rows_of([w for w in words if lo < mid(w) < hi])
        if not lines:
            return None
        cells = [[] for _ in header]
        for line in lines:
            seen = set()
            for part in fields(line):
                hits = [i for i, h in enumerate(header) if abs(part[0] - h[0]) < 1.5]
                if len(hits) != 1 or hits[0] in seen:
                    return None
                col = hits[0]
                if col + 1 < len(header) and part[2] >= header[col + 1][0] - 1:
                    return None
                seen.add(col)
                cells[col].append(part[4])
            if single:
                if len(header) < 3 or len(seen) < len(header) - 1:
                    return None
                rows.append(
                    (
                        [" ".join(c) for c in cells],
                        min(w[1] for w in line),
                        max(w[3] for w in line),
                    )
                )
                cells = [[] for _ in header]
        if not single:
            if not all(cells) or len(cells[0]) != 1:
                return None
            rows.append((["\n".join(c) for c in cells], lo, hi))
    if single and (len(rows) < 4 or any(not all(row[0]) for row in rows[:-2])):
        return None
    if len(rows) < 2 or any(
        not any(c.isalpha() for c in "".join(row[0])) for row in rows
    ):
        return None
    return [w[4] for w in header], rows


def mid(word):
    return (word[1] + word[3]) / 2


def locate(page, cap, others):
    lines = [
        r
        for o in page.get_drawings()
        if (r := o["rect"]).height <= 1 and r.width > 100 and r.y0 < cap[1]
    ]
    near = [
        r
        for r in lines
        if 0 < cap[1] - r.y0 < 26 and abs(r.x0 + r.x1 - cap[0] - cap[2]) <= 10
    ]
    if len(near) != 1:
        return None
    bottom = near[0]
    floor = max(
        (
            b[3]
            for b in others
            if b[0] < bottom.x1 and bottom.x0 < b[2] and b[3] < cap[1]
        ),
        default=0,
    )
    rules = sorted(
        r.y0
        for r in lines
        if floor < r.y0 <= bottom.y0
        and abs(r.x0 - bottom.x0) < 1
        and abs(r.x1 - bottom.x1) < 1
    )
    if not 3 <= len(rules) <= 100 or not 8 < rules[1] - rules[0] < 32:
        return None
    box = [bottom.x0, rules[0], bottom.x1, bottom.y0]
    if any(
        b[0] < box[2] and b[2] > box[0] and b[1] < box[3] and b[3] > box[1]
        for b in others
    ):
        return None
    words = page.get_text("words", clip=[*box[:3], cap[1]], flags=0)
    if not words or any(
        "�" in w[4] or mid(w) >= rules[-1] or mid(w) in rules for w in words
    ):
        return None
    result = decode(words, rules)
    if result:
        return box, *result


def read(page, item, normalize):
    if not item.get("text_lists"):
        return None
    cap = [
        v * (page.rect.width if i % 2 == 0 else page.rect.height)
        for i, v in enumerate(item["caption_bounds"])
    ]
    top = item["regions"][0]["bounds"][1] * page.rect.height
    data = locate(page, cap, [[0, 0, page.rect.width, top - 0.1]])
    if not data:
        return None
    box, header, records = data
    return dict(
        idx=item["idx"],
        page=item["page"],
        caption=item["caption"],
        bounds=normalize(box, page),
        extraction="native_text_lists",
        header=header,
        warning="",
        rows=[
            dict(
                cells=cells,
                page=item["page"],
                bounds=normalize([box[0], lo, box[2], hi], page),
            )
            for cells, lo, hi in records
        ],
    )
