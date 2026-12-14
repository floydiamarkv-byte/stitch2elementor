#!/usr/bin/env python3
"""
extract_ir.py — stitch2elementor v32 · Etapa E1 (EXTRACT + Modo E-Fiel)

Convierte un HTML (salida de Google Stitch o HTML editado del cliente) en una
Representación Intermedia (IR) JSON, determinista y legible por máquina.

El LLM NUNCA interpreta el HTML directamente para generar JSON Elementor: consume este IR.

Uso:
    python3 pipeline/extract_ir.py <input.html> [-o ir.json] [--pretty] [--computed ir/computed.json]

Stdlib-only (html.parser). Sin dependencias externas.
Exit codes: 0 OK · 1 error de entrada · 2 HTML sin contenido útil
"""

import argparse
import html as html_lib
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

# Subárboles cuyo contenido se ignora por completo (no aportan al layout)
SKIP_SUBTREE = {"script", "style", "noscript", "template"}
HEADING_TAGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
SECTION_TAGS = {"header", "footer", "section", "main", "nav"}
LIST_TAGS = {"ul", "ol"}
VOID_TAGS = {"img", "br", "hr", "input", "source", "meta", "link", "area",
             "base", "col", "embed", "track", "wbr"}
INLINE_TAGS = {"strong", "em", "b", "i", "u", "small", "span", "a", "code", "mark", "br"}
# Contenedores transparentes: se atraviesan para cosechar hijos tipificados
TRANSPARENT = {"div", "span", "article", "figure", "picture", "body", "html",
               "strong", "em", "b", "i", "u", "small"}
LANDMARK_SCOPES = {"header", "footer", "nav", "section", "main", "article", "aside"}

# Ruido que nunca debe entrar al IR: banners de consentimiento/cookies y avisos
# legales flotantes (Complianz & cia). Se comparan solo atributos, nunca texto.
NOISE_RE = re.compile(
    r"(cmplz|cookiebanner|cookie-consent|complianz|gdpr|cookie-notice|consent-banner)",
    re.IGNORECASE)


def _is_noise(tag, attrs_d):
    hay = " ".join(str(attrs_d.get(k, "")) for k in ("class", "id", "data-name"))
    return bool(NOISE_RE.search(hay))


def _has_motion_class(node):
    raw_cls = str(node.attrs.get("class", ""))
    if "elementor-motion-effects-layer" in raw_cls or "elementor-motion-effects-container" in raw_cls:
        return True
    return any(
        "elementor-motion-effects" in str(ch.attrs.get("class", ""))
        for ch in node.children
    )


class IRNode:
    """Nodo del árbol intermedio con preservación de orden inline (S2E-01)."""
    __slots__ = ("tag", "classes", "attrs", "children", "text_parts", "items")

    def __init__(self, tag, attrs):
        self.tag = tag
        self.attrs = dict(attrs)
        raw = self.attrs.get("class", "").split()
        # Quita clases de animación/estado (Elementor oculta con elementor-invisible)
        self.classes = [c for c in raw if not re.match(
            r"^(elementor-(invisible|animated|motion-effects)|e-lazyloaded)",
            c, re.IGNORECASE)]
        self.children = []
        self.text_parts = []
        self.items = []  # lista ordenada de ("text", str) y ("node", IRNode)

    def text(self):
        return self.full_text()

    def full_text(self):
        parts = []
        for kind, val in self.items:
            if kind == "text":
                parts.append(val)
            elif kind == "node":
                if val.tag == "br":
                    parts.append(" ")
                elif val.tag not in SKIP_SUBTREE and val.tag != "svg":
                    sub = val.full_text()
                    if sub:
                        parts.append(sub)
        return re.sub(r"\s+", " ", " ".join(parts)).strip()

    def rich_inline_html(self):
        """Reconstruye HTML inline seguro para text-editor (<p>, <blockquote>, <li>).

        Devuelve (html_str, has_markup). Si no hay etiquetas inline reales, has_markup=False.
        """
        chunks = []
        has_markup = False

        def render(n):
            nonlocal has_markup
            out = []
            for kind, val in n.items:
                if kind == "text":
                    out.append(html_lib.escape(val, quote=False))
                elif kind == "node":
                    t = val.tag
                    if t == "br":
                        has_markup = True
                        out.append("<br>")
                    elif t in ("strong", "em", "b", "i", "u", "small", "code", "mark"):
                        inner = render(val).strip()
                        if inner:
                            has_markup = True
                            out.append(f"<{t}>{inner}</{t}>")
                    elif t == "span":
                        inner = render(val).strip()
                        if inner:
                            cls_attr = f' class="{html_lib.escape(" ".join(val.classes), quote=True)}"' if val.classes else ""
                            st_raw = str(val.attrs.get("style", "")).strip()
                            # Solo permitir color/font-weight inline seguros en spans
                            safe_st = ""
                            if st_raw and re.fullmatch(r"[A-Za-z0-9#(),.%:\-\s;]+", st_raw):
                                safe_st = f' style="{html_lib.escape(st_raw, quote=True)}"'
                            if cls_attr or safe_st:
                                has_markup = True
                                out.append(f"<span{cls_attr}{safe_st}>{inner}</span>")
                            else:
                                out.append(inner)
                    elif t == "a":
                        inner = render(val).strip()
                        href = str(val.attrs.get("href", "")).strip()
                        if inner:
                            has_markup = True
                            esc_href = html_lib.escape(href, quote=True)
                            is_ext = bool(re.match(r"^(https?://|//|wa\.me/)", href, re.IGNORECASE))
                            ext_attr = ' target="_blank" rel="noopener noreferrer"' if is_ext else ""
                            cls_attr = f' class="{html_lib.escape(" ".join(val.classes), quote=True)}"' if val.classes else ""
                            out.append(f'<a href="{esc_href}"{cls_attr}{ext_attr}>{inner}</a>')
                    else:
                        inner = render(val).strip()
                        if inner:
                            out.append(inner)
            return re.sub(r"[ \t]+", " ", " ".join(p for p in out if p)).strip()

        rendered = render(self)
        return rendered, has_markup


class IRParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = IRNode("document", [])
        self.stack = [self.root]
        self.skip_depth = 0
        self.noise_tag = None
        self.noise_depth = 0
        self.title = ""
        self.meta_description = ""
        self._in_title = False
        self.warnings = []

    @property
    def current(self):
        return self.stack[-1]

    def handle_starttag(self, tag, attrs):
        attrs_d = dict(attrs)
        if self.noise_depth:
            if tag == self.noise_tag:
                self.noise_depth += 1
            return
        if self.skip_depth:
            if tag in SKIP_SUBTREE:
                self.skip_depth += 1
            return
        if tag in SKIP_SUBTREE:
            self.skip_depth = 1
            return
        if tag not in ("html", "body") and _is_noise(tag, attrs_d):
            if tag in VOID_TAGS:
                return
            self.noise_tag = tag
            self.noise_depth = 1
            return
        if tag == "title":
            self._in_title = True
            return
        if tag == "meta":
            if attrs_d.get("name", "").lower() == "description":
                self.meta_description = attrs_d.get("content", "").strip()
            return
        if tag == "svg":
            self.skip_depth = 1
            node = IRNode(tag, attrs)
            self.current.children.append(node)
            self.current.items.append(("node", node))
            return

        node = IRNode(tag, attrs)
        self.current.children.append(node)
        self.current.items.append(("node", node))
        if tag not in VOID_TAGS:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        if self.skip_depth or self.noise_depth or tag in SKIP_SUBTREE:
            return
        if _is_noise(tag, dict(attrs)):
            return
        if tag == "meta":
            a = dict(attrs)
            if a.get("name", "").lower() == "description":
                self.meta_description = a.get("content", "").strip()
            return
        node = IRNode(tag, attrs)
        self.current.children.append(node)
        self.current.items.append(("node", node))

    def handle_endtag(self, tag):
        if self.noise_depth:
            if tag == self.noise_tag:
                self.noise_depth -= 1
                if self.noise_depth == 0:
                    self.noise_tag = None
            return
        if tag in SKIP_SUBTREE or tag == "svg":
            self.skip_depth = max(0, self.skip_depth - 1)
            return
        if tag == "title":
            self._in_title = False
            return
        if self.skip_depth:
            return
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        if self._in_title:
            self.title += data.strip()
            return
        if self.skip_depth or self.noise_depth:
            return
        text = data.strip()
        if text:
            self.current.text_parts.append(text)
            self.current.items.append(("text", text))


