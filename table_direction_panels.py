import re

from table_centered_metrics import center
from table_measurement_panels import rows_of, fields

SCORE = re.compile(r"\d+(?:\.\d+)?(?:/\d+(?:\.\d+)?)*")


def y(w):
    return (w[1] + w[3]) / 2


def headings(words, rules, centers):
    # A PDF line can join several labels without spaces. Use the printed
    # terminal arrows only when the corresponding numeric anchors agree.
    stub = [w for w in words if w[2] < rules[0].x0]
    parents = [w for w in words if w not in stub and y(w) < rules[0].y0]
    leaves = [w for w in words if w not in stub and y(w) > rules[0].y0]
    if len(stub) != 1 or len(words) != 1 + len(parents) + len(leaves):
        return None
    groups = []
    for line in rules:
        parts = sorted([w for w in parents if line.x0 <= center(w) <= line.x1])
        if not parts or abs(parts[0][0] + parts[-1][2] - line.x0 - line.x1) > 10:
            return None
        groups.append(" ".join(w[4] for w in parts))
    if any(sum(r.x0 <= center(w) <= r.x1 for r in rules) != 1 for w in parents):
        return None
    names = [stub[0][4]]
    for w in sorted(leaves):
        labels = re.findall(r"[^↑↓]+[↑↓]", w[4])
        hits = [x for x in centers if w[0] - 2 <= x <= w[2] + 2]
        if not labels or "".join(labels) != w[4] or len(hits) != len(labels):
            return None
        for x, label in zip(hits, labels):
            if len(names) > len(centers) or centers[len(names) - 1] != x:
                return None
            matches = [group for group, r in zip(groups, rules) if r.x0 <= x <= r.x1]
            if len(matches) != 1:
                return None
            names.append(f"{matches[0]} / {label}")
    if len(names) == len(centers) + 1 == len(set(names)):
        return names


def scores(words, bands, stop):
    baseline = None
    records = []
    for (top, divider, rules), bottom in zip(bands, [b[0] for b in bands[1:]] + [stop]):
        body = [w for w in words if divider <= y(w) < bottom]
        rows = [fields(line) for line in rows_of(body)]
        if len(rows) < 3 or not 4 <= len(rows[0]) <= 32:
            return None
        centers = [center(w) for w in rows[0][1:]]
        if any(b - a < 12 for a, b in zip(centers, centers[1:])):
            return None
        names = headings([w for w in words if top <= y(w) < divider], rules, centers)
        if not names:
            return None
        labels = [row[0][4] for row in rows]
        if baseline is None:
            baseline = labels
        if baseline != labels or len(set(labels)) != len(labels):
            return None
        for row in rows:
            if len(row) != len(names) or row[0][2] >= row[1][0]:
                return None
            if any(
                abs(center(w) - x) > 2 or not SCORE.fullmatch(w[4])
                for w, x in zip(row[1:], centers)
            ):
                return None
            records.append(
                (
                    [w[4] for w in row],
                    names,
                    [
                        row[0][0],
                        min(w[1] for w in row),
                        row[-1][2],
                        max(w[3] for w in row),
                    ],
                )
            )
    return records


def detect(page, cap, others):
    limit = min(
        (b[1] for b in others if b[1] > cap[3] and b[0] < cap[2] and b[2] > cap[0]),
        default=page.rect.height,
    )
    lines = [
        r
        for o in page.get_drawings()
        if (r := o["rect"]).height < 1 and r.width > 15 and cap[3] < r.y0 < limit
    ]
    starts = [
        r
        for r in lines
        if r.y0 - cap[3] < 16
        and r.width >= (cap[2] - cap[0]) * 0.75
        and abs(r.x0 + r.x1 - cap[0] - cap[2]) < 10
    ]
    if len(starts) != 1:
        return None
    start = starts[0]
    full = sorted(
        [r for r in lines if abs(r.x0 - start.x0) < 1 and abs(r.x1 - start.x1) < 1],
        key=lambda r: r.y0,
    )
    bands = []
    for a, b in zip(full, full[1:]):
        rules = sorted(
            (r for r in lines if a.y0 < r.y0 < b.y0 and r.x0 >= a.x0 and r.x1 <= a.x1),
            key=lambda r: r.x0,
        )
        if (
            len(rules) >= 2
            and b.y0 - a.y0 < 45
            and all(
                l.x1 < r.x0 and abs(l.y0 - r.y0) < 1 for l, r in zip(rules, rules[1:])
            )
        ):
            bands.append((a.y0, b.y0, rules))
    if len(bands) < 2 or bands[0][0] != start.y0:
        return None
    box = [start.x0 - 1, start.y0 - 1, start.x1 + 1, full[-1].y0 + 1]
    words = page.get_text("words", clip=box, flags=0)
    if any("�" in w[4] for w in words):
        return None
    records = scores(words, bands, full[-1].y0)
    if records:
        return box, records


def read(page, item, normalize):
    if not item.get("direction_panels"):
        return None
    cap = [
        v * (page.rect.width if i % 2 == 0 else page.rect.height)
        for i, v in enumerate(item["caption_bounds"])
    ]
    limit = item["regions"][0]["bounds"][3] * page.rect.height
    data = detect(page, cap, [[0, limit, page.rect.width, limit]])
    if not data:
        return None
    box, records = data
    return dict(
        idx=item["idx"],
        page=item["page"],
        caption=item["caption"],
        bounds=normalize(box, page),
        extraction="native_direction_panels",
        warning="",
        header=records[0][1],
        rows=[
            dict(
                cells=cells,
                header=names,
                page=item["page"],
                bounds=normalize(bounds, page),
            )
            for cells, names, bounds in records
        ],
    )
