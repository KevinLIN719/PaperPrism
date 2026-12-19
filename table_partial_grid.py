import re

import table_word_columns
from table_cells import Cell, Rect, source_row


def bands(page, box, rules):
    groups = [[] for _ in rules[1:]]
    for block in page.get_text("dict", clip=box + (-1, -1, 1, 1), flags=0)["blocks"]:
        for line in block.get("lines", []):
            value = "".join(s["text"] for s in line["spans"]).strip()
            if not value:
                continue
            if "\ufffd" in value or line["dir"][0] < 0.99:
                return []
            cell = Cell(Rect(line["bbox"]), value)
            i = next(
                (i for i, (a, b) in enumerate(zip(rules, rules[1:])) if a < cell.y < b),
                None,
            )
            if i is None:
                return []
            groups[i].append(cell)
    result = []
    for group in groups:
        rows = []
        for cell in sorted(group, key=lambda c: c.y):
            if not rows or cell.y - rows[-1][0].y > 2.8:
                rows.append([])
            rows[-1].append(cell)
        result.append([sorted(row, key=lambda c: c.x) for row in rows])
    return result


def distance(a, b):
    return min(abs(a.box.x0 - b.box.x0), abs(a.box.x1 - b.box.x1), abs(a.x - b.x))


def grouped_metrics(groups, spans, item, normalize, page):
    if not spans or any(not band for band in groups):
        return None
    y = spans[0].y0
    if any(abs(s.y0 - y) > 1 for s in spans):
        return None
    spans = sorted(spans, key=lambda s: s.x0)
    if any(a.x1 >= b.x0 for a, b in zip(spans, spans[1:])):
        return None
    titles = [c for row in groups[0] for c in row]
    top = sorted((c for c in titles if c.y < y), key=lambda c: c.x)
    heads = sorted((c for c in titles if c.y > y), key=lambda c: c.x)
    if (
        len(top) != len(spans)
        or len(heads) + len(top) != len(titles)
        or not 3 <= len(heads) <= 24
    ):
        return None
    if (
        max(c.y for c in heads) - min(c.y for c in heads) > 5
        or heads[0].box.x1 >= spans[0].x0
    ):
        return None
    parents = []
    for title, span in zip(top, spans):
        if (
            abs(title.x - (span.x0 + span.x1) / 2) > 3
            or title.box.width > span.width + 2
        ):
            return None
        children = [
            c for c in heads[1:] if span.x0 - 1 <= c.box.x0 and c.box.x1 <= span.x1 + 1
        ]
        if not children:
            return None
        parents.extend((title.value, span, c) for c in children)
    if [c for _, _, c in parents] != heads[1:]:
        return None
    header = [heads[0].value] + [name + " / " + c.value for name, _, c in parents]
    if len(set(header)) != len(header):
        return None
    data = [row for band in groups[1:] for row in band]
    if len(data) < 2 or len(data) * len(header) > 5000:
        return None
    number = r"[+−-]?(?:\d+(?:\.\d+)?|\.\d+)"
    measurement = re.compile(number + r"\s*±\s*(?:\d+(?:\.\d+)?|\.\d+)")
    if any(
        len(row) != len(heads) or abs(row[0].box.x0 - heads[0].box.x0) > 2
        for row in data
    ):
        return None
    for row in data:
        for cell, (_, span, h) in zip(row[1:], parents):
            if (
                not measurement.fullmatch(cell.value)
                or cell.box.x0 < span.x0 - 1
                or cell.box.x1 > span.x1 + 1
            ):
                return None
            if not cell.box.x0 - 1 <= h.x <= cell.box.x1 + 1:
                return None
    columns = list(zip(heads, *data))
    for a, b in zip(columns, columns[1:]):
        if min(c.box.x0 for c in b) - max(c.box.x1 for c in a) < 2:
            return None
    rows = []
    for band in groups[1:]:
        # Preserve the baseline when a printed band contains "+..." variants.
        baseline = band[0][0].value
        variants = (
            len(band) > 1
            and not baseline.startswith("+")
            and all(row[0].value.startswith("+") for row in band[1:])
        )
        for row in band:
            record = source_row(row, header, item, normalize, page)
            if variants:
                record["section"] = baseline
            rows.append(record)
    return rows


