import re
from itertools import pairwise
from table_centered_metrics import center
from table_measurement_panels import fields, rows_of


def mid(w):
    return (w[1] + w[3]) / 2


def intervals(lo, hi, cuts):
    return pairwise([lo, *sorted({y for y in cuts if lo < y < hi}), hi])


def centered_pairs(tasks, values):
    groups = []
    for w in sorted(values, key=mid):
        height = w[3] - w[1]
        if not groups or mid(w) - mid(groups[-1][-1]) > 1.45 * height:
            groups.append([])
        elif mid(w) - mid(groups[-1][-1]) < 0.8 * height:
            return None
        groups[-1].append(w)
    if len(groups) != len(tasks):
        return None
    pairs = list(zip(sorted(tasks, key=mid), groups))
    for task, group in pairs:
        tolerance = 1 if len(group) < 4 else 0.65 * (task[3] - task[1])
        if abs(mid(task) - (mid(group[0]) + mid(group[-1])) / 2) > tolerance:
            return None
    return pairs


def centered_tree(page, box, rules, head, cuts):
    lines = []
    for block in page.get_text("dict", clip=box, flags=0)["blocks"]:
        for line in block.get("lines", []):
            part = (*line["bbox"], "".join(s["text"] for s in line["spans"]).strip())
            if mid(part) <= rules[1]:
                continue
            cols = [i for i, h in enumerate(head) if abs(center(h) - center(part)) < 2]
            if len(cols) != 1 or not part[4]:
                return None
            lines.append((cols[0], part))
    records = []
    used = 0
    for lo, hi in pairwise(rules[1:]):
        labels = [w for i, w in lines if i == 0 and lo < mid(w) < hi]
        if len(labels) != 1:
            return None
        used += 1
        for a, b in intervals(lo, hi, cuts):
            sub = [
                sorted((w for i, w in lines if i == col and a < mid(w) < b), key=mid)
                for col in range(1, 4)
            ]
            names, tasks, values = sub
            pairs = centered_pairs(tasks, values)
            if (
                not 1 <= len(names) <= 2
                or not pairs
                or any(
                    max(w[2] for w in x) >= min(w[0] for w in y)
                    for x, y in pairwise([labels, *sub])
                )
            ):
                return None
            used += sum(map(len, sub))
            for task, cell in pairs:
                records.append(
                    (
                        [
                            labels[0][4],
                            " ".join(w[4] for w in names),
                            task[4],
                            "\n".join(w[4] for w in cell),
                        ],
                        [task, *cell],
                    )
                )
    if used == len(lines):
        return [h[4] for h in head], records, "native_centered_tree"


def join_lines(parts, sep):
    return sep.join(" ".join(w[4] for w in line) for line in rows_of(parts))


def scored_task(words, head, a, b, inner, left, right):
    data = [w for w in words if abs(center(w) - center(head[1])) < 2]
    ref = [w for w in words if w[0] > right]
    if len(data) != 1 or not ref or len(rows_of(ref)) != 1:
        return None
    title = [w for w in words if w[2] < data[0][0]]
    body = [w for w in words if left < w[0] and w[2] < right]
    if (
        not title
        or len(title) + 1 + len(ref) + len(body) != len(words)
        or abs(mid(data[0]) - mid(ref[0])) > 2
    ):
        return None
    target = join_lines(ref, " ")
    if not re.fullmatch(r"(?:\d+(?:\.\d+)?%?(?: \[\d+\])?|[–—-])", target):
        return None
    name = re.sub(r"(?<=[a-z])-\n(?=[a-z])", "", join_lines(title, "\n")).replace(
        "\n", " "
    )
    records = []
    used = 0
    for lo, hi in intervals(a, b, inner):
        row = [w for w in body if lo < mid(w) < hi]
        scores = [w for w in row if abs(w[2] - head[3][2]) < 2]
        text = [w for w in row if w[2] < head[3][0]]
        if (
            len(scores) != 1
            or not text
            or len(text) + 1 != len(row)
            or not re.fullmatch(r"\d+(?:\.\d+)?%?", scores[0][4])
            or abs(mid(scores[0]) - min(map(mid, text))) > 2
        ):
            return None
        used += len(row)
        records.append(
            ([name, data[0][4], join_lines(text, "\n"), scores[0][4], target], row)
        )
    return records if used == len(body) else None


def nested(page, box, strokes, rules, words):
    head = fields(sorted((w for w in words if mid(w) < rules[1]), key=lambda w: w[0]))
    if (
        len(head) not in (4, 5)
        or len(rows_of(head)) != 1
        or len(set(h[4] for h in head)) != len(head)
    ):
        return None
    partial = [r for r in strokes if rules[1] < r.y0 < rules[-1] and r.y0 not in rules]
    outer = [
        r for r in partial if abs(r.x1 - box[2]) <= 6 and head[0][2] < r.x0 < head[1][0]
    ]
    if len(head) == 4:
        if (
            len(outer) >= 2
            and len(outer) == len(partial)
            and max(r.x0 for r in outer) - min(r.x0 for r in outer) < 2
        ):
            return centered_tree(page, box, rules, head, [r.y0 for r in outer])
        return None
    outer = [
        r
        for r in partial
        if abs(r.x1 - box[2]) <= 2 and box[0] + 10 < r.x0 < head[0][0]
    ]
    inner = [
        r
        for r in partial
        if head[1][2] < r.x0 < head[2][0] and head[3][2] < r.x1 < head[4][0]
    ]
    if min(len(inner), len(outer)) < 2 or len(inner) + len(outer) != len(partial):
        return None
    gutter, left, right = outer[0].x0, inner[0].x0, inner[0].x1
    if any(abs(r.x0 - gutter) > 1 for r in outer) or any(
        abs(r.x0 - left) > 1 or abs(r.x1 - right) > 1 for r in inner
    ):
        return None
    records = []
    used = 0
    for lo, hi in pairwise(rules[1:]):
        group = [w for w in words if lo < mid(w) < hi and w[2] < gutter]
        if len(group) != 1 or not re.fullmatch("[A-Z]{1,8}", group[0][4]):
            return None
        used += 1
        for a, b in intervals(lo, hi, [r.y0 for r in outer]):
            task = [w for w in words if a < mid(w) < b and w[0] > gutter]
            rows = scored_task(task, head, a, b, [r.y0 for r in inner], left, right)
            if not rows:
                return None
            used += len(task)
            for cells, parts in rows:
                cells[0] = group[0][4] + " / " + cells[0]
                records.append((cells, parts))
    if used == sum(mid(w) > rules[1] for w in words):
        return [h[4] for h in head], records, "native_nested_scores"
