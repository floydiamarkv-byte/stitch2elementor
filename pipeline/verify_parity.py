#!/usr/bin/env python3
"""
verify_parity.py — stitch2elementor v32 · Etapa C4 (paridad visual medida por franjas)

Compara una página de referencia contra su conversión a Elementor y decide con
evidencia (soporta runner remoto CT114 vía --ws / S2E_PLAYWRIGHT_WS o Chromium local):

  1. Estructura : nº de secciones/contenedores, widgets, imágenes y enlaces.
  2. Geometría  : altura total y tolerancia (px o %).
  3. Píxeles    : captura fullPage en estado estable + diff global y por franjas de 600 px + SHA-256.

Exit codes: 0 PASS · 1 FAIL · 2 mal uso o dependencias ausentes.
"""

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

COUNTERS_JS = """() => ({
  height: document.body.scrollHeight,
  sections: document.querySelectorAll('.elementor-section, .e-con, header, section, footer').length,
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
    """Captura en estado estable: repite hasta que dos tomas seguidas no cambien."""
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


def _open_browser(p, source_url: str, target_url: str, ws_url: str, channel: str):
    is_local = source_url.lower().startswith("file://") or target_url.lower().startswith("file://")
    if ws_url and not is_local:
        return p.chromium.connect(ws_url, timeout=15000), "remote_ws"

    base_args = ["--no-sandbox"]
    candidates = []
    if channel:
        candidates.append({"headless": True, "args": base_args, "channel": channel})
    candidates.append({"headless": True, "args": base_args})
    for sys_bin in ("/usr/bin/chromium", "/usr/bin/chromium-browser", "/usr/bin/google-chrome"):
        if Path(sys_bin).exists():
            candidates.append({"headless": True, "args": base_args, "executable_path": sys_bin})

    last_err = None
    for cfg in candidates:
        try:
            return p.chromium.launch(**cfg), "local"
        except Exception as exc:
            last_err = exc
    raise RuntimeError(f"No se pudo abrir navegador Playwright: {last_err}")


def main() -> int:
    ap = argparse.ArgumentParser(description="Mide paridad estructural, geométrica y de píxeles.")
    ap.add_argument("--source", required=True, help="URL de referencia (diseño original)")
    ap.add_argument("--target", required=True, help="URL de la conversión Elementor")
    ap.add_argument("--viewports", default="1440x900,375x812", help="Lista ancho x alto separada por comas")
    ap.add_argument("--threshold", type=float, default=0.5, help="Máximo %% de píxeles distintos por viewport")
    ap.add_argument("--band-max", type=float, default=1.0,
                    help="Máximo %% de píxeles distintos en cualquier franja de 600 px")
    ap.add_argument("--height-tolerance", type=float, default=8.0,
                    help="Tolerancia de altura: px si >=1, %% si <1")
    ap.add_argument("--out", default="qa/parity", help="Directorio para capturas y reporte")
    ap.add_argument("--wait-ms", type=int, default=2000, help="Espera tras networkidle")
    ap.add_argument("--channel", default="chrome", help="Canal de Chromium local (chrome, msedge, '')")
    ap.add_argument("--ws", default=os.environ.get("S2E_PLAYWRIGHT_WS", ""),
                    help="Endpoint Playwright remoto CT114 (default: env S2E_PLAYWRIGHT_WS)")
    ap.add_argument("--ignore-counters", action="store_true",
                    help="En Modo E-Fiel (HTML Stitch -> Elementor), evalúa altura y píxeles sin exigir empate de [data-widget_type]")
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

    with sync_playwright() as p:
        try:
            browser, runner_mode = _open_browser(p, args.source, args.target, args.ws, args.channel)
        except Exception as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2

        for w, h in viewports:
            tag = f"{w}x{h}"
            ctx = browser.new_context(viewport={"width": w, "height": h}, ignore_https_errors=True)
            page = ctx.new_page()
            src_info, src_png = measure(page, args.source, args.wait_ms)
            src_file = outdir / f"source-{tag}.png"
            src_file.write_bytes(src_png)
            src_sha = hashlib.sha256(src_png).hexdigest()
            ctx.close()

            ctx = browser.new_context(viewport={"width": w, "height": h}, ignore_https_errors=True)
            page = ctx.new_page()
            tgt_info, tgt_png = measure(page, args.target, args.wait_ms)
            tgt_file = outdir / f"target-{tag}.png"
            tgt_file.write_bytes(tgt_png)
            tgt_sha = hashlib.sha256(tgt_png).hexdigest()
            ctx.close()

            pct, sizes, bands = diff_percent(src_png, tgt_png)
            dh = tgt_info["height"] - src_info["height"]
            tol = args.height_tolerance if args.height_tolerance >= 1 else \
                abs(src_info["height"]) * args.height_tolerance / 100.0
            counters = {k: tgt_info[k] - src_info[k]
                        for k in ("sections", "widgets", "images", "links")}
            counters_ok = True if args.ignore_counters else all(v == 0 for v in counters.values())
            ok = (pct <= args.threshold
                  and bands["worst_band_percent"] <= args.band_max
                  and abs(dh) <= tol
                  and counters_ok)
            failures += 0 if ok else 1
            results.append({
                "viewport": tag, "pass": ok, "diff_percent": pct,
                "band_max_percent": bands["worst_band_percent"],
                "worst_band_y": bands["worst_band_y"],
                "height_source": src_info["height"], "height_target": tgt_info["height"],
                "height_delta": dh, "height_tolerance": round(tol, 2),
                "counter_delta": counters,
                "image_sizes": [list(sizes[0]), list(sizes[1])],
                "screenshots": {
                    "source": {"path": str(src_file), "sha256": src_sha},
                    "target": {"path": str(tgt_file), "sha256": tgt_sha},
                },
            })
        browser.close()

    report = {
        "source": args.source, "target": args.target,
        "runner": runner_mode,
        "threshold_percent": args.threshold, "band_max_percent": args.band_max,
        "pass": failures == 0,
        "viewports": results,
    }
    (outdir / "parity_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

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
