from itertools import pairwise
from table_centered_metrics import CHECK, center
from table_measurement_panels import fields, rows_of


def heading(words):
    rows = rows_of(words)
    if len(rows) != 2:
        return None
    upper, lower = map(fields, rows)
    if not 6 <= len(lower) <= 23 or len(upper) < 3 or upper[0][2] >= lower[0][0]:
        return None
    result = [upper[0]]
    for top in upper[1:]:
        children = [w for w in lower if top[0] - 1 <= center(w) <= top[2] + 1]
        if (
            not children
            or abs(center(top) - (children[0][0] + children[-1][2]) / 2) > 2
        ):
            return None
        sep = " / " if len(children) > 1 else " "
        for child in children:
            bounds = (
                child[:4]
                if len(children) > 1
                else (min(top[0], child[0]), child[1], max(top[2], child[2]), child[3])
            )
            result.append((*bounds, top[4] + sep + child[4]))
    if (
        len(result) == 1 + len(lower)
        and len({w[4] for w in result}) == len(result)
        and all(a[2] < b[0] for a, b in pairwise(result))
    ):
        return result


def split_row(row, head):
    parts = []
    for word in row:
        if not parts or word[0] - parts[-1][-1][2] > 3:
            parts.append([])
        parts[-1].append(word)
    if len(parts) != len(head) or abs(parts[0][0][0] - head[0][0]) > 1:
        return None
    for col, h in zip(parts[1:], head[1:]):
        if (
            abs((col[0][0] + col[-1][2]) / 2 - center(h)) > 2
            and abs(col[-1][2] - h[2]) > 1
        ):
            return None
    return [" ".join(w[4] for w in col) for col in parts]


def checklist(rules, words):
    if len(rules) < 5 or len(rules) % 2 != 1 or not any(w[4] in CHECK for w in words):
        return None

    def mid(w):
        return (w[1] + w[3]) / 2

    head = heading([w for w in words if mid(w) < rules[1]])
    if not head:
        return None
    records = []
    groups = set()
    used = 0
    for lo, hi in zip(rules[1::2], rules[2::2]):
        section = [w for w in words if lo < mid(w) < hi]
        labels = [w for w in section if w[2] < head[0][0] - 2]
        body = [w for w in section if w[0] >= head[0][0] - 2]
        if (
            len(labels) + len(body) != len(section)
            or not 1 <= len(rows_of(labels)) <= 3
        ):
            return None
        group = " ".join(w[4] for line in rows_of(labels) for w in line)
        if group in groups:
            return None
        groups.add(group)
        used += len(section)
        rows = rows_of(body)
        if len(rows) < 3:
            return None
        for row in rows:
            cells = split_row(row, head)
            if not cells:
                return None
            records.append(([group, *cells], row))
    if used != sum(mid(w) > rules[1] for w in words) or any(
        b - a > 4 for a, b in zip(rules[2::2], rules[3::2])
    ):
        return None
    for col in zip(*(cells for cells, _ in records)):
        if any(v in CHECK for v in col) and not set(col) <= CHECK | {
            "-",
            "—",
            "–",
            "×",
        }:
            return None
    return ["分组", *[w[4] for w in head]], records, "native_checklist_groups"
