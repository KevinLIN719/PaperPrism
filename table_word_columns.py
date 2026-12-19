import re

from table_numeric_panels import lines
from table_cells import Cell, Rect, source_row


def field(words):
    box = Rect()
    for w in words:
        box |= Rect(w[:4])
    return Cell(box, " ".join(w[4] for w in words))


def headings(words):
    groups = []
    for w in sorted(words, key=lambda w: w[0]):
        if not groups or w[0] - groups[-1][-1][2] >= 4:
            groups.append([])
        groups[-1].append(w)
    return [field(g) for g in groups]


def dated_collections(groups, item, normalize, page):
    if len(groups[0]) != 1:
        return None
    heads = headings(groups[0][0])
    shared = len(groups) > 2
    if len(heads) not in ((4,) if shared else (3, 4)):
        return None
    header = [h.value for h in heads]
    if len(set(header)) != len(header):
        return None
    result = []
    for band in groups[1:]:
        if len(band) < 3:
            return None
        category = None
        if shared:
            parts = [w for row in band for w in row if w[2] < heads[1].box.x0]
            if not parts or len(lines(parts)) != 1:
                return None
            category = field(parts)
            if (
                abs(category.x - heads[0].x) > 2
                or abs(category.y - (field(band[0]).y + field(band[-1]).y) / 2) > 2
            ):
                return None
        for row in band:
            if shared:
                row = [w for w in row if w[2] >= heads[1].box.x0]
            refs = [i for i, w in enumerate(row) if re.search(r"\[\d+\]$", w[4])]
            dates = [
                i
                for i, w in enumerate(row)
                if re.fullmatch(r"[A-Z][a-z]{2}-(?:19|20)\d\d", w[4])
            ]
            if len(refs) != 1 or len(dates) != 1:
                return None
            cut = refs[0] + 1
            if not any(ch.isalpha() for ch in field(row[:cut]).value):
                return None
            cells = [field(row[:cut])]
            if dates[0] == cut and len(row) == cut + 2:
                cells.extend(field([w]) for w in row[cut:])
            elif dates[0] == len(row) - 1 and len(row) >= cut + 3:
                cells.extend(
                    [
                        field(row[cut : cut + 1]),
                        field(row[cut + 1 : -1]),
                        field(row[-1:]),
                    ]
                )
            else:
                return None
            if not re.fullmatch(
                r"(?:\d+(?:\.\d+)?[A-Za-z]{0,3}|[-—])",
                cells[2 if dates[0] == cut else 1].value,
            ):
                return None
            if category:
                cells.insert(0, category)
            if len(cells) != len(heads) or any(
                min(abs(c.x - h.x), abs(c.box.x0 - h.box.x0)) > 2
                for c, h in zip(cells, heads)
            ):
                return None
            record = source_row(cells[int(shared) :], header, item, normalize, page)
            record["cells"] = [c.value for c in cells]
            result.append(record)
    return result


def metrics(groups, partitions, item, normalize, page):
    cells = [w for row in groups[0] for w in row]
    first = partitions[0][0]
    stubs = headings([w for w in cells if w[2] < first])
    if not 1 <= len(stubs) <= 2:
        return None
    header = [s.value for s in stubs]
    count = sum(w[2] < first for w in cells)
    leaves = []
    for left, right in partitions:
        words = [w for w in cells if left <= w[0] and w[2] <= right]
        count += len(words)
        pair = lines(words)
        if len(pair) != 2 or len(pair[1]) < 2:
            return None
        title = field(pair[0])
        if abs(title.x - (left + right) / 2) > 3:
            return None
        for w in pair[1]:
            leaves.append(field([w]))
            header.append(title.value + " / " + w[4])
    if count != len(cells) or len(set(header)) != len(header):
        return None
    result = []
    for band in groups[1:]:
        baseline = None
        for row in band:
            labels = [w for w in row if w[2] < first]
            values = [field([w]) for w in row[len(labels) :]]
            if (
                not labels
                or len(values) != len(leaves)
                or any(
                    not re.fullmatch(r"[+−-]?\d+(?:\.\d+)?[h%]?", c.value)
                    or abs(c.x - h.x) > 3
                    for c, h in zip(values, leaves)
                )
            ):
                return None
            if len(stubs) == 2:
                left = [w for w in labels if w[2] < stubs[1].box.x0]
                if left:
                    if baseline is not None or abs(left[0][0] - stubs[0].box.x0) > 2:
                        return None
                    baseline = field(left)
                labels = labels[len(left) :]
                if (
                    not baseline
                    or not labels
                    or abs(labels[0][0] - stubs[1].box.x0) > 2
                ):
                    return None
            elif abs(field(labels).x - stubs[0].x) > 2:
                return None
            record = source_row([field(labels), *values], header, item, normalize, page)
            if baseline:
                record["cells"].insert(0, baseline.value)
            result.append(record)
    return result if len(result) >= 3 else None


def read(page, box, rules, strokes, item, normalize):
    words = page.get_text("words", clip=box, flags=0)
    if not words or len(words) > 5000 or any("�" in w[4] for w in words):
        return None
    groups = [
        lines([w for w in words if a < (w[1] + w[3]) / 2 < b])
        for a, b in zip(rules, rules[1:])
    ]
    if not all(groups) or sum(len(r) for g in groups for r in g) != len(words):
        return None
    spans = sorted(
        (r.x0, r.x1)
        for r in strokes
        if r.height < 1 and rules[0] + 1 < r.y0 < rules[1] - 1 and r.width > 10
    )
    cuts = sorted(
        {
            round(r.x0, 1)
            for r in strokes
            if r.width < 1 and r.height > 5 and rules[0] < r.y0 < rules[1]
        }
    )
    if not spans and not cuts:
        return dated_collections(groups, item, normalize, page)
    if not spans:
        spans = list(zip(cuts, cuts[1:] + [box.x1]))
    if len(spans) < 2 or any(a[1] > b[0] for a, b in zip(spans, spans[1:])):
        return None
    return metrics(groups, spans, item, normalize, page)
