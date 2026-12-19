import re
from itertools import groupby

from table_centered_metrics import center, CHECK
from table_measurement_panels import fields, rows_of, NUMBER


def expand(groups, xs):
    labels = []
    for word in groups:
        start = len(labels)
        matches = [
            i
            for i in range(start, len(xs))
            if abs((xs[start] + xs[i]) / 2 - center(word)) <= 5
        ]
        if len(matches) != 1:
            return None
        labels.extend([word[4]] * (matches[0] + 1 - start))
    return labels if len(labels) == len(xs) else None


def checks(words):
    lines = [fields(line) for line in rows_of(words)]
    if len(lines) < 7:
        return None
    top, sub, models, scores = lines[:4]
    xs = [center(w) for w in models[1:]]
    if not 3 <= len(xs) <= 30 or any(b - a < 15 for a, b in zip(xs, xs[1:])):
        return None
    if len(scores) != len(models) or not all(
        abs(center(w) - x) < 3 and re.fullmatch(NUMBER, w[4])
        for x, w in zip(xs, scores[1:])
    ):
        return None
    upper, lower = expand(top[1:], xs), expand(sub, xs)
    if not upper or not lower:
        return None
    header = [top[0][4]] + [f"{a} / {b}" for a, b in zip(upper, lower)]
    result = []
    for i, line in enumerate(lines[2:]):
        if abs(line[0][0] - top[0][0]) > 2 or line[0][2] >= xs[0] - 4:
            return None
        cells = [line[0][4]] + [""] * len(xs)
        for word in line[1:]:
            if i >= 2 and word[4] not in CHECK:
                return None
            hits = [j for j, x in enumerate(xs, 1) if abs(center(word) - x) < 3]
            if len(hits) != 1 or cells[hits[0]]:
                return None
            cells[hits[0]] = word[4]
        result.append((cells, line))
    return header, result, ""


def comparison(words, rules):
    # The first full rule separates staggered headings from the data.
    if len(rules) < 3:
        return None
    head = [w for w in words if mid(w) < rules[0]]
    bottom = fields(
        [w for w in sorted(head, key=lambda w: w[0]) if rules[0] - 10 < mid(w)]
    )
    if len(bottom) < 3:
        return None
    upper = fields(
        sorted((w for w in head if mid(w) <= rules[0] - 10), key=lambda w: w[0])
    )
    left, parents = upper[:3], upper[3:]
    if (
        len(left) != 3
        or not parents
        or left[-1][2] >= bottom[0][0]
        or parents[0][0] < bottom[0][0]
    ):
        return None
    xs = [center(w) for w in bottom]
    groups = expand(parents, xs)
    if not groups:
        return None
    header = [w[4] for w in left] + [f"{a} / {b[4]}" for a, b in zip(groups, bottom)]
    result = []
    shared = False
    for lo, hi in zip(rules, rules[1:]):
        body = [w for w in words if lo <= mid(w) < hi]
        prefix = [w for w in body if w[0] < left[2][0] - 2]
        labels = [
            fields(g) for g in rows_of([w for w in body if w[0] >= left[2][0] - 2])
        ]
        if len(labels) not in (1, 2) or any(len(r) != 2 + len(xs) for r in labels):
            return None
        names = [["", ""] for _ in labels]
        for _, grp in groupby(
            sorted(prefix, key=lambda w: (w[5], w[6], w[0])), lambda w: w[5:7]
        ):
            word = fields(list(grp))[0]
            cols = [i for i, w in enumerate(left[:2]) if abs(word[0] - w[0]) < 2]
            if len(cols) != 1 or word[2] >= left[cols[0] + 1][0]:
                return None
            positions = [
                i for i, r in enumerate(labels) if abs(mid(r[0]) - mid(word)) < 2
            ]
            if (
                not positions
                and len(labels) == 2
                and abs(mid(word) - (mid(labels[0][0]) + mid(labels[1][0])) / 2) < 2
            ):
                positions = [0, 1]
                shared = True
            if not positions:
                return None
            for i in positions:
                if names[i][cols[0]]:
                    return None
                names[i][cols[0]] = word[4]
        for name, line in zip(names, labels):
            if (
                not all(name)
                or abs(line[0][0] - left[2][0]) > 2
                or not re.fullmatch(NUMBER, line[1][4])
            ):
                return None
            if any(
                abs(center(w) - x) > 3
                or not re.fullmatch(rf"{NUMBER}(?:\s*\([↑↓=]\s*{NUMBER}\))?", w[4])
                for w, x in zip(line[2:], xs)
            ):
                return None
            cells = name + [line[0][4] + " " + line[1][4]] + [w[4] for w in line[2:]]
            result.append((cells, line))
    if len(result) >= 3:
        return (
            header,
            result,
            "跨行标签按横线分组和居中位置展开，请对照原页。" if shared else "",
        )


def mid(w):
    return (w[1] + w[3]) / 2


def read(page, item, normalize):
    if len(item["regions"]) != 1:
        return None
    box = [
        v * (page.rect.width if i % 2 == 0 else page.rect.height)
        for i, v in enumerate(item["regions"][0]["bounds"])
    ]
    words = page.get_text("words", clip=box, flags=0)
    if not words or any("�" in w[4] for w in words):
        return None
    if sum(w[4] in CHECK for w in words) >= 3:
        data = checks(words)
        kind = "native_feature_checks"
    elif any("↑" in w[4] or "↓" in w[4] for w in words):
        rules = sorted(
            {
                r.y0
                for draw in page.get_drawings()
                if (r := draw["rect"]).height < 1
                and box[1] < r.y0 <= box[3]
                and abs(r.x0 - box[0]) < 3
                and abs(r.x1 - box[2]) < 3
            }
        )
        if not rules or max(map(mid, words)) >= rules[-1]:
            return None
        data = comparison(words, rules)
        kind = "native_comparison_scores"
    else:
        return None
    if not data:
        return None
    header, records, warning = data
    if len(set(header)) != len(header):
        return None
    rows = [
        dict(
            cells=cells,
            page=item["page"],
            bounds=normalize(
                [
                    box[0],
                    max(box[1], min(w[1] for w in line)),
                    box[2],
                    min(box[3], max(w[3] for w in line)),
                ],
                page,
            ),
        )
        for cells, line in records
    ]
    return dict(
        idx=item["idx"],
        page=item["page"],
        caption=item["caption"],
        bounds=normalize(box, page),
        extraction=kind,
        warning=warning,
        header=header,
        rows=rows,
    )
