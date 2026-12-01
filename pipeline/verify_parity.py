#!/usr/bin/env python3
"""
verify_parity.py — stitch2elementor v30 · Etapa C4 (paridad visual medida)

Compara una página de referencia contra su conversión a Elementor y decide con
evidencia, no con una impresión:

  1. Estructura : nº de secciones/contenedores, widgets e imágenes.
  2. Geometría  : altura total y tolerancia (px o %).
  3. Píxeles    : captura fullPage en cada viewport y diff perceptual.

Requiere Playwright (Python) y, para el diff, Pillow + NumPy. Si faltan, exit 2.

Uso:
    python3 pipeline/verify_parity.py \
        --source https://sitio.com/ --target https://sitio.com/prueba/ \
        --viewports 1440x900,1024x768,390x844 \
        --threshold 0.5 --height-tolerance 8 --out qa/parity --json

Exit codes: 0 PASS · 1 FAIL · 2 mal uso o dependencias ausentes.
"""

import argparse
import json
import sys
from pathlib import Path

COUNTERS_JS = """() => ({
  height: document.body.scrollHeight,
  sections: document.querySelectorAll('.elementor-section, .e-con').length,
  widgets: document.querySelectorAll('[data-widget_type]').length,
  images: document.images.length,
  links: document.querySelectorAll('a[href]').length
})"""

LOAD_JS = """async () => {
  const step = Math.max(400, window.innerHeight * 0.8);
  for (let y = 0; y < document.body.scrollHeight; y += step) {
    window.scrollTo(0, y); await new Promise(r => setTimeout(r, 120));
  }
  window.scrollTo(0, document.body.scrollHeight);
  await new Promise(r => setTimeout(r, 600));
  window.scrollTo(0, 0);
  await new Promise(r => setTimeout(r, 400));
}"""


def parse_viewports(raw):
    out = []
    for part in raw.split(","):
        w, h = part.lower().split("x")
        out.append((int(w), int(h)))
    return out


def _pct(a_bytes, b_bytes):
    from io import BytesIO
    import numpy as np
    from PIL import Image, ImageChops
    a = Image.open(BytesIO(a_bytes)).convert("RGB")
    b = Image.open(BytesIO(b_bytes)).convert("RGB")
    w, h = min(a.width, b.width), min(a.height, b.height)
    d = ImageChops.difference(a.crop((0, 0, w, h)), b.crop((0, 0, w, h)))
    return 100 * float((np.asarray(d, dtype=np.uint8).max(axis=2) > 12).mean())


def measure(page, url, wait_ms, stable_rounds=5):
    """Captura en estado estable: repite hasta que dos tomas seguidas no cambien.

    Las animaciones de entrada y los sliders de Elementor dejan estados
    intermedios distintos entre dos cargas; comparar en ese momento mide el
    reloj, no el diseño.
    """
    page.goto(url, wait_until="networkidle", timeout=120000)
    page.wait_for_timeout(wait_ms)
    page.evaluate(LOAD_JS)
    try:
        page.evaluate("async () => { await document.fonts.ready; }")
    except Exception:
        pass
    page.wait_for_timeout(1000)
    info = page.evaluate(COUNTERS_JS)
    prev = page.screenshot(full_page=True, type="png")
    for _ in range(stable_rounds):
        page.wait_for_timeout(800)
        shot = page.screenshot(full_page=True, type="png")
        if _pct(prev, shot) < 0.02:
            return info, shot
        prev = shot
    return info, prev


def _diff_arrays(a_bytes, b_bytes):
    from io import BytesIO
    import numpy as np
    from PIL import Image, ImageChops
    a = Image.open(BytesIO(a_bytes)).convert("RGB")
    b = Image.open(BytesIO(b_bytes)).convert("RGB")
    w, h = min(a.width, b.width), min(a.height, b.height)
    d = ImageChops.difference(a.crop((0, 0, w, h)), b.crop((0, 0, w, h)))
    return (np.asarray(d, dtype=np.uint8).max(axis=2) > 12), (a.size, b.size)


def diff_percent(a_bytes, b_bytes, band=600):
    changed, sizes = _diff_arrays(a_bytes, b_bytes)
    overall = round(100 * float(changed.mean()), 4)
    bands = []
    for y in range(0, changed.shape[0], band):
        chunk = changed[y:y + band]
        bands.append((y, round(100 * float(chunk.mean()), 4)))
    worst = max(bands, key=lambda t: t[1]) if bands else (0, 0.0)
    return overall, sizes, {"band_px": band, "worst_band_y": worst[0],
                            "worst_band_percent": worst[1], "bands": len(bands)}