def node_to_child(node):
    """Convierte un IRNode en un hijo tipificado del IR, o None."""
    t = node.tag
    if t == "div":
        bg = _bg_image(node)
        if bg and ("elementor-bg" in node.classes or node.attrs.get("role") == "img"):
            return {"type": "image", "src": bg,
                    "alt": node.attrs.get("aria-label", ""),
                    "classes": node.classes}
        return None
    if t in HEADING_TAGS:
        text = node.full_text()
        if not text:
            return None
        res = {"type": "heading", "level": int(t[1]), "text": text}
        if node.classes:
            res["classes"] = node.classes
        return res
    if t == "p":
        text = node.full_text()
        if not text:
            return None
        html_str, has_markup = node.rich_inline_html()
        res = {"type": "paragraph", "text": text}
        if has_markup:
            res["html"] = html_str
        if node.classes:
            res["classes"] = node.classes
        return res
    if t == "hr":
        return {"type": "divider", "classes": node.classes}
    if t == "blockquote":
        text = node.full_text()
        if not text:
            return None
        html_str, has_markup = node.rich_inline_html()
        res = {"type": "quote", "text": text, "classes": node.classes}
        if has_markup:
            res["html"] = html_str
        return res
    if t == "img":
        src = (node.attrs.get("data-src") or node.attrs.get("data-lazy-src")
               or node.attrs.get("data-original") or node.attrs.get("src") or "")
        if (not src or src.startswith("data:image/gif")) and node.attrs.get("srcset"):
            parts = [p.strip().split(" ")[0] for p in str(node.attrs["srcset"]).split(",") if p.strip()]
            if parts:
                src = parts[-1]
        return {"type": "image",
                "src": src,
                "alt": node.attrs.get("alt", ""),
                "classes": node.classes}
    if t == "a":
        text = node.full_text()
        href = node.attrs.get("href", "")
        is_button = any(re.search(r"btn|button|cta", c, re.IGNORECASE)
                        for c in node.classes)
        # Si es <a><img></a> sin texto, dejar que build_child_tree atraviese para extraer la imagen
        has_img = any(c.tag == "img" for c in node.children)
        if not text and has_img and not is_button:
            return None
        if not (text or is_button):
            return None
        is_external = bool(re.match(r"^(https?://|//|wa\.me/|mailto:|tel:)", href, re.IGNORECASE))
        return {"type": "button" if is_button else "link",
                "href": href,
                "text": text,
                "is_external": is_external,
                "classes": node.classes}
    if t in LIST_TAGS:
        items = []
        for c in node.children:
            if c.tag == "li" and c.full_text():
                h_str, has_m = c.rich_inline_html()
                items.append(h_str if has_m else c.full_text())
        return {"type": "list", "ordered": t == "ol", "items": items} if items else None
    if t == "button":
        text = node.full_text()
        return {"type": "button", "href": "", "text": text,
                "is_external": False,
                "classes": node.classes} if text else None
    return None


def flatten_children(node, out):
    """Atraviesa contenedores transparentes y extrae hijos tipificados."""
    for child in node.children:
        typed = node_to_child(child)
        if typed:
            out.append(typed)
        elif child.tag in TRANSPARENT:
            flatten_children(child, out)


# ---------------------------------------------------------------------------
# Grupos de layout (preservan filas, grids y tarjetas)
# ---------------------------------------------------------------------------

GROUP_TAGS = {"article", "nav", "aside"}


def _count_typed(node):
    n = 0
    for c in node.children:
        if node_to_child(c):
            n += 1
        elif c.tag in TRANSPARENT or c.tag in GROUP_TAGS or c.tag == "a":
            n += _count_typed(c)
    return n


def is_group_node(node):
    if "e-con-inner" in node.classes:
        return False
    if _has_motion_class(node) and not _count_typed(node):
        return False
    if node.tag in GROUP_TAGS:
        return _count_typed(node) > 0
    if node.tag == "div":
        return bool(node.classes) and _count_typed(node) > 0
    return False


def detect_role(node):
    cls = " ".join(node.classes).lower()
    tag = node.tag
    if tag == "nav" or re.search(r"\b(nav|menu|toolbar)\b", cls):
        return "nav"
    if re.search(r"\bcard\b", cls):
        return "card"
    if "cta" in cls:
        return "cta"
    if "hero" in cls and not re.search(r"(copy|media|actions)", cls):
        return "hero"
    return None


def detect_layout(node, groups, sigs):
    """row | column | grid sin parsear CSS externo."""
    style = str(node.attrs.get("style", "")).lower()
    cls = " ".join(node.classes).lower()
    if re.search(r"display\s*:\s*grid", style):
        m = re.search(r"grid-template-columns\s*:\s*repeat\(\s*(\d+)", style)
        return "grid", (int(m.group(1)) if m else None)
    if re.search(r"display\s*:\s*flex", style):
        if re.search(r"flex-direction\s*:\s*column", style):
            return "column", None
        return "row", None
    m = re.search(r"cols-(\d+)", cls)
    if re.search(r"\b(grid|bento|cards|cols-\d)", cls):
        return "grid", (int(m.group(1)) if m else None)
    if node.tag == "nav" or re.search(r"\b(row|actions|buttons|nav|menu|toolbar)\b", cls):
        return "row", None
    if re.search(r"\b(col|stack|copy|media|card|cta)\b", cls):
        return "column", None
    if groups and len(groups) >= 3 and len(set(sigs)) == 1:
        return "grid", min(len(groups), 4)
    if groups and len(groups) == 2:
        return "row", None
    return "column", None


def _bg_image(node):
    """URL de background-image inline."""
    style = str(node.attrs.get("style", ""))
    m = re.search(r"background-image\s*:\s*url\((['\"]?)(.*?)\1\)", style, re.IGNORECASE)
    return m.group(2).strip() if m else ""


# Layout real por data-id, leído del CSS generado de Elementor (post-<ID>.css).
CSS_LAYOUT = {}


