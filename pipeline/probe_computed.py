#!/usr/bin/env python3
"""
probe_computed.py — stitch2elementor v31 · Modo E-Fiel (CSS computado)

Un diseñador humano mira el resultado renderizado, no el HTML. Este script
captura, en un navegador real, el estilo **computado** de cada nodo y lo agrupa
por firma de clases (y por clase suelta) para que `extract_ir.py --computed`
pueda traducir layout real: grid/flex, huecos, paddings, tipografía, colores,
fondo y comportamiento responsive.

Sin este mapa, el extractor adivina grids y anchos; con él, obedece al render.

Uso:
    python3 pipeline/probe_computed.py https://sitio.com/ -o ir/computed.json \
        --viewports 1440x900,1024x768,768x1024,390x844 [--channel chrome]

Exit codes: 0 PASS · 1 la página no cargó · 2 mal uso / faltan dependencias.
"""

import argparse
import json
import sys
from collections import Counter, defaultdict

PROPS = [
    "display", "flexDirection", "flexWrap", "justifyContent", "alignItems",
    "gap", "rowGap", "columnGap", "gridTemplateColumns",
    "paddingTop", "paddingRight", "paddingBottom", "paddingLeft",
    "marginTop", "marginRight", "marginBottom", "marginLeft",
    "position", "top", "right", "bottom", "left", "zIndex",
    "backgroundImage", "backgroundColor", "backgroundSize", "backgroundPosition",
    "maxWidth", "width", "height", "overflow",
    "textAlign", "fontFamily", "fontSize", "fontWeight", "lineHeight",
    "letterSpacing", "color", "borderRadius", "boxShadow", "objectFit",
]

TAGS = {"div", "section", "header", "footer", "nav", "main", "article",
        "aside", "figure", "ul", "li", "form", "h1", "h2", "h3", "h4", "h5",
        "h6", "p", "a", "button", "img", "span", "blockquote"}

PROBE_JS = """(arg) => {
  const {tags, props} = arg;
  const norm = v => (v === 'rgba(0, 0, 0, 0)' || v === 'transparent') ? '' : v;
  const out = [];
  document.querySelectorAll('body *').forEach(el => {
    const tag = el.tagName.toLowerCase();
    if (!tags.includes(tag)) return;
    const cls = [...el.classList].sort();
    const cs = getComputedStyle(el);
    const st = {};
    for (const p of props) st[p] = norm(cs[p] === undefined ? '' : cs[p]);
    const r = el.getBoundingClientRect();
    st.rect = [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)];
    const sig = cls.length ? tag + '|' + cls.join(' ') : '';
    out.push({ tag, sig, cls, st });
  });
  return out;
}"""


def majority(items):
    """Valor más común de una lista de dicts (campo a campo)."""
    if not items:
        return {}, 0
    keys = set().union(*(i.keys() for i in items))
    picked, conflicts = {}, 0
    for k in keys:
        vals = [json.dumps(i.get(k), sort_keys=True) for i in items]
        common, _ = Counter(vals).most_common(1)[0]
        picked[k] = json.loads(common)
        if len(set(vals)) > 1:
            conflicts += 1
    return picked, conflicts


def collect(rows, conflicts_out):
    by_sig, by_class, by_tag = defaultdict(list), defaultdict(list), defaultdict(list)
    for r in rows:
        if r["sig"]:
            by_sig[r["sig"]].append(r["st"])
        for c in r["cls"]:
            by_class[c].append(r["st"])
        by_tag[r["tag"]].append(r["st"])
    out = []
    for bucket, count_conflicts in ((by_sig, True), (by_class, False), (by_tag, False)):
        picked = {}
        for key, items in bucket.items():
            val, conf = majority(items)
            picked[key] = val
            if count_conflicts:
                conflicts_out[0] += conf
        out.append(picked)
    return out[0], out[1], out[2]


def main() -> int:
    ap = argparse.ArgumentParser(description="Captura el CSS computado por firma de clases.")
    ap.add_argument("url", help="Página a inspeccionar")
    ap.add_argument("-o", "--out", default="ir/computed.json", help="JSON de salida")
    ap.add_argument("--viewports", default="1440x900,1024x768,768x1024,390x844",
                    help="Viewports ancho x alto, el primero es la base")
    ap.add_argument("--channel", default="chrome", help="Canal de Chromium ('')")
    ap.add_argument("--wait-ms", type=int, default=2500, help="Espera tras networkidle")
    ap.add_argument("--json", action="store_true", help="Reporte por stdout")
    args = ap.parse_args()

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("ERROR: falta playwright (pip install playwright)", file=sys.stderr)
        return 2

    vps = []
    for part in args.viewports.split(","):
        w, h = part.lower().split("x")
        vps.append((int(w), int(h)))

    launch = {"headless": True, "args": ["--no-sandbox"]}
    if args.channel:
        launch["channel"] = args.channel

    base_w = vps[0][0]
    result = {"url": args.url, "baseline": base_w, "viewports": [f"{w}x{h}" for w, h in vps],
              "by_signature": {}, "by_class": {}, "by_tag": {}, "media": {}, "conflicts": 0}
    conflicts = [0]

    with sync_playwright() as p:
        browser = p.chromium.launch(**launch)
        base_sig = base_class = base_tag = None
        for w, h in vps:
            ctx = browser.new_context(viewport={"width": w, "height": h})
            page = ctx.new_page()
            try:
                page.goto(args.url, wait_until="networkidle", timeout=120000)
                page.wait_for_timeout(args.wait_ms)
                rows = page.evaluate(PROBE_JS, {"tags": sorted(TAGS), "props": PROPS})
            finally:
                ctx.close()
            sig, cls, tag = collect(rows, conflicts)
            if w == base_w:
                base_sig, base_class, base_tag = sig, cls, tag
                result["by_signature"] = sig
                result["by_class"] = cls
                result["by_tag"] = tag
            else:
                changed_sig = {}
                for key, st in sig.items():
                    base = (base_sig or {}).get(key, {})
                    diff = {k: v for k, v in st.items() if base.get(k) != v and k != "rect"}
                    if diff:
                        changed_sig[key] = diff
                changed_cls = {}
                for key, st in cls.items():
                    base = (base_class or {}).get(key, {})
                    diff = {k: v for k, v in st.items() if base.get(k) != v and k != "rect"}
                    if diff:
                        changed_cls[key] = diff
                changed_tag = {}
                for key, st in tag.items():
                    base = (base_tag or {}).get(key, {})
                    diff = {k: v for k, v in st.items() if base.get(k) != v and k != "rect"}
                    if diff:
                        changed_tag[key] = diff
                result["media"][str(w)] = {"by_signature": changed_sig,
                                           "by_class": changed_cls, "by_tag": changed_tag}
        browser.close()

    result["conflicts"] = conflicts[0]
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)

    sizes = {f"{w}": len((result["media"].get(str(w)) or {}).get("by_signature", {}))
             for w, _ in vps[1:]}
    summary = {"out": args.out, "signatures": len(result["by_signature"]),
               "classes": len(result["by_class"]), "media_changed": sizes,
               "conflicts": result["conflicts"]}
    print(json.dumps(summary, ensure_ascii=False) if args.json else
          f"[E1c] {summary['signatures']} firmas · {summary['classes']} clases · "
          f"conflictos={summary['conflicts']} → {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
