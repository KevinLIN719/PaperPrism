import m1_parse

Rect = m1_parse.pymupdf.Rect


def tiles(images, cap):
    nearby = sorted(
        (
            r
            for r in images
            if 2 <= cap.y0 - r.y1 <= 20
            and r.height >= 16
            and r.x0 >= cap.x0 - 6
            and r.x1 <= cap.x1 + 6
        ),
        key=lambda r: r.x0,
    )
    if not nearby:
        return None
    box = Rect(nearby[0])
    for r in nearby[1:]:
        if (
            abs(box.y0 - r.y0) > 2
            or abs(box.y1 - r.y1) > 2
            or not -1 <= r.x0 - box.x1 <= 8
        ):
            return None
        box |= r
    if box.width >= cap.width * 0.85 and abs(box.x0 + box.x1 - cap.x0 - cap.x1) < 12:
        return box


def vector_strip(page, caption, others, blocks):
    cap = Rect(caption["bbox"])
    middle = page.rect.width / 2
    left = middle if cap.x0 > middle else 0
    right = middle if cap.x1 < middle else page.rect.width
    floor = max(
        [cap.y0 - 245, 0]
        + [c.y1 for c in others if c.y1 < cap.y0 and c.x1 > left and c.x0 < right]
    )
    paths = sorted(
        (
            o["rect"]
            for o in page.get_drawings()
            if o.get("fill") != (1.0, 1.0, 1.0)
            and floor <= o["rect"].y0 <= o["rect"].y1 < cap.y0
            and left <= o["rect"].x0 <= o["rect"].x1 <= right
        ),
        key=lambda r: -r.y1,
    )
    if not paths or not 3 <= cap.y0 - paths[0].y1 <= 32:
        return None
    cluster = []
    top = paths[0].y1
    for r in paths:
        if top - r.y1 > 34:
            break
        cluster.append(r)
        top = min(top, r.y0)
    if len(cluster) < 10 or top - floor < 5:
        return None
    body = Rect(
        min(r.x0 for r in cluster), top, max(r.x1 for r in cluster), cluster[0].y1
    )
    if (
        body.height < 45
        or body.width < (right - left) * 0.5
        or body.width < cap.width * 0.7
    ):
        return None
    if (
        abs(
            body.x0
            + body.x1
            - (cap.x0 + cap.x1 if left or right == middle else 2 * middle)
        )
        > 32
    ):
        return None
    # Repeated vertical dividers below a horizontal rule identify a tabular figure.
    vertical = [r for r in cluster if r.height >= 8 and r.width < 1]
    grid = (
        len(vertical) >= 6
        and len({round(r.x0) for r in vertical}) >= 2
        and any(r.width > body.width * 0.9 for r in cluster)
    )
    stacked = (
        len(cluster) > 100
        and len({round(r.y0) for r in cluster if r.width > body.width * 0.75}) >= 6
    )
    if (
        not grid
        and not stacked
        and sum(r.width > 10 and r.height > 10 for r in cluster) < 3
    ):
        return None
    labels = []
    for block in blocks:
        for line in block["lines"]:
            for span in line["spans"]:
                rect = Rect(span["bbox"])
                if (
                    not span["text"].strip()
                    or rect.y0 >= cap.y0
                    or rect.y1 < top - 3
                    or rect.x1 <= left
                    or rect.x0 >= right
                ):
                    continue
                if (
                    span["size"] > caption["size"] * (1.01 if grid else 0.98)
                    or len(span["text"]) > 32
                    or rect.x0 < body.x0 - 14
                    or rect.x1 > body.x1 + 14
                    or rect.y1 >= cap.y0
                ):
                    return None
                labels.append(rect)
    if len(labels) < 3:
        return None
    for r in labels:
        body |= r
    if (
        cap.y0 - body.y1 < 3
        or cap.y0 - body.y1 > 18
        or any((body & r).get_area() > 1 for r in others)
    ):
        return None
    if any((Rect(i["bbox"]) & body).get_area() > 1 for i in page.get_image_info()):
        return None
    return list(body)


def recover(page, caption, captions, boxes, blocks):
    result = clustered(page, caption, captions, boxes, blocks)
    if result or boxes:
        return result
    return vector_strip(
        page, caption, [Rect(c["bbox"]) for c in captions if c is not caption], blocks
    )


def clustered(page, caption, captions, boxes, blocks):
    cap = Rect(caption["bbox"])
    others = [Rect(c["bbox"]) for c in captions if c is not caption]
    crossed = any(
        (Rect(b) & cap).get_area() > 1 and Rect(b).y1 > cap.y1 + 12 for b in boxes
    )
    if boxes and not crossed:
        return None
    floor = max(
        (c.y1 for c in others if c.y1 < cap.y0 and c.x1 > cap.x0 and c.x0 < cap.x1),
        default=0,
    )
    images = [Rect(i["bbox"]) for i in page.get_image_info()]
    body = tiles(images, cap)
    if body:
        if boxes and not any(Rect(b).width > 1.5 * cap.width for b in boxes):
            return None
        if any(
            r.y1 <= body.y0 + 1
            and body.y0 - r.y1 < 16
            and r.x0 < body.x1
            and r.x1 > body.x0
            for r in images
        ):
            return None
    elif any(
        0 < max(r.y0 - cap.y1, cap.y0 - r.y1) < 145 and r.x0 < cap.x1 and r.x1 > cap.x0
        for r in others
    ):
        # Only consider the short, bounded strip above this caption. Oversized
        # white page backgrounds can cross multiple charts and are not evidence.
        floor = max(floor, cap.y0 - 130)
        paths = [
            o["rect"]
            for o in page.get_drawings()
            if o.get("fill") != (1.0, 1.0, 1.0)
            and floor <= o["rect"].y0 <= o["rect"].y1 < cap.y0
            and cap.x0 - 6 <= o["rect"].x0
            and o["rect"].x1 <= cap.x1 + 6
        ]
        if len(paths) < 8:
            return None
        body = Rect(
            min(r.x0 for r in paths),
            min(r.y0 for r in paths),
            max(r.x1 for r in paths),
            max(r.y1 for r in paths),
        )
        if (
            body.width < cap.width * 0.8
            or body.height < 30
            or body.y0 - floor < 4
            or not 2 <= cap.y0 - body.y1 <= 22
        ):
            return None
        for r in images:
            if (r & body).get_area() and (r.y0 < body.y0 - 5 or r.y1 > body.y1 + 5):
                return None
        for b in blocks:
            r = Rect(b["bbox"])
            if (
                cap.x0 - 6 <= r.x0
                and r.x1 <= cap.x1 + 6
                and floor <= r.y0
                and r.y1 < cap.y0
                and r.y1 >= body.y0 - 8
                and r.y0 <= body.y1 + 8
            ):
                if (
                    max(s["size"] for line in b["lines"] for s in line["spans"])
                    > caption["size"] * 1.1
                ):
                    return None
                body |= r
    else:
        return None
    if body.y0 < floor or any((body & r).get_area() > 1 for r in others):
        return None
    for block in blocks:
        r = Rect(block["bbox"])
        if min(r.x1, body.x1) <= max(r.x0, body.x0):
            continue
        if body.y1 <= r.y0 and r.y1 <= cap.y0:
            return None
        if (r & body).get_area() > 1 and any(
            len(s["text"].strip()) > 30 and s["size"] > caption["size"] * 1.05
            for line in block["lines"]
            for s in line["spans"]
        ):
            return None
    return list(body)