def load_elementor_css(path):
    """Indexa .elementor-element-<id>{--display;--flex-direction;grid;background}."""
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return 0
    css = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", css):
        sel, body = m.group(1), m.group(2)
        ids = re.findall(r"\.elementor-element-([a-f0-9]{6,8})", sel)
        if not ids:
            continue
        is_motion_sel = "elementor-motion-effects-layer" in sel
        d = {}
        disp = re.search(r"--display\s*:\s*([a-z]+)", body)
        direction = re.search(r"--flex-direction\s*:\s*(row|column)", body)
        grid = re.search(r"--e-con-grid-template-columns\s*:\s*repeat\(\s*(\d+)", body)
        bg = re.search(r"background-image\s*:\s*url\((['\"]?)(.*?)\1\)", body)
        al = re.search(r"text-align\s*:\s*(center|right|left|start|end)", body)
        if disp:
            d["display"] = disp.group(1)
        if direction:
            d["direction"] = direction.group(1)
        if grid:
            d["cols"] = int(grid.group(1))
        if bg and len(set(ids)) == 1 and not is_motion_sel:
            # L1 §19: nunca sintetizar background_image desde .elementor-motion-effects-layer
            d["bg"] = bg.group(2).strip()
        if is_motion_sel:
            d["has_motion_layer"] = True
        if al:
            v = al.group(1)
            d["align"] = {"center": "center", "right": "right", "end": "right",
                          "left": "left", "start": "left"}[v]
        if d:
            for eid in ids:
                cur = CSS_LAYOUT.setdefault(eid, {})
                for k, v in d.items():
                    cur.setdefault(k, v)
    return len(CSS_LAYOUT)


# ---------------------------------------------------------------------------
# Modo E-Fiel: estilo computado + reglas CDP (probe_computed.py v32)
# Precedencia: by_scoped (ancestro>nodo) > by_signature > by_class > by_tag seguro.
# ---------------------------------------------------------------------------

COMPUTED = {"by_scoped": {}, "by_signature": {}, "by_class": {}, "by_tag": {}, "media": {}}
SAFE_TAG_FALLBACK_KEYS = {"fontSize", "fontWeight", "lineHeight", "letterSpacing", "color", "fontFamily"}


def load_computed(path):
    global COMPUTED
    try:
        COMPUTED = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    return len(COMPUTED.get("by_scoped") or COMPUTED.get("by_signature") or {})


def _responsive_widths():
    """Resuelve dinámicamente el menor ancho móvil (<=480) y tablet (481..1024) en COMPUTED['media']."""
    widths = []
    for k in (COMPUTED.get("media") or {}).keys():
        try:
            widths.append(int(k))
        except ValueError:
            pass
    mob = min([w for w in widths if w <= 480], default=None)
    tab = min([w for w in widths if 480 < w <= 1024], default=None)
    return mob, tab


def _ancestor_scope_key(ancestors):
    for anc in reversed(ancestors or ()):
        if anc.tag in ("document", "html", "body"):
            continue
        cls = sorted(set(anc.classes))
        if cls or anc.tag in LANDMARK_SCOPES:
            return f"{anc.tag}.{'.'.join(cls)}" if cls else anc.tag
    return ""


def computed_for(node, width=None, ancestors=()):
    cls = sorted(set(node.classes))
    tree = COMPUTED if width is None else ((COMPUTED.get("media") or {}).get(str(width)) or {})
    if not tree:
        return None
    leaf_key = f"{node.tag}|{' '.join(cls)}" if cls else node.tag
    anc_key = _ancestor_scope_key(ancestors)
    scoped_key = f"{anc_key}>{leaf_key}" if anc_key else leaf_key

    # 1) Búsqueda contextualizada con ancestro (evita contaminación entre secciones/componentes, S2E-03)
    by_scoped = tree.get("by_scoped") or {}
    if scoped_key in by_scoped:
        return by_scoped[scoped_key]
    if leaf_key in by_scoped:
        return by_scoped[leaf_key]
    if cls:
        css_like = f"{node.tag}.{'.'.join(cls)}"
        if css_like in by_scoped:
            return by_scoped[css_like]

    # 2) Firma exacta tag|clases
    if cls:
        d = (tree.get("by_signature") or {}).get(leaf_key)
        if d:
            return d

    # 3) Fusión por clases individuales
    merged = {}
    for c in cls:
        for k, v in ((tree.get("by_class") or {}).get(c) or {}).items():
            merged.setdefault(k, v)
    if merged:
        return merged

    # 4) Fallback by_tag: SOLO tipografía segura (nunca objectFit/backgroundColor/padding)
    raw_tag = (tree.get("by_tag") or {}).get(node.tag)
    if raw_tag and node.tag in (HEADING_TAGS | {"p", "blockquote"}):
        return {k: v for k, v in raw_tag.items() if k in SAFE_TAG_FALLBACK_KEYS}
    return None


def _grid_cols(value):
    v = str(value or "").strip()
    if not v or v == "none":
        return 0
    m = re.match(r"repeat\(\s*(\d+)\s*,", v)
    if m:
        return int(m.group(1))
    depth, count, token = 0, 0, False
    for ch in v:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        elif ch.isspace() and depth == 0:
            if token:
                count += 1
                token = False
            continue
        token = True
    return count + (1 if token else 0)