def main() -> int:
    ap = argparse.ArgumentParser(description="Mide paridad estructural, geométrica y de píxeles.")
    ap.add_argument("--source", required=True, help="URL de referencia (diseño original)")
    ap.add_argument("--target", required=True, help="URL de la conversión Elementor")
    ap.add_argument("--viewports", default="1440x900,390x844", help="Lista ancho x alto separada por comas")
    ap.add_argument("--threshold", type=float, default=0.5, help="Máximo %% de píxeles distintos por viewport")
    ap.add_argument("--band-max", type=float, default=1.0,
                    help="Máximo %% de píxeles distintos en cualquier franja de 600 px (diff localizado)")
    ap.add_argument("--height-tolerance", type=float, default=8.0,
                    help="Tolerancia de altura: px si >=1, %% si <1")
    ap.add_argument("--out", default="qa/parity", help="Directorio para capturas y reporte")
    ap.add_argument("--wait-ms", type=int, default=2000, help="Espera tras networkidle")
    ap.add_argument("--channel", default="chrome", help="Canal de Chromium (chrome, msedge, '')")
    ap.add_argument("--json", action="store_true", help="Reporte JSON por stdout")
    args = ap.parse_args()

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("ERROR: falta playwright (pip install playwright)", file=sys.stderr)
        return 2
    try:
        import numpy  # noqa: F401
        import PIL  # noqa: F401
    except ImportError:
        print("ERROR: faltan Pillow/NumPy para el diff de píxeles", file=sys.stderr)
        return 2

    outdir = Path(args.out)
    outdir.mkdir(parents=True, exist_ok=True)
    viewports = parse_viewports(args.viewports)
    results = []
    failures = 0

    launch = {"headless": True, "args": ["--no-sandbox"]}
    if args.channel:
        launch["channel"] = args.channel

    with sync_playwright() as p:
        browser = p.chromium.launch(**launch)
        for w, h in viewports:
            tag = f"{w}x{h}"
            try:
                ctx = browser.new_context(viewport={"width": w, "height": h})
                page = ctx.new_page()
                src_info, src_png = measure(page, args.source, args.wait_ms)
                (outdir / f"source-{tag}.png").write_bytes(src_png)
                ctx.close()
                ctx = browser.new_context(viewport={"width": w, "height": h})
                page = ctx.new_page()
                tgt_info, tgt_png = measure(page, args.target, args.wait_ms)
                (outdir / f"target-{tag}.png").write_bytes(tgt_png)
                ctx.close()
                pct, sizes, bands = diff_percent(src_png, tgt_png)
            finally:
                pass

            dh = tgt_info["height"] - src_info["height"]
            tol = args.height_tolerance if args.height_tolerance >= 1 else \
                abs(src_info["height"]) * args.height_tolerance / 100.0
            counters = {k: tgt_info[k] - src_info[k]
                        for k in ("sections", "widgets", "images", "links")}
            ok = (pct <= args.threshold
                  and bands["worst_band_percent"] <= args.band_max
                  and abs(dh) <= tol
                  and all(v == 0 for v in counters.values()))
            failures += 0 if ok else 1
            results.append({
                "viewport": tag, "pass": ok, "diff_percent": pct,
                "band_max_percent": bands["worst_band_percent"],
                "worst_band_y": bands["worst_band_y"],
                "height_source": src_info["height"], "height_target": tgt_info["height"],
                "height_delta": dh, "height_tolerance": round(tol, 2),
                "counter_delta": counters, "image_sizes": [list(sizes[0]), list(sizes[1])],
            })
        browser.close()

    report = {
        "source": args.source, "target": args.target,
        "threshold_percent": args.threshold, "band_max_percent": args.band_max,
        "pass": failures == 0,
        "viewports": results,
    }
    (outdir / "parity_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        for r in results:
            print(f"{r['viewport']:>9}  diff={r['diff_percent']:.3f}%  banda={r['band_max_percent']:.3f}%@y{r['worst_band_y']}  "
                  f"altura {r['height_source']}->{r['height_target']} ({r['height_delta']:+d})  "
                  f"contadores={r['counter_delta']}  {'PASS' if r['pass'] else 'FAIL'}")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