def stub_matrix(groups, edge, item, normalize, page):
    if len(groups) != 2 or len(groups[0]) != 1 or len(groups[1]) < 3:
        return None
    headings = groups[0][0]
    data = groups[1]
    if not 3 <= len(headings) <= 20 or headings[0].box.x0 <= edge + 1:
        return None
    header = [""] + [c.value for c in headings]
    if len(set(header)) != len(header) or not all(
        any(ch.isalpha() for ch in h) for h in header[1:]
    ):
        return None
    for row in data:
        if (
            len(row) != len(header)
            or row[0].box.x1 >= edge - 1
            or abs(row[0].box.x0 - data[0][0].box.x0) > 2
        ):
            return None
        if not any(ch.isalpha() for ch in row[0].value) or row[1].box.x0 <= edge + 1:
            return None
        for h, c in zip(headings, row[1:]):
            if abs(c.x - h.x) > 2 or not re.fullmatch(
                r"(?:[+−-]?(?:\d+(?:\.\d+)?|\.\d+)%?|[-–—])", c.value
            ):
                return None
    cols = list(zip(headings, *(row[1:] for row in data)))
    if any(
        max(c.box.x1 for c in a) + 2 > min(c.box.x0 for c in b)
        for a, b in zip(cols, cols[1:])
    ):
        return None
    return [source_row(row, header, item, normalize, page) for row in data]


def read_part(group, dividers, item, normalize, page):
    if len(group) < 2 or not 1 <= len(group[0]) <= 2:
        return None
    headings = group[0][0][:]
    parents = {}
    start = 1
    if len(group[0]) == 2:
        # Secondary units or qualifiers sit directly below the primary titles.
        for extra in group[0][1]:
            matches = [i for i, h in enumerate(headings) if abs(extra.x - h.x) < 3]
            if len(matches) != 1:
                return None
            i = matches[0]
            old = headings[i]
            headings[i] = Cell(old.box | extra.box, old.value + " " + extra.value)
    elif (
        len(headings) == 2
        and len(group) >= 3
        and len(group[1]) == 1
        and len(group[1][0]) >= 4
    ):
        # Two grouped labels are supported only with a printed partition.
        if len(dividers) != 1:
            return None
        edge = next(iter(dividers))
        sub = group[1][0]
        for side, h in enumerate(headings):
            indices = [i for i, c in enumerate(sub) if i and (c.x > edge) == bool(side)]
            if (
                not indices
                or abs((sub[indices[0]].x + sub[indices[-1]].x) / 2 - h.x) > 3
            ):
                return None
            for i in indices:
                parents[i] = h.value
        headings = sub
        start = 2
    header = [
        parents[i] + " / " + h.value if i in parents else h.value
        for i, h in enumerate(headings)
    ]
    if (
        not 3 <= len(header) <= 20
        or len(set(header)) != len(header)
        or not any(c.isalpha() for c in header[0])
    ):
        return None
    data = [row for band in group[start:] for row in band]
    if len(data) < 2:
        return None
    aligned = []
    for row in data:
        mapped = [None] * len(header)
        for cell in row:
            targets = [i for i, h in enumerate(headings) if distance(cell, h) < 3]
            if len(targets) != 1 or mapped[targets[0]] is not None:
                return None
            mapped[targets[0]] = cell
        if [c for c in mapped if c] != row or not mapped[0]:
            return None
        if not any(re.search(r"\d", c.value) for c in mapped[1:] if c):
            return None
        aligned.append(mapped)
    intervals = []
    for h, col in zip(headings, zip(*aligned)):
        cells = [c for c in col if c]
        if not cells or (
            len(cells) != len(data)
            and (len(cells) < 2 or any(c.value not in ("✓", "✔") for c in cells))
        ):
            return None
        boxes = [h.box] + [c.box for c in cells]
        intervals.append((min(b.x0 for b in boxes), max(b.x1 for b in boxes)))
    if any(b[0] - a[1] < 2 for a, b in zip(intervals, intervals[1:])):
        return None
    if any(
        not any(a[1] <= edge <= b[0] for a, b in zip(intervals, intervals[1:]))
        for edge in dividers
    ):
        return None
    return [source_row(row, header, item, normalize, page) for row in aligned]