def _px(value):
    m = re.match(r"(-?\d+(?:\.\d+)?)px$", str(value or "").strip())
    if not m:
        return None
    val = round(float(m.group(1)), 2)
    return int(val) if val.is_integer() else val


def _extract_padding(info):
    """Extrae padding de 4 lados preservando lados con 0px cuando al menos un lado es > 0 (S2E-02)."""
    pad = {}
    for side in ("top", "right", "bottom", "left"):
        v = _px(info.get(f"padding{side.capitalize()}"))
        if v is not None:
            pad[side] = v
    if len(pad) == 4 and any(v > 0 for v in pad.values()):
        return pad
    return None


def _extract_border(info):
    bw = _px(info.get("borderTopWidth"))
    bs = str(info.get("borderTopStyle") or "").strip().lower()
    bc = str(info.get("borderTopColor") or "").strip()
    if bw and bw > 0 and bs not in ("", "none", "hidden") and bc:
        return {"width": bw, "style": bs if bs in ("solid", "dashed", "dotted", "double") else "solid", "color": bc}
    return None


def _norm_align(val):
    v = str(val or "").strip().lower()
    if v in ("center", "right", "justify"):
        return v
    if v == "end":
        return "right"
    return None


def _layout_from_computed(info):
    if not info:
        return None, None
    disp = str(info.get("display", "")).lower()
    if disp == "grid":
        return "grid", _grid_cols(info.get("gridTemplateColumns"))
    if disp in ("flex", "inline-flex"):
        direction = str(info.get("flexDirection", "row")).lower()
        return ("column" if direction.startswith("column") else "row"), None
    if disp in ("block", "inline-block"):
        return "column", None
    return None, None


def _apply_style(node, target, ancestors=(), inherited_align=None):
    info = computed_for(node, None, ancestors)
    mob_w, tab_w = _responsive_widths()
    mob_info = computed_for(node, mob_w, ancestors) if mob_w else None
    tab_info = computed_for(node, tab_w, ancestors) if tab_w else None

    if inherited_align and target.get("type") in ("heading", "paragraph", "button") and not target.get("align"):
        target["align"] = inherited_align

    if not info:
        return

    al = _norm_align(info.get("textAlign"))
    if al and target.get("type") in ("heading", "paragraph", "button"):
        target["align"] = al

    raw_tokens = info.get("rawTokens") or {}

    if target.get("type") in ("heading", "paragraph", "link", "button", "quote"):
        style = {}
        fs, lh = _px(info.get("fontSize")), _px(info.get("lineHeight"))
        if fs:
            style["font_size"] = fs
        raw_fs = str(raw_tokens.get("font-size") or "").strip()
        if raw_fs and raw_fs.lower().startswith("clamp("):
            style["font_size_raw"] = raw_fs
        if lh and fs:
            style["line_height"] = round(lh / fs, 3)
        fw = str(info.get("fontWeight", "")).strip()
        if fw.isdigit():
            style["font_weight"] = fw
        ls = _px(info.get("letterSpacing"))
        if ls is not None:
            style["letter_spacing"] = ls
        color = str(info.get("color", "")).strip()
        if color and color not in ("", "rgb(0, 0, 0)"):
            style["color"] = color
        raw_color = str(raw_tokens.get("color") or "").strip()
        if raw_color.startswith("var(--"):
            style["color_token"] = raw_color

        # Responsive font sizes en widgets hoja (S2E-04)
        if tab_info:
            tfs = _px(tab_info.get("fontSize"))
            if tfs and tfs != fs:
                target["font_size_tablet"] = tfs
        if mob_info:
            mfs = _px(mob_info.get("fontSize"))
            if mfs and mfs != fs:
                target["font_size_mobile"] = mfs

        # Estilos de caja e interacción para botones (S2E-07)
        if target.get("type") == "button":
            bgc = str(info.get("backgroundColor") or "").strip()
            if bgc:
                style["background_color"] = bgc
            raw_bg = str(raw_tokens.get("background-color") or raw_tokens.get("background") or "").strip()
            if raw_bg.startswith("var(--"):
                style["background_token"] = raw_bg
            br = _px(info.get("borderRadius"))
            if br:
                style["border_radius"] = br
            pad = _extract_padding(info)
            if pad:
                style["padding"] = pad
            bdr = _extract_border(info)
            if bdr:
                style["border"] = bdr
            hover = info.get("hover") or {}
            if hover:
                h_clean = {}
                if hover.get("background-color"):
                    h_clean["background_color"] = hover["background-color"]
                elif hover.get("background") and not hover["background"].startswith("url"):
                    h_clean["background_color"] = hover["background"]
                if hover.get("color"):
                    h_clean["color"] = hover["color"]
                if hover.get("border-color"):
                    h_clean["border_color"] = hover["border-color"]
                if h_clean:
                    style["hover"] = h_clean

        if style:
            target["style"] = {**(target.get("style") or {}), **style}

    if target.get("type") == "image":
        if info.get("objectFit") not in (None, "", "fill"):
            target["object_fit"] = info["objectFit"]
        br = _px(info.get("borderRadius"))
        if br:
            target["border_radius"] = br


