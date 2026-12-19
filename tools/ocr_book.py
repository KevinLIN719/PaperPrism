"""Build a separate searchable copy of a scanned Chinese PDF on Windows."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

import pymupdf as pdf


def recognize(doc, cache):
    cache.mkdir(parents=True, exist_ok=True)
    if all((cache / f"{page.number}.json").exists() or page.get_text().strip() for page in doc):
        return
    with tempfile.TemporaryDirectory(dir=cache) as folder, subprocess.Popen(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
         "-File", str(Path(__file__).with_name("windows_ocr.ps1"))],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, encoding="utf-8",
    ) as worker:
        try:
            image = Path(folder).resolve() / "page.png"
            for page in doc:
                target = cache / f"{page.number}.json"
                if target.exists() or page.get_text().strip():
                    continue
                scale = min(3, 2400 / max(page.rect.width, page.rect.height))
                pix = page.get_pixmap(matrix=pdf.Matrix(scale, scale), annots=False)
                pix.save(str(image))
                worker.stdin.write(str(image) + "\n")
                worker.stdin.flush()
                reply = worker.stdout.readline()
                if not reply:
                    raise RuntimeError(f"OCR stopped on page {page.number + 1}")
                rows = json.loads(reply)
                partial = Path(folder) / "result.json"
                partial.write_text(json.dumps([pix.width, pix.height, rows], ensure_ascii=False), encoding="utf-8")
                partial.replace(target)
                if page.number % 10 == 0:
                    print(f"OCR {page.number + 1}/{len(doc)}", flush=True)
        finally:
            worker.stdin.close()


def recognize_rapid(doc, cache):
    """Offline PP-OCRv6, retaining the original PDF coordinate system."""
    import numpy as np
    from rapidocr import RapidOCR

    cache.mkdir(parents=True, exist_ok=True)
    engine = RapidOCR(params={
        "EngineConfig.onnxruntime.intra_op_num_threads": 4,
        "EngineConfig.onnxruntime.inter_op_num_threads": 1,
        "Global.log_level": "warning",
        "Global.use_cls": False,
        "Det.limit_type": "max",
        "Det.limit_side_len": 1536,
        "Det.unclip_ratio": 1.4,
    })
    with tempfile.TemporaryDirectory(dir=cache) as folder:
        for page in doc:
            target = cache / f"{page.number}.json"
            if target.exists() or page.get_text().strip():
                continue
            scale = min(3, 2000 / max(page.rect.width, page.rect.height))
            pix = page.get_pixmap(matrix=pdf.Matrix(scale, scale), annots=False)
            pixels = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
            result = engine(pixels[:, :, ::-1].copy())
            rows = []
            if result.boxes is not None:
                for box, text in zip(result.boxes, result.txts):
                    x, y = box.min(axis=0).tolist()
                    right, bottom = box.max(axis=0).tolist()
                    rows.append([[text, x, y, right - x, bottom - y]])
            partial = Path(folder) / "result.json"
            partial.write_text(json.dumps([pix.width, pix.height, rows], ensure_ascii=False), encoding="utf-8")
            partial.replace(target)
            if page.number % 10 == 0:
                print(f"PP-OCRv6 {page.number + 1}/{len(doc)}", flush=True)


def add_layer(page, data):
    width, height, rows = data
    sx, sy = page.rect.width / width, page.rect.height / height
    shape = page.new_shape()
    for row in rows:
        if not row:
            continue
        parts = []
        for word, *_ in row:
            if parts and word[:1].isascii() and word[:1].isalnum() and parts[-1][-1:].isascii() and parts[-1][-1:].isalnum():
                parts.append(" ")
            parts.append(word)
        text = "".join(parts).strip()
        if not text:
            continue
        left = min(x for _, x, y, w, h in row) * sx
        right = max(x + w for _, x, y, w, h in row) * sx
        top = min(y for _, x, y, w, h in row) * sy
        bottom = max(y + h for _, x, y, w, h in row) * sy
        size = bottom - top
        if size <= 0 or right <= left:
            continue
        origin = pdf.Point(left, bottom - size * .10) * page.derotation_matrix
        stretch = (right - left) / (size * len(text))
        matrix = pdf.Matrix(stretch, 1) if page.rotation % 180 == 0 else pdf.Matrix(1, stretch)
        shape.insert_text(origin, text, fontname="china-s", fontsize=size, render_mode=3,
                          morph=(origin, matrix), rotate=page.rotation)
    shape.commit()


def write_copy(doc, cache, output):
    meta = doc.metadata
    meta["keywords"] = (meta.get("keywords") or "") + " PaperPrism-OCR-v1"
    doc.set_metadata(meta)
    for page in doc:
        target = cache / f"{page.number}.json"
        if target.exists():
            add_layer(page, json.loads(target.read_text(encoding="utf-8")))
    with tempfile.TemporaryDirectory(dir=output.parent) as folder:
        result = Path(folder) / "ocr.pdf"
        doc.save(result)
        with pdf.open(result) as check:
            if len(check) != len(doc) or not any(p.get_text().strip() for p in check):
                raise ValueError("No readable text found")
        if output.exists():
            raise FileExistsError(output)
        result.rename(output)




def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--cache-only", action="store_true")
    parser.add_argument("--engine", choices=["windows", "rapid"], default="windows")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Output already exists")
    key = hashlib.sha256()
    with args.source.open("rb") as stream:
        for block in iter(lambda: stream.read(1048576), b""):
            key.update(block)
    rapid = args.engine == "rapid"
    namespace = "ocr-rapid-v6-1" if rapid else "ocr-v1"
    cache = Path(__file__).resolve().parents[1] / "store" / namespace / key.hexdigest()
    with pdf.open(args.source) as doc:
        if rapid:
            recognize_rapid(doc, cache)
        else:
            recognize(doc, cache)
        if not args.cache_only:
            write_copy(doc, cache, args.output)


if __name__ == "__main__":
    main()
