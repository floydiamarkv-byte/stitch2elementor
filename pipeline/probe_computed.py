#!/usr/bin/env python3
"""
probe_computed.py — stitch2elementor v32 · Modo E-Fiel (CSS computado + CDP Matched Styles)

Un diseñador humano mira el resultado renderizado y sus tokens, no solo el HTML plano.
Este script captura en un navegador real (CT114 vía S2E_PLAYWRIGHT_WS o Chromium local):
  1. Estilo **computado** de cada nodo agrupado por contexto de ancestro (`by_scoped`),
     por firma de clases (`by_signature`), por clase (`by_class`) y por etiqueta (`by_tag`).
  2. Reglas **declaradas vía CDP** (`CSS.getMatchedStylesForNode`): funciones fluidas
     (`clamp()`, `calc()`, `var(--*)`), estados `:hover` / `:focus` y pseudo-elementos
     (`::before`, `::after`), además de detectar capas `.elementor-motion-effects-layer`.

Uso:
    python3 pipeline/probe_computed.py https://sitio.com/ -o ir/computed.json \
        --viewports 1440x900,1024x768,768x1024,375x812 [--ws ws://192.168.1.238:3000/playwright]

Exit codes: 0 PASS · 1 la página no cargó · 2 mal uso / faltan dependencias.
"""

import argparse
import json
import os
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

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
    "borderTopWidth", "borderTopStyle", "borderTopColor",
]

TAGS = {"div", "section", "header", "footer", "nav", "main", "article",
        "aside", "figure", "ul", "li", "form", "h1", "h2", "h3", "h4", "h5",
        "h6", "p", "a", "button", "img", "span", "blockquote"}

LANDMARKS = ["header", "footer", "nav", "section", "main", "article", "aside"]

PROBE_JS = """(arg) => {
  const {tags, props, landmarks} = arg;
  const norm = v => (v === 'rgba(0, 0, 0, 0)' || v === 'transparent') ? '' : v;
  const cleanCls = el => [...el.classList]
    .filter(c => !/^(elementor-(invisible|animated|motion-effects)|e-lazyloaded)/i.test(c))
    .sort();
  const ancestorScope = el => {
    let cur = el.parentElement;
    while (cur && cur.tagName && cur.tagName.toLowerCase() !== 'body') {
      const t = cur.tagName.toLowerCase();
      const c = cleanCls(cur);
      if (c.length || landmarks.includes(t)) {
        return c.length ? (t + '.' + c.join('.')) : t;
      }
      cur = cur.parentElement;
    }
    return '';
  };
  const out = [];
  let idx = 0;
  document.querySelectorAll('body *').forEach(el => {
    const tag = el.tagName.toLowerCase();
    if (!tags.includes(tag)) return;
    idx += 1;
    el.setAttribute('data-s2e-probe-id', String(idx));
    const cls = cleanCls(el);
    const cs = getComputedStyle(el);
    const st = {};
    for (const p of props) st[p] = norm(cs[p] === undefined ? '' : cs[p]);
    const r = el.getBoundingClientRect();
    st.rect = [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)];
    const hasMotion = !!el.querySelector(':scope > .elementor-motion-effects-container, :scope > .elementor-motion-effects-layer, .elementor-motion-effects-layer');
    if (hasMotion && (tag === 'section' || tag === 'div' || tag === 'header')) {
      const directMotion = [...el.children].some(ch =>
        ch.classList && (ch.classList.contains('elementor-motion-effects-container') ||
                         ch.classList.contains('elementor-motion-effects-layer')));
      if (directMotion) st.hasMotionLayer = true;
    }
    const sig = cls.length ? (tag + '|' + cls.join(' ')) : '';
    const anc = ancestorScope(el);
    const leafKey = sig || tag;
    const scoped = anc ? (anc + '>' + leafKey) : leafKey;
    out.push({ id: idx, tag, sig, scoped, cls, st });
  });
  return out;
}"""