def _apply_container_computed(node, obj, ancestors=()):
    info = computed_for(node, None, ancestors)
    has_motion = _has_motion_class(node) or bool((info or {}).get("hasMotionLayer"))
    if has_motion:
        obj["has_motion_layer"] = True

    if not info:
        return

    layout, cols = _layout_from_computed(info)
    if layout:
        obj["layout"] = layout
        if layout == "grid":
            obj["cols"] = cols or obj.get("cols") or 2

    gap = _px(info.get("rowGap")) or _px(info.get("columnGap")) or _px(info.get("gap"))
    if gap:
        obj["gap"] = gap

    pad = _extract_padding(info)
    if pad:
        obj["padding"] = pad

    # Alineación Flexbox real (S2E-07)
    jc = str(info.get("justifyContent") or "").strip().lower()
    if jc in ("space-between", "center", "flex-end", "space-around", "space-evenly", "flex-start"):
        if jc != "flex-start":
            obj["justify_content"] = jc
    ai = str(info.get("alignItems") or "").strip().lower()
    if ai in ("center", "flex-start", "flex-end", "stretch", "baseline"):
        obj["align_items"] = ai

    al = _norm_align(info.get("textAlign"))
    if al:
        obj["text_align"] = al

    # Caja visual del contenedor: fondo sólido, borde, radio, sombra y pseudo-elementos
    bgc = str(info.get("backgroundColor") or "").strip()
    if bgc and not has_motion:
        obj["background_color"] = bgc
    br = _px(info.get("borderRadius"))
    if br:
        obj["border_radius"] = br
    bdr = _extract_border(info)
    if bdr:
        obj["border"] = bdr
    bsh = str(info.get("boxShadow") or "").strip()
    if bsh and bsh != "none":
        obj["box_shadow"] = bsh

    bg = str(info.get("backgroundImage", "")).strip()
    if bg and bg != "none" and not obj.get("background_image") and not has_motion:
        m = re.search(r"url\(([\"']?)(.*?)\1\)", bg)
        if m:
            obj["background_image"] = m.group(2)

    if info.get("pseudo"):
        obj["pseudo"] = info["pseudo"]

    rect = info.get("rect")
    if isinstance(rect, list) and len(rect) == 4 and rect[2] > 0:
        obj["_rect_w"] = rect[2]

    # Responsive móvil dinámico (375px / 390px, S2E-04)
    mob_w, _ = _responsive_widths()
    mob = computed_for(node, mob_w, ancestors) if mob_w else None
    if mob:
        mlayout, _ = _layout_from_computed(mob)
        if mlayout and mlayout != obj.get("layout"):
            obj["layout_mobile"] = mlayout
        mpad = _extract_padding(mob)
        if mpad and mpad != pad:
            obj["padding_mobile"] = mpad


def _assign_row_column_widths(container_obj):
    """Asigna width_pct proporcional (p.ej. 50/50) a hijos group de una fila flex (Gotcha #22 / S2E-07)."""
    if container_obj.get("layout") != "row":
        return
    kids = container_obj.get("children") or []
    if not (2 <= len(kids) <= 4) or not all(k.get("type") == "group" for k in kids):
        return
    # Si hay role nav, no forzar anchos porcentuales fijos
    if container_obj.get("role") == "nav" or any(k.get("role") == "nav" for k in kids):
        return
    widths = [k.get("_rect_w") for k in kids]
    if all(isinstance(w, (int, float)) and w > 0 for w in widths):
        total = sum(widths)
        if total > 0:
            for k, w in zip(kids, widths):
                k["width_pct"] = round(100.0 * w / total, 2)
    else:
        eq = round(100.0 / len(kids), 2)
        for k in kids:
            k["width_pct"] = eq


def _strip_internal_rect(nodes):
    for n in nodes:
        if isinstance(n, dict):
            n.pop("_rect_w", None)
            if "children" in n and isinstance(n["children"], list):
                _strip_internal_rect(n["children"])