def qualified_metrics(groups, item, normalize, page):
    if not 1 <= len(groups[0]) <= 3 or any(not g for g in groups):
        return None
    heads = groups[0][0]
    if not 3 <= len(heads) <= 16:
        return None
    columns = [[h] for h in heads]
    for line in groups[0][1:]:
        for c in line:
            matches = [col for col in columns if abs(c.x - col[0].x) < 2]
            if len(matches) != 1 or c.y - matches[0][-1].y < 4:
                return None
            matches[0].append(c)
    header = [" ".join(c.value for c in col) for col in columns]
    if len(set(header)) != len(header) or any(
        not any(ch.isalpha() for ch in h) for h in header
    ):
        return None
    number = re.compile(
        r"(?:\(\d+(?:\.\d+)?%\) )?[+−-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?[kKMG%]?(?: \[[a-zA-Z ]+\])?"
    )
    status = re.compile(r"(?:[—–-]|[A-Za-z]+(?: [A-Za-z]+){0,2}[†‡*])")
    records = []
    for band in groups[1:]:
        section = ""
        if len(band[0]) == 1:
            label = band[0][0]
            if (
                len(band) < 2
                or abs(label.box.x0 - heads[0].box.x0) > 2
                or label.box.x1 >= heads[1].box.x0
                or not any(ch.isalpha() for ch in label.value)
            ):
                return None
            section = label.value
            band = band[1:]
        elif len(band) > 1 and all(r[0].value.startswith("+") for r in band[1:]):
            section = band[0][0].value
        for row in band:
            if len(row) != len(heads) or not any(ch.isalpha() for ch in row[0].value):
                return None
            if not any(number.fullmatch(c.value) for c in row[1:]):
                return None
            if any(
                not number.fullmatch(c.value) and not status.fullmatch(c.value)
                for c in row[1:]
            ):
                return None
            for col, c in zip(columns, row):
                col.append(c)
            record = source_row(row, header, item, normalize, page)
            if section:
                record["section"] = section
            records.append(record)
    if len(records) < 3:
        return None
    for i, col in enumerate(columns):
        data = col[-len(records) :]
        if i and not any(number.fullmatch(c.value) for c in data):
            return None
        anchors = [c for c in data if not c.value.endswith("]")]
        if len(anchors) < 2 or any(distance(c, heads[i]) > 3 for c in anchors):
            return None
        # A bracketed suffix extends the right edge. Its number must still
        # begin at a corroborated position within this same data column.
        for c in data:
            if c.value.endswith("]") and not any(
                abs(c.box.x0 - a.box.x0) < 2 for a in anchors
            ):
                return None
    if any(
        max(c.box.x1 for c in a) >= min(c.box.x0 for c in b)
        for a, b in zip(columns, columns[1:])
    ):
        return None
    return records


def paired_counts(groups, edge, item, normalize, page):
    if len(groups) < 4 or len(groups[0]) != 1 or len(groups[1]) != 1:
        return None
    top, heads = groups[0][0], groups[1][0]
    n = len(heads) // 2
    if (
        len(top) != 4
        or n < 2
        or len(heads) != 2 * n
        or top[1].box.x1 >= heads[0].box.x0
    ):
        return None
    if not heads[n - 1].box.x1 < edge < heads[n].box.x0:
        return None
    if [c.value for c in heads[:n]] != [c.value for c in heads[n:]]:
        return None
    header = [c.value for c in top[:2]]
    for parent, children in zip(top[2:], (heads[:n], heads[n:])):
        if not children[0].x < parent.x < children[-1].x:
            return None
        header.extend(f"{parent.value} / {c.value}" for c in children)
    if len(set(header)) != len(header):
        return None
    rows = []
    for group in groups[2:]:
        labels = [[], []]
        values = []
        for line in group:
            counts = []
            for c in line:
                if c.box.x1 < heads[0].box.x0:
                    match = [i for i in range(2) if abs(c.box.x0 - top[i].box.x0) < 2]
                    if len(match) != 1 or (match[0] == 0 and c.box.x1 >= top[1].box.x0):
                        return None
                    labels[match[0]].append(c)
                else:
                    counts.append(c)
            if counts:
                if len(counts) != len(heads) or any(
                    abs(c.box.x1 - h.box.x1) > 2
                    or not re.fullmatch(r"\d+(?:,\d{3})*", c.value)
                    for c, h in zip(counts, heads)
                ):
                    return None
                values.append(counts)
        if not 1 <= len(values) <= 2 or not any(
            len(col) == len(values) for col in labels
        ):
            return None
        for col in labels:
            if len(col) == 1 and len(values) == 2:
                if abs(col[0].y - (values[0][0].y + values[1][0].y) / 2) > 1.5:
                    return None
                col.append(col[0])
            elif len(col) != len(values) or any(
                abs(c.y - v[0].y) > 2 for c, v in zip(col, values)
            ):
                return None
        for a, b, counts in zip(*labels, values):
            row = source_row(counts, header, item, normalize, page)
            row["cells"][:0] = [a.value, b.value]
            row["bounds"][0] = normalize(a.box, page)[0]
            rows.append(row)
    return rows