FLUID_RE = re.compile(r"(clamp\(|calc\(|min\(|max\(|var\(--)", re.IGNORECASE)
TRACKED_RAW_PROPS = {
    "font-size", "line-height", "letter-spacing", "color",
    "background-color", "background", "gap", "row-gap", "column-gap",
    "padding", "padding-top", "padding-right", "padding-bottom", "padding-left",
    "border-radius", "border-color",
}
PSEUDO_PROPS = {
    "content", "background", "background-color", "background-image",
    "color", "width", "height", "top", "right", "bottom", "left",
    "position", "opacity", "border", "border-radius", "display",
}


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
    by_scoped = defaultdict(list)
    by_sig = defaultdict(list)
    by_class = defaultdict(list)
    by_tag = defaultdict(list)
    for r in rows:
        if r.get("scoped"):
            by_scoped[r["scoped"]].append(r["st"])
        if r["sig"]:
            by_sig[r["sig"]].append(r["st"])
        for c in r["cls"]:
            by_class[c].append(r["st"])
        by_tag[r["tag"]].append(r["st"])
    out = []
    for bucket, count_conflicts in (
        (by_scoped, False),
        (by_sig, True),
        (by_class, False),
        (by_tag, False),
    ):
        picked = {}
        for key, items in bucket.items():
            val, conf = majority(items)
            picked[key] = val
            if count_conflicts:
                conflicts_out[0] += conf
        out.append(picked)
    return out[0], out[1], out[2], out[3]


def _extract_cdp_styles(ctx, page, rows):
    """Captura reglas declaradas (clamp/var, :hover/:focus y ::before/::after) vía CDP."""
    stats = {"fluid_tokens": 0, "hover_rules": 0, "pseudo_elements": 0}
    by_probe_id = {str(r["id"]): r for r in rows}
    if not by_probe_id:
        return stats
    try:
        cdp = ctx.new_cdp_session(page)
        cdp.send("DOM.enable")
        cdp.send("CSS.enable")
        doc = cdp.send("DOM.getDocument", {"depth": -1})
    except Exception:
        return stats

    node_map = {}

    def walk_dom(n):
        attrs = n.get("attributes") or []
        for i in range(0, len(attrs) - 1, 2):
            if attrs[i] == "data-s2e-probe-id" and attrs[i + 1] in by_probe_id:
                node_map[attrs[i + 1]] = n["nodeId"]
        for ch in n.get("children") or []:
            walk_dom(ch)

    walk_dom(doc.get("root") or {})

    for pid, node_id in node_map.items():
        row = by_probe_id[pid]
        try:
            matched = cdp.send("CSS.getMatchedStylesForNode", {"nodeId": node_id})
        except Exception:
            continue

        raw_tokens = {}
        hover_props = {}
        focus_props = {}

        # Inline style primero, luego reglas CSS ordenadas por cascada
        inline_props = ((matched.get("inlineStyle") or {}).get("cssProperties")) or []
        for prop in inline_props:
            pname = (prop.get("name") or "").lower()
            pval = (prop.get("value") or "").strip()
            if pname in TRACKED_RAW_PROPS and FLUID_RE.search(pval):
                raw_tokens[pname] = pval

        for entry in matched.get("matchedCSSRules") or []:
            rule = entry.get("rule") or {}
            sel_text = ", ".join(
                (s.get("text") or "") for s in ((rule.get("selectorList") or {}).get("selectors") or [])
            )
            css_props = ((rule.get("style") or {}).get("cssProperties")) or []
            is_hover = ":hover" in sel_text
            is_focus = ":focus" in sel_text
            for prop in css_props:
                pname = (prop.get("name") or "").lower()
                pval = (prop.get("value") or "").strip()
                if not pname or not pval or prop.get("disabled"):
                    continue
                if is_hover and pname in ("background-color", "background", "color", "border-color", "transform"):
                    hover_props[pname] = pval
                elif is_focus and pname in ("border-color", "outline", "box-shadow", "color"):
                    focus_props[pname] = pval
                elif not is_hover and not is_focus and pname in TRACKED_RAW_PROPS and FLUID_RE.search(pval):
                    raw_tokens[pname] = pval

        # Pseudo-elementos ::before / ::after
        pseudos = {}
        for pe in matched.get("pseudoElements") or []:
            ptype = (pe.get("pseudoType") or "").lower()
            if ptype not in ("before", "after"):
                continue
            pdict = {}
            for em in pe.get("matches") or []:
                cprops = (((em.get("rule") or {}).get("style") or {}).get("cssProperties")) or []
                for prop in cprops:
                    pname = (prop.get("name") or "").lower()
                    pval = (prop.get("value") or "").strip()
                    if pname in PSEUDO_PROPS and pval and not prop.get("disabled"):
                        pdict[pname] = pval
            content_val = pdict.get("content", "")
            if content_val and content_val not in ("none", "normal"):
                pseudos[ptype] = pdict

        if raw_tokens:
            row["st"]["rawTokens"] = raw_tokens
            stats["fluid_tokens"] += 1
        if hover_props:
            row["st"]["hover"] = hover_props
            stats["hover_rules"] += 1
        if focus_props:
            row["st"]["focus"] = focus_props
        if pseudos:
            row["st"]["pseudo"] = pseudos
            stats["pseudo_elements"] += 1

    try:
        cdp.detach()
    except Exception:
        pass
    return stats