def build_child_tree(node, align=None, ancestors=()):
    """Hijos tipificados + grupos recursivos (preserva layout y contexto de ancestros)."""
    out = []
    last_img = None
    info_css = CSS_LAYOUT.get(str(node.attrs.get("data-id", "")), {})
    if info_css.get("align"):
        align = info_css["align"]
    comp_self = computed_for(node, None, ancestors)
    if comp_self:
        cal = _norm_align(comp_self.get("textAlign"))
        if cal:
            align = cal

    next_anc = tuple(ancestors) + (node,)

    for child in node.children:
        typed = node_to_child(child)
        if typed:
            _apply_style(child, typed, ancestors=next_anc, inherited_align=align)
            if typed.get("type") == "image":
                if typed.get("src") and typed.get("src") == last_img:
                    continue
                last_img = typed.get("src")
            if align and typed.get("type") in ("heading", "paragraph", "button") and not typed.get("align"):
                typed["align"] = align
            out.append(typed)
            continue
        if is_group_node(child):
            kids = build_child_tree(child, align, ancestors=next_anc)
            if not kids:
                continue
            if len(kids) == 1 and kids[0].get("type") == "group" and not child.classes:
                out.append(kids[0])
                continue
            groups = [k for k in kids if k.get("type") == "group"]
            sigs = [tuple(x.get("type") for x in g.get("children", [])) for g in groups]
            layout, cols = detect_layout(child, groups, sigs)
            info = CSS_LAYOUT.get(str(child.attrs.get("data-id", "")), {})
            if info:
                if info.get("display") == "grid":
                    layout = "grid"
                    cols = info.get("cols") or cols
                elif info.get("direction"):
                    layout = info["direction"]
            if layout == "grid" and CSS_LAYOUT and not info.get("display") == "grid":
                explicit = any("grid" in str(c).lower() for c in child.classes)
                if not explicit:
                    layout = "row" if len(groups) >= 2 else "column"
            g = {"type": "group", "tag": child.tag,
                 "classes": child.classes, "layout": layout, "children": kids}
            if info.get("has_motion_layer"):
                g["has_motion_layer"] = True
            _apply_container_computed(child, g, ancestors=next_anc)
            layout = g.get("layout", layout)
            if layout == "grid":
                g["cols"] = g.get("cols") or cols or max(2, min(len(groups) or len(kids), 4))
            role = detect_role(child)
            if role:
                g["role"] = role
            if not g.get("has_motion_layer"):
                bg = _bg_image(child) or info.get("bg")
                if bg:
                    g["background_image"] = bg
            _assign_row_column_widths(g)
            out.append(g)
        elif child.tag in TRANSPARENT or child.tag == "a":
            out.extend(build_child_tree(child, align, ancestors=next_anc))
    return out


def count_leaves(nodes):
    n = 0
    for x in nodes:
        if x.get("type") == "group":
            n += count_leaves(x.get("children", []))
        else:
            n += 1
    return n


def dedupe_media(nodes, seen=None):
    """Elimina imágenes repetidas y miniaturas WP (-WxH.) dentro de una sección."""
    if seen is None:
        seen = set()
    out = []
    for x in nodes:
        if x.get("type") == "group":
            x["children"] = dedupe_media(x.get("children", []), seen)
            out.append(x)
            continue
        if x.get("type") == "image":
            src = str(x.get("src", ""))
            base = src.rsplit("/", 1)[-1]
            if re.search(r"-\d{2,4}x\d{2,4}\.(png|jpe?g|webp)$", base, re.IGNORECASE):
                continue
            if src in seen:
                continue
            seen.add(src)
        out.append(x)
    return out


def build_sections(parser):
    """Agrupa el árbol en secciones semánticas header/section/footer."""
    sections = []

    def find_scope(n, anc=()):
        if str(n.attrs.get("data-elementor-type", "")).lower() in ("wp-page", "wp-post"):
            return n, anc
        for c in n.children:
            r = find_scope(c, anc + (n,))
            if r[0] is not None:
                return r
        return None, ()

    scope, scope_anc = find_scope(parser.root)
    if scope is not None:
        children = dedupe_media(build_child_tree(scope, ancestors=scope_anc))
        if children:
            groups = [k for k in children if k.get("type") == "group"]
            sigs = [tuple(x.get("type") for x in g.get("children", [])) for g in groups]
            layout, cols = detect_layout(scope, groups, sigs)
            info = CSS_LAYOUT.get(str(scope.attrs.get("data-id", "")), {})
            if info:
                if info.get("display") == "grid":
                    layout = "grid"
                    cols = info.get("cols") or cols
                elif info.get("direction"):
                    layout = info["direction"]
            sec = {"kind": "section", "classes": scope.classes or ["auto-body"],
                   "children": children}
            if info.get("has_motion_layer"):
                sec["has_motion_layer"] = True
            _apply_container_computed(scope, sec, ancestors=scope_anc)
            layout = sec.get("layout", layout)
            if layout:
                sec["layout"] = layout
            if layout == "grid":
                sec["cols"] = sec.get("cols") or cols or max(2, min(len(groups) or len(children), 4))
            if not sec.get("has_motion_layer"):
                bg = _bg_image(scope) or info.get("bg")
                if bg:
                    sec["background_image"] = bg
            _assign_row_column_widths(sec)
            _strip_internal_rect([sec])
            return [sec]

    def section_kind(node):
        if node.tag == "header":
            return "header"
        if node.tag == "footer":
            return "footer"
        return "section"

    def harvest(node, ancestors=()):
        if node.tag in SECTION_TAGS:
            children = build_child_tree(node, ancestors=ancestors)
            for sub in node.children:
                if sub.tag in SECTION_TAGS and sub.tag != "nav":
                    harvest(sub, ancestors + (node,))
            if children:
                groups = [k for k in children if k.get("type") == "group"]
                sigs = [tuple(x.get("type") for x in g.get("children", [])) for g in groups]
                layout, cols = detect_layout(node, groups, sigs)
                children = dedupe_media(children)
                sec = {"kind": section_kind(node),
                       "classes": node.classes,
                       "children": children}
                _apply_container_computed(node, sec, ancestors=ancestors)
                layout = sec.get("layout", layout)
                if layout:
                    sec["layout"] = layout
                if layout == "grid":
                    sec["cols"] = sec.get("cols") or cols or max(2, min(len(groups) or len(children), 4))
                role = detect_role(node)
                if role:
                    sec["role"] = role
                _assign_row_column_widths(sec)
                _strip_internal_rect([sec])
                sections.append(sec)
            return
        for child in node.children:
            harvest(child, ancestors + (node,))

    harvest(parser.root)

    if not sections:
        children = build_child_tree(parser.root)
        if children:
            _strip_internal_rect(children)
            sections.append({"kind": "section", "classes": ["auto-body"],
                             "children": children})
            parser.warnings.append(
                "HTML sin landmarks semánticos; se generó sección sintética")
    elif not any(s.get("kind") == "section" for s in sections):
        children = []
        for child in parser.root.children:
            if child.tag in ("header", "footer"):
                continue
            children.extend(build_child_tree(child, ancestors=(parser.root,)))
        if children:
            _strip_internal_rect(children)
            sections.insert(0, {"kind": "section", "classes": ["auto-body"],
                               "children": children})
            parser.warnings.append(
                "Contenido sin <main>/<section> (Elementor); se generó sección auto-body")
    return sections


