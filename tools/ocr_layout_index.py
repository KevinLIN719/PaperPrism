"""Precompute local PP-Layout CDLA boxes for an existing PaperPrism OCR copy."""
import argparse
import hashlib
import json
from pathlib import Path
import tempfile

import numpy as np
import pymupdf
from rapid_layout import RapidLayout




def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", type=Path)

    args = parser.parse_args()

    cache = Path(__file__).resolve().parents[1] / "store" / "layout-cdla-v1" / digest(args.pdf)
    cache.mkdir(parents=True, exist_ok=True)
    engine = RapidLayout(model_type="pp_layout_cdla", 
                         conf_thresh=.35, engine_cfg={"intra_op_num_threads": 4, "inter_op_num_threads": 1})
    with pymupdf.open(args.pdf) as doc, tempfile.TemporaryDirectory(dir=cache) as folder:
        for page in doc:
            target = cache / f"{page.number+1}.json"
            if target.exists():
                continue
            zoom = 1280 / max(page.rect.width, page.rect.height)
            pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), annots=False)
            img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
            result = engine(img[:, :, ::-1].copy())
            records = []
            for name, box, score in zip(result.class_names or [], result.boxes or [], result.scores or []):
                rect = [round(float(v) * (page.rect.height/pix.height if i % 2 else page.rect.width/pix.width), 2)
                        for i, v in enumerate(box)]
                records.append([name, rect, round(float(score), 4)])
            part = Path(folder) / "page.json"
            part.write_text(json.dumps(records), encoding="utf8")
            part.replace(target)
            if page.number % 25 == 0:
                print(page.number + 1, len(records), flush=True)
        (cache / "complete").write_text(str(len(doc)), encoding="ascii")


if __name__ == "__main__":
    main()
