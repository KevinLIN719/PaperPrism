from dataclasses import dataclass

import m1_parse

Rect = m1_parse.pymupdf.Rect


@dataclass
class Cell:
    box: Rect
    value: str

    @property
    def x(self):
        return (self.box.x0 + self.box.x1) / 2

    @property
    def y(self):
        return (self.box.y0 + self.box.y1) / 2


def source_row(row, header, item, normalize, page):
    bounds = Rect()
    for c in row:
        if c:
            bounds |= c.box
    return {
        "header": header,
        "cells": [c.value if c else "" for c in row],
        "page": item["page"],
        "bounds": normalize(bounds, page),
    }