SCHEMA_PATH = Path(__file__).resolve().parent / "elementor_schema.json"


def resolve_elementor_target(cli_value=""):
    """Precedencia: --elementor-target explícito > elementor_schema.json.elementor_version > ''."""
    if cli_value:
        return str(cli_value).strip()
    try:
        data = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        version = str(data.get("elementor_version", "")).strip()
        if version:
            return version
    except (OSError, ValueError):
        pass
    return ""


def extract(html_path, elementor_target="", elementor_css="", computed_map=""):
    global CSS_LAYOUT, COMPUTED
    CSS_LAYOUT = {}
    COMPUTED = {"by_scoped": {}, "by_signature": {}, "by_class": {}, "by_tag": {}, "media": {}}

    path = Path(html_path)
    if not path.is_file():
        print(f"ERROR: no existe {html_path}", file=sys.stderr)
        sys.exit(1)
    if elementor_css:
        n = load_elementor_css(elementor_css)
        if n:
            print(f"[E1] layout Elementor desde CSS: {n} elementos", file=sys.stderr)
    if computed_map:
        n = load_computed(computed_map)
        if n:
            print(f"[E1c] estilo computado cargado: {n} contextos/firmas", file=sys.stderr)
    raw = path.read_text(encoding="utf-8", errors="replace")

    parser = IRParser()
    parser.feed(raw)
    parser.close()

    target = resolve_elementor_target(elementor_target)
    ir = {
        "source": path.name,
        "title": parser.title.strip(),
        "meta_description": parser.meta_description,
        "elementor_target": target,
        "sections": build_sections(parser),
        "warnings": parser.warnings,
    }
    if not target:
        parser.warnings.append(
            "elementor_target sin resolver (sin --elementor-target y sin elementor_schema.json); "
            "E2 abortará hasta que se declare la versión de Elementor del destino")
    if not ir["sections"]:
        print("ERROR: HTML sin contenido útil tras el parseo", file=sys.stderr)
        sys.exit(2)
    return ir


def main():
    ap = argparse.ArgumentParser(description="HTML Stitch → IR JSON (E1)")
    ap.add_argument("input", help="HTML de entrada")
    ap.add_argument("-o", "--output", help="Archivo IR de salida (default stdout)")
    ap.add_argument("--pretty", action="store_true", help="JSON indentado")
    ap.add_argument("--elementor-target", default="",
                    help="Versión mayor de Elementor del destino (ej. 4.4). "
                         "Default: elementor_schema.json#elementor_version del probe")
    ap.add_argument("--elementor-css", default="",
                    help="CSS generado de Elementor (post-<ID>.css) para leer layout real por data-id")
    ap.add_argument("--computed", default="",
                    help="Mapa de CSS computado + CDP (probe_computed.py) para fidelidad visual completa")
    args = ap.parse_args()

    ir = extract(args.input, args.elementor_target, args.elementor_css, args.computed)
    payload = json.dumps(ir, ensure_ascii=False,
                         indent=2 if args.pretty else None)
    if args.output:
        Path(args.output).write_text(payload + "\n", encoding="utf-8")
        n = sum(count_leaves(s["children"]) for s in ir["sections"])
        print(f"OK extract_ir: {len(ir['sections'])} secciones, "
              f"{n} elementos → {args.output}")
        for w in ir["warnings"]:
            print(f"  ⚠ {w}")
    else:
        print(payload)


if __name__ == "__main__":
    main()
