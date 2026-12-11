"""Извлечение изображений экранов ПУ-13 из PDF-документации."""
from pathlib import Path
import json
import fitz
import numpy as np
import cv2

ROOT = Path(__file__).resolve().parent.parent
PDF_PATH = ROOT / "Kei_774_s_s_dokumentatsiei_774.pdf"
OUT_DIR = ROOT / "data" / "pdf_images"


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    doc = fitz.open(PDF_PATH)
    meta = []
    seen_xrefs = set()

    for page_idx in range(len(doc)):
        page = doc[page_idx]
        images = page.get_images(full=True)
        for img_idx, img_info in enumerate(images):
            xref = img_info[0]
            if xref in seen_xrefs:
                continue
            seen_xrefs.add(xref)
            base = doc.extract_image(xref)
            w, h = base["width"], base["height"]
            if w < 150 or h < 50:
                continue
            ext = base["ext"]
            fname = f"p{page_idx + 1:02d}_i{img_idx:02d}_x{xref}_{w}x{h}.{ext}"
            out_path = OUT_DIR / fname
            out_path.write_bytes(base["image"])

            arr = cv2.imdecode(np.frombuffer(base["image"], np.uint8), cv2.IMREAD_COLOR)
            if arr is None:
                continue
            # Доля зелёных пикселей — быстрая оценка, экран ли это ПУ-13
            b, g, r = cv2.split(arr)
            green_mask = (g.astype(np.int16) - np.maximum(r, b).astype(np.int16) > 15) & (g > 45)
            dark_mask = (r < 40) & (g < 45) & (b < 40)
            meta.append(
                {
                    "file": fname,
                    "page": page_idx + 1,
                    "xref": xref,
                    "width": w,
                    "height": h,
                    "aspect": round(w / h, 3),
                    "green_ratio": round(float(green_mask.mean()), 4),
                    "dark_ratio": round(float(dark_mask.mean()), 4),
                }
            )

    (OUT_DIR / "index.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False))
    print(f"Extracted {len(meta)} unique images to {OUT_DIR}")
    for item in meta:
        print(
            f"  p{item['page']:02d} {item['file']} aspect={item['aspect']} "
            f"green={item['green_ratio']} dark={item['dark_ratio']}"
        )


if __name__ == "__main__":
    main()