def read(page, item, normalize, *, horizontal=False):
    regions = [r for r in item["regions"] if r["page"] == item["page"]]
    if len(regions) != 1:
        return None
    box = Rect(
        [
            v * (page.rect.width if i % 2 == 0 else page.rect.height)
            for i, v in enumerate(regions[0]["bounds"])
        ]
    )
    strokes = [
        d["rect"]
        for d in page.get_drawings()
        if (box + (-2, -2, 2, 2)).contains(d["rect"])
    ]
    rules = sorted(
        {
            r.y0
            for r in strokes
            if r.height < 1.5 and abs(r.x0 - box.x0) < 3 and abs(r.x1 - box.x1) < 3
        }
    )
    dividers = {
        round(r.x0)
        for r in strokes
        if r.width < 1 and r.height > 5 and box.x0 + 3 < r.x0 < box.x1 - 3
    }
    external = (
        not horizontal
        and len(dividers) == 1
        and len(rules) >= 4
        and 6 < rules[0] - box.y0 < 20
        and abs(rules[-1] - box.y1) <= 3
    )
    if external:
        rules.insert(0, box.y0)
    if (
        (not horizontal and not dividers)
        or not 3 <= len(rules) <= 60
        or abs(rules[0] - box.y0) > 3
        or abs(rules[-1] - box.y1) > 3
    ):
        return None
    groups = bands(page, box, rules)
    if not groups or not groups[0] or not groups[-1]:
        return None
    mode = "native_partial_grid"
    if external:
        rows = paired_counts(groups, next(iter(dividers)), item, normalize, page)
        mode = "native_paired_counts"
    elif not horizontal and len(dividers) == 1:
        rows = stub_matrix(groups, next(iter(dividers)), item, normalize, page)
        if rows:
            mode = "native_stub_matrix"
    if horizontal:
        spans = [
            r
            for r in strokes
            if r.height < 1.5 and r.width > 8 and rules[0] + 1 < r.y0 < rules[1] - 1
        ]
        if spans:
            rows = grouped_metrics(groups, spans, item, normalize, page)
            mode = "native_grouped_metrics"
        elif not dividers and any(not band for band in groups):
            rows = read_parts(groups, dividers, item, normalize, page)
            mode = "native_stacked_panels"
        elif not dividers:
            rows = qualified_metrics(groups, item, normalize, page)
            mode = "native_qualified_metrics"
        else:
            rows = None
        if not rows:
            rows = table_word_columns.read(page, box, rules, strokes, item, normalize)
            mode = "native_word_columns"
    elif mode == "native_partial_grid":
        rows = read_parts(groups, dividers, item, normalize, page)
    if not rows or sum(len(row["cells"]) for row in rows) > 5000:
        return None
    return {
        "idx": item["idx"],
        "page": item["page"],
        "caption": item["caption"],
        "bounds": normalize(box, page),
        "header": rows[0]["header"],
        "rows": rows,
        "extraction": mode,
        "warning": "按原页分组读取，请对照原表核对各组的列标题和单位。"
        if horizontal
        else "按原页文字对齐拆分不完整网格。空格保留，请核对表头与原表。",
    }


def read_parts(groups, dividers, item, normalize, page):
    rows = []
    part = []
    for band in groups + [[]]:
        if band:
            part.append(band)
            continue
        found = read_part(part, dividers, item, normalize, page)
        if not found:
            return None
        rows.extend(found)
        part = []
    return rows