def _open_browser(playwright_instance, url: str, ws_url: str, channel: str):
    """Conecta a CT114 (S2E_PLAYWRIGHT_WS) para URLs HTTP(S) o lanza Chromium local."""
    is_local_file = url.lower().startswith("file://")
    if ws_url and not is_local_file:
        return playwright_instance.chromium.connect(ws_url, timeout=15000), True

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
            return playwright_instance.chromium.launch(**cfg), False
        except Exception as exc:
            last_err = exc
    raise RuntimeError(f"No se pudo iniciar navegador Playwright/Chromium: {last_err}")


def main() -> int:
    ap = argparse.ArgumentParser(description="Captura el CSS computado y reglas CDP por contexto y firma de clases.")
    ap.add_argument("url", help="Página a inspeccionar (https://... o file:///...)")
    ap.add_argument("-o", "--out", default="ir/computed.json", help="JSON de salida")
    ap.add_argument("--viewports", default="1440x900,1024x768,768x1024,375x812",
                    help="Viewports ancho x alto, el primero es la base")
    ap.add_argument("--channel", default="chrome", help="Canal de Chromium local ('chrome' o '')")
    ap.add_argument("--ws", default=os.environ.get("S2E_PLAYWRIGHT_WS", ""),
                    help="Endpoint Playwright remoto CT114 (default: env S2E_PLAYWRIGHT_WS)")
    ap.add_argument("--no-cdp", action="store_true",
                    help="Desactiva captura CDP de CSS.getMatchedStylesForNode")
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

    base_w = vps[0][0]
    result = {
        "url": args.url,
        "baseline": base_w,
        "viewports": [f"{w}x{h}" for w, h in vps],
        "by_scoped": {},
        "by_signature": {},
        "by_class": {},
        "by_tag": {},
        "media": {},
        "cdp": {"fluid_tokens": 0, "hover_rules": 0, "pseudo_elements": 0},
        "conflicts": 0,
    }
    conflicts = [0]

    with sync_playwright() as p:
        try:
            browser, is_remote = _open_browser(p, args.url, args.ws, args.channel)
        except Exception as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1

        base_scoped = base_sig = base_class = base_tag = None
        for w, h in vps:
            ctx = browser.new_context(viewport={"width": w, "height": h}, ignore_https_errors=True)
            page = ctx.new_page()
            try:
                page.goto(args.url, wait_until="networkidle", timeout=120000)
                page.wait_for_timeout(args.wait_ms)
                rows = page.evaluate(PROBE_JS, {
                    "tags": sorted(TAGS),
                    "props": PROPS,
                    "landmarks": LANDMARKS,
                })
                if w == base_w and not args.no_cdp:
                    result["cdp"] = _extract_cdp_styles(ctx, page, rows)
            finally:
                ctx.close()

            scoped, sig, cls, tag = collect(rows, conflicts)
            if w == base_w:
                base_scoped, base_sig, base_class, base_tag = scoped, sig, cls, tag
                result["by_scoped"] = scoped
                result["by_signature"] = sig
                result["by_class"] = cls
                result["by_tag"] = tag
            else:
                def _delta(curr_map, ref_map):
                    changed = {}
                    for key, st in curr_map.items():
                        base = (ref_map or {}).get(key, {})
                        diff = {
                            k: v for k, v in st.items()
                            if base.get(k) != v and k not in ("rect", "rawTokens", "hover", "focus", "pseudo")
                        }
                        if diff:
                            changed[key] = diff
                    return changed

                result["media"][str(w)] = {
                    "by_scoped": _delta(scoped, base_scoped),
                    "by_signature": _delta(sig, base_sig),
                    "by_class": _delta(cls, base_class),
                    "by_tag": _delta(tag, base_tag),
                }
        browser.close()

    result["conflicts"] = conflicts[0]
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    sizes = {f"{w}": len((result["media"].get(str(w)) or {}).get("by_scoped", {}))
             for w, _ in vps[1:]}
    summary = {
        "out": args.out,
        "scoped": len(result["by_scoped"]),
        "signatures": len(result["by_signature"]),
        "classes": len(result["by_class"]),
        "cdp": result["cdp"],
        "media_changed": sizes,
        "conflicts": result["conflicts"],
        "runner": "remote_ws" if (args.ws and not args.url.lower().startswith("file://")) else "local",
    }
    print(json.dumps(summary, ensure_ascii=False) if args.json else
          f"[E1c] {summary['scoped']} contextos · {summary['signatures']} firmas · "
          f"{summary['classes']} clases · cdp={summary['cdp']} · "
          f"conflictos={summary['conflicts']} → {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
