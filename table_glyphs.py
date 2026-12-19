import hashlib
import re

# SHA-256 of MuPDF SVG path data, visually checked against the original glyphs.
# Font names, character codes and subset glyph IDs are not stable identifiers.
# A different outline or SVG serialization deliberately gives no result.
OUTLINES = {
    "b18b54e457a67e2b9c46f1f056bc00f5beb72aae2ffa054adf2698b240832179": "∑",
    "526e56dbc05710822574ca4d39450e135a5dfa44aa6a862d32cee48870c831af": "≤",
    "691c4b4e7d6e6cb9ed435161d2ca5404b811a28fda6cbec1bb12e5d9ff3ed024": "≥",
    "48f505c96098931857def0b8438cdb4a163f98f5524b0e0766e5ac441574c83d": "−",
    "65eafc03d0a07cf78c62bb2b4b47ab6367db1270c7ea595b2d832325fb6f602a": "+",
}


def symbols(svg):
    paths = dict(re.findall(r'<path id="(font_\d+_\d+)" d="([^"]+)"', svg))
    for name, matrix in re.findall(
        r'<use data-text="(?:&#xfffd;|&#x00fe;)" xlink:href="#(font_\d+_\d+)" transform="matrix\(([^)]+)\)"',
        svg,
    ):
        values = matrix.split(",")
        if len(values) != 6 or name not in paths:
            continue
        a, b, c, d, x, y = map(float, values)
        if a > 0 and a == -d and b == c == 0:
            digest = hashlib.sha256(paths[name].encode()).hexdigest()
            yield x, y, OUTLINES.get(digest)


def page_symbols(page):
    if page.rotation or page.get_image_info():
        return []
    try:
        return list(symbols(page.get_svg_image(text_as_path=True)))
    except (RuntimeError, ValueError):
        return []


def restore(page, words):
    glyphs = page_symbols(page)
    result = []
    for w in words:
        if "\ufffd" not in w[4]:
            result.append(w)
            continue
        if w[4].count("\ufffd") != 1 or not w[4].startswith(("\ufffd", "(\ufffd")):
            return None
        hits = [g for g in glyphs if w[0] - 0.01 <= g[0] < w[2] and w[1] < g[1] < w[3]]
        if len(hits) != 1 or hits[0][2] is None:
            return None
        x, _, sign = hits[0]
        if w[4].startswith("\ufffd") and abs(x - w[0]) > 0.01:
            return None
        glyphs.remove(hits[0])
        result.append((*w[:4], w[4].replace("\ufffd", sign), *w[5:]))
    return result
