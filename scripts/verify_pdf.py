"""Verify docs/CHASSIS_GUIDE.pdf integrity, real measured numbers, and render PNG previews."""

from __future__ import annotations

import json
import pathlib
import statistics
import sys

import pypdf
import pypdfium2 as pdfium

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
MEASURED = REPO_ROOT / "docs" / "_measured"
PDF_PATH = REPO_ROOT / "docs" / "CHASSIS_GUIDE.pdf"
PREVIEW_DIR = REPO_ROOT / "docs" / "_pdf_src" / "previews"

FORBIDDEN = ["TBD", "XX%", "NaN", "Lorem ipsum", "[INSERT"]


def main() -> int:
    if not PDF_PATH.exists():
        print(f"FAIL: {PDF_PATH} does not exist", file=sys.stderr)
        return 1

    size_bytes = PDF_PATH.stat().st_size
    if size_bytes < 50_000:
        print(f"FAIL: PDF too small ({size_bytes} bytes < 50,000)", file=sys.stderr)
        return 1

    reader = pypdf.PdfReader(str(PDF_PATH))
    num_pages = len(reader.pages)
    if not (5 <= num_pages <= 10):
        print(f"FAIL: Expected 5..10 pages, got {num_pages}", file=sys.stderr)
        return 1

    full_text = "\n".join(page.extract_text() or "" for page in reader.pages)
    for bad in FORBIDDEN:
        if bad in full_text:
            print(f"FAIL: Forbidden token '{bad}' found in PDF text", file=sys.stderr)
            return 1

    # Verify real measured metrics appear verbatim
    evals = json.loads((MEASURED / "eval_results.json").read_text(encoding="utf-8"))
    tb = json.loads((MEASURED / "tenant_b_onboarding.json").read_text(encoding="utf-8"))
    hitl = json.loads((MEASURED / "hitl_restart_recovery.json").read_text(encoding="utf-8"))

    frt_v3 = str(evals["tenants"]["freight_logistics"]["v3_strict_guardrails"]["accuracy_pct"])
    it_v3 = str(evals["tenants"]["saas_it_onboarding"]["v3_strict_guardrails"]["accuracy_pct"])
    for needle in [
        frt_v3,
        it_v3,
        str(tb["total_yaml_lines"]),
        str(tb["elapsed_minutes"]),
        str(hitl["restart_duration_ms"]),
    ]:
        if needle not in full_text:
            print(f"FAIL: Expected measured metric '{needle}' missing from PDF text", file=sys.stderr)
            return 1

    # Render every page to PNG via pypdfium2 and assert non-blank pixel variance
    PREVIEW_DIR.mkdir(parents=True, exist_ok=True)
    doc = pdfium.PdfDocument(str(PDF_PATH))
    for i in range(len(doc)):
        page = doc[i]
        bitmap = page.render(scale=1.5)
        rgb_img = bitmap.to_pil()
        out_png = PREVIEW_DIR / f"page_{i + 1}.png"
        rgb_img.save(out_png)
        gray_img = rgb_img.convert("L")
        # Sample grayscale pixels for variance (blank page variance == 0)
        raw_pixels = (
            gray_img.get_flattened_data()
            if hasattr(gray_img, "get_flattened_data")
            else gray_img.getdata()
        )
        pixels = list(raw_pixels)[::64]
        var = statistics.pvariance(pixels)
        if var < 20.0:
            print(f"FAIL: Page {i + 1} appears blank (pixel variance={var:.2f})", file=sys.stderr)
            return 1
        print(f"  Page {i + 1}/{len(doc)}: rendered {out_png.name} (variance={var:.1f})")

    print(
        f"PDF VERIFICATION PASSED: {PDF_PATH.name} has {num_pages} pages, "
        f"{size_bytes:,} bytes, zero placeholders, all pages non-blank."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
