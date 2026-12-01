#!/usr/bin/env python3
"""
extract_ir.py — stitch2elementor v20 · Etapa E1 (EXTRACT)

Convierte un HTML (salida de Google Stitch o HTML editado del cliente) en una
Representación Intermedia (IR) JSON, determinista y legible por máquina.

El LLM NUNCA interpreta el HTML directamente: consume este IR.

Uso:
    python3 extract_ir.py <input.html> [-o ir.json] [--pretty]

Salida (ir.json):
    {
      "source": "homepage.html",
      "title": "...",
      "meta_description": "...",
      "sections": [ {"kind": "header|section|footer", "classes": [...],
                     "children": [ {"type": "heading", ...}, ... ] } ],
      "warnings": [...]
    }

Stdlib-only (html.parser). Sin dependencias externas.
Exit codes: 0 OK · 1 error de entrada · 2 HTML sin contenido útil
"""

import argparse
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
# Contenedores transparentes: se atraviesan para cosechar hijos tipificados
TRANSPARENT = {"div", "span", "article", "figure", "picture", "body", "html",
               "strong", "em", "b", "i", "u", "small"}

# Ruido que nunca debe entrar al IR: banners de consentimiento/cookies y avisos
# legales flotantes (Complianz & cia). Se comparan solo atributos, nunca texto.
NOISE_RE = re.compile(
    r"(cmplz|cookiebanner|cookie-consent|complianz|gdpr|cookie-notice|consent-banner)",
    re.IGNORECASE)


def _is_noise(tag, attrs_d):
    hay = " ".join(str(attrs_d.get(k, "")) for k in ("class", "id", "data-name"))
    return bool(NOISE_RE.search(hay))


class IRNode:
    """Nodo del árbol intermedio."""
    __slots__ = ("tag", "classes", "attrs", "children", "text_parts")

    def __init__(self, tag, attrs):
        self.tag = tag
        self.attrs = dict(attrs)
        raw = self.attrs.get("class", "").split()
        # Quita clases de animación/estado (Elementor oculta con elementor-invisible
        # hasta hacer scroll; en un rebuild dejaban huecos enormes en blanco).
        self.classes = [c for c in raw if not re.match(
            r"^(elementor-(invisible|animated|motion-effects)|e-lazyloaded)",
            c, re.IGNORECASE)]
        self.children = []
        self.text_parts = []

    def text(self):
        return re.sub(r"\s+", " ", " ".join(self.text_parts)).strip()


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
        # SVG: capturar <title> interno como texto y omitir el resto
        if tag == "svg":
            self.skip_depth = 1
            node = IRNode(tag, attrs)
            self.current.children.append(node)
            return

        node = IRNode(tag, attrs)
        self.current.children.append(node)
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
        self.current.children.append(IRNode(tag, attrs))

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
        # desapilar hasta el tag coincidente (tolerante a HTML mal cerrado)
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


def node_to_child(node):
    """Convierte un IRNode en un hijo tipificado del IR, o None."""
    t = node.tag
    # Elementor CTA/background: div con background-image y role="img" es una imagen.
    if t == "div":
        bg = _bg_image(node)
        if bg and ("elementor-bg" in node.classes or node.attrs.get("role") == "img"):
            return {"type": "image", "src": bg,
                    "alt": node.attrs.get("aria-label", ""),
                    "classes": node.classes}
        return None
    if t in HEADING_TAGS:
        text = node.text()
        return {"type": "heading", "level": int(t[1]), "text": text} if text else None
    if t == "p":
        text = node.text()
        return {"type": "paragraph", "text": text} if text else None
    if t == "hr":
        return {"type": "divider", "classes": node.classes}
    if t == "blockquote":
        text = node.text()
        return {"type": "quote", "text": text, "classes": node.classes} if text else None
    if t == "img":
        src = (node.attrs.get("data-src") or node.attrs.get("data-lazy-src")
               or node.attrs.get("data-original") or node.attrs.get("src") or "")
        if (not src or src.startswith("data:image/gif")) and node.attrs.get("srcset"):
            parts = [p.strip().split(" ")[0] for p in str(node.attrs["srcset"]).split(",") if p.strip()]
            if parts:
                src = parts[-1]  # la variante mayor, no la miniatura 150x150
        return {"type": "image",
                "src": src,
                "alt": node.attrs.get("alt", ""),
                "classes": node.classes}
    if t == "a":
        text = node.text()
        href = node.attrs.get("href", "")
        is_button = any(re.search(r"btn|button|cta", c, re.IGNORECASE)
                        for c in node.classes)
        if not (text or is_button):
            return None
        is_external = bool(re.match(r"^(https?://|//|wa\.me/|mailto:|tel:)", href, re.IGNORECASE))
        return {"type": "button" if is_button else "link",
                "href": href,
                "text": text,
                "is_external": is_external,
                "classes": node.classes}
    if t in LIST_TAGS:
        items = [c.text() for c in node.children if c.tag == "li" and c.text()]
        return {"type": "list", "ordered": t == "ol", "items": items} if items else None
    if t == "button":
        text = node.text()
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
        elif c.tag in TRANSPARENT or c.tag in GROUP_TAGS:
            n += _count_typed(c)
    return n


def is_group_node(node):
    # .e-con-inner es una capa de layout de Elementor: se aplana en su padre
    # para que el flex-direction/grid viva en el contenedor real.
    if "e-con-inner" in node.classes:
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
    """row | column | grid sin parsear CSS externo (regla del revisor externo)."""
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
    # Estructura: grupos hermanos isomorfos => grid; dos asimétricos => fila
    if groups and len(groups) >= 3 and len(set(sigs)) == 1:
        return "grid", min(len(groups), 4)
    if groups and len(groups) == 2:
        return "row", None
    return "column", None


def _bg_image(node):
    """URL de background-image inline (única fuente fiable sin el CSS del tema)."""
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
    # Cualquier regla cuya SELECTORA mencione .elementor-element-<id> (incluye
    # :not(...) y capas motion). Primera aparición gana: evita que un @media
    # posterior pise los valores base.
    for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", css):
        sel, body = m.group(1), m.group(2)
        ids = re.findall(r"\.elementor-element-([a-f0-9]{6,8})", sel)
        if not ids:
            continue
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
        if bg and len(set(ids)) == 1:
            # Solo si la regla apunta a UN id (evita que un selector con comas
            # reparta el mismo fondo a contenedores ajenos).
            d["bg"] = bg.group(2).strip()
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
# Modo E-Fiel: estilo computado del render (probe_computed.py)
# Clave primaria: "<tag>|<clases ordenadas>"; respaldo: fusión por clase.
# ---------------------------------------------------------------------------

COMPUTED = {"by_signature": {}, "by_class": {}, "media": {}}


def load_computed(path):
    global COMPUTED
    try:
        COMPUTED = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    return len(COMPUTED.get("by_signature", {}))


def computed_for(node, width=None):
    cls = sorted(set(node.classes))
    tree = COMPUTED if width is None else ((COMPUTED.get("media") or {}).get(str(width)) or {})
    if cls:
        sig = f"{node.tag}|{' '.join(cls)}"
        d = tree.get("by_signature", {}).get(sig)
        if d:
            return d
    merged = {}
    for c in cls:
        for k, v in (tree.get("by_class", {}).get(c) or {}).items():
            merged.setdefault(k, v)
    if merged:
        return merged
    return (tree.get("by_tag", {}) or {}).get(node.tag) or None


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
    return round(float(m.group(1)), 2) if m else None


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


def _apply_style(node, target):
    info = computed_for(node)
    if not info:
        return
    if target.get("type") in ("heading", "paragraph", "link", "button", "quote"):
        style = {}
        fs, lh = _px(info.get("fontSize")), _px(info.get("lineHeight"))
        if fs:
            style["font_size"] = fs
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
        if style:
            target["style"] = {**(target.get("style") or {}), **style}
    if target.get("type") == "image" and info.get("objectFit") not in (None, "", "fill"):
        target["object_fit"] = info["objectFit"]


def _apply_container_computed(node, obj):
    info = computed_for(node)
    if not info:
        return
    layout, cols = _layout_from_computed(info)
    if layout:
        obj["layout"] = layout
        if layout == "grid":
            obj["cols"] = cols or obj.get("cols") or 2
    gap = _px(info.get("rowGap")) or _px(info.get("columnGap"))
    if gap:
        obj["gap"] = gap
    pad = {}
    for side in ("top", "right", "bottom", "left"):
        v = _px(info.get(f"padding{side.capitalize()}"))
        if v:
            pad[side] = v
    if len(pad) == 4:
        obj["padding"] = pad
    bg = str(info.get("backgroundImage", "")).strip()
    if bg and bg != "none" and not obj.get("background_image"):
        m = re.search(r"url\(([\"']?)(.*?)\1\)", bg)
        if m:
            obj["background_image"] = m.group(2)
    mob = computed_for(node, 390)
    if mob:
        mlayout, _ = _layout_from_computed(mob)
        if mlayout and mlayout != obj.get("layout"):
            obj["layout_mobile"] = mlayout
        mfs = _px(mob.get("fontSize"))
        if mfs:
            obj["font_size_mobile"] = mfs


def build_child_tree(node, align=None):
    """Hijos tipificados + grupos recursivos (preserva layout de origen)."""
    out = []
    last_img = None
    info = CSS_LAYOUT.get(str(node.attrs.get("data-id", "")), {})
    if info.get("align"):
        align = info["align"]
    for child in node.children:
        typed = node_to_child(child)
        if typed:
            _apply_style(child, typed)
            if typed.get("type") == "image":
                # Dedupe: variantes responsive del mismo logo (mismo src repetido).
                if typed.get("src") and typed.get("src") == last_img:
                    continue
                last_img = typed.get("src")
            if align and typed.get("type") in ("heading", "paragraph"):
                typed["align"] = align
            out.append(typed)
            continue
        if is_group_node(child):
            kids = build_child_tree(child, align)
            if not kids:
                continue
            # Wrapper collapsing: div sin clase con un único grupo hijo.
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
            # Anti-grid inventado: con mapa CSS, grid solo si es explícito.
            if layout == "grid" and CSS_LAYOUT and not info.get("display") == "grid":
                explicit = any("grid" in str(c).lower() for c in child.classes)
                if not explicit:
                    layout = "row" if len(groups) >= 2 else "column"
            g = {"type": "group", "tag": child.tag,
                 "classes": child.classes, "layout": layout, "children": kids}
            _apply_container_computed(child, g)
            layout = g.get("layout", layout)
            if layout == "grid":
                g["cols"] = cols or max(2, min(len(groups) or len(kids), 4))
            role = detect_role(child)
            if role:
                g["role"] = role
            bg = _bg_image(child) or info.get("bg")
            if bg:
                g["background_image"] = bg
            out.append(g)
        elif child.tag in TRANSPARENT or child.tag == "a":
            # <a> sin texto (p. ej. <a><img></a> de Elementor) se atraviesa para
            # no perder la imagen que contiene.
            out.extend(build_child_tree(child, align))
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
    """Elimina imágenes repetidas y miniaturas WP (-WxH.) dentro de una sección.

    El chrome del tema repite el logo en variantes responsive; sin dedupe el
    rebuild apila 4 logos gigantes.
    """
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
                continue  # miniatura WP: se prefiere la original
            if src in seen:
                continue
            seen.add(src)
        out.append(x)
    return out


def build_sections(parser):
    """Agrupa el árbol en secciones semánticas header/section/footer."""
    sections = []

    # Root scoper Elementor: si existe [data-elementor-type=wp-page|wp-post],
    # se reconstruye SOLO el contenido de la página (sin header/footer/popups
    # del tema, que son chrome y duplicaban logos).
    def find_scope(n):
        if str(n.attrs.get("data-elementor-type", "")).lower() in ("wp-page", "wp-post"):
            return n
        for c in n.children:
            r = find_scope(c)
            if r:
                return r
        return None

    scope = find_scope(parser.root)
    if scope is not None:
        children = dedupe_media(build_child_tree(scope))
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
            _apply_container_computed(scope, sec)
            layout = sec.get("layout", layout)
            if layout:
                sec["layout"] = layout
            if layout == "grid":
                sec["cols"] = cols or max(2, min(len(groups) or len(children), 4))
            bg = _bg_image(scope) or info.get("bg")
            if bg:
                sec["background_image"] = bg
            return [sec]

    def section_kind(node):
        if node.tag == "header":
            return "header"
        if node.tag == "footer":
            return "footer"
        return "section"

    def harvest(node):
        if node.tag in SECTION_TAGS:
            children = build_child_tree(node)
            # sub-landmarks anidados se cosechan como secciones propias,
            # salvo <nav>: ya viaja como grupo dentro de su landmark padre.
            for sub in node.children:
                if sub.tag in SECTION_TAGS and sub.tag != "nav":
                    harvest(sub)
            if children:
                groups = [k for k in children if k.get("type") == "group"]
                sigs = [tuple(x.get("type") for x in g.get("children", [])) for g in groups]
                layout, cols = detect_layout(node, groups, sigs)
                children = dedupe_media(children)
                sec = {"kind": section_kind(node),
                       "classes": node.classes,
                       "children": children}
                _apply_container_computed(node, sec)
                layout = sec.get("layout", layout)
                if layout:
                    sec["layout"] = layout
                if layout == "grid":
                    sec["cols"] = cols or max(2, min(len(groups) or len(children), 4))
                role = detect_role(node)
                if role:
                    sec["role"] = role
                sections.append(sec)
            return
        for child in node.children:
            harvest(child)

    harvest(parser.root)

    # Fallback 1: HTML plano sin landmarks → sección sintética
    if not sections:
        children = build_child_tree(parser.root)
        if children:
            sections.append({"kind": "section", "classes": ["auto-body"],
                             "children": children})
            parser.warnings.append(
                "HTML sin landmarks semánticos; se generó sección sintética")
    # Fallback 2: solo se capturaron header/footer (típico de Elementor, que
    # emite divs en vez de <main>/<section>). Se cosecha el cuerpo restante.
    elif not any(s.get("kind") == "section" for s in sections):
        children = []
        for child in parser.root.children:
            if child.tag in ("header", "footer"):
                continue
            children.extend(build_child_tree(child))
        if children:
            sections.insert(0, {"kind": "section", "classes": ["auto-body"],
                               "children": children})
            parser.warnings.append(
                "Contenido sin <main>/<section> (Elementor); se generó sección auto-body")
    return sections


SCHEMA_PATH = Path(__file__).resolve().parent / "elementor_schema.json"


def resolve_elementor_target(cli_value=""):
    """Resuelve 'elementor_target' sin inventar la versión.

    Precedencia: --elementor-target explícito > elementor_schema.json.elementor_version
    (probe de la instalación real) > "" (sin resolver: E2 aborta y decide el operador).
    """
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
            print(f"[E1c] estilo computado cargado: {n} firmas", file=sys.stderr)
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
                    help="Versión mayor de Elementor del destino (ej. 4.2). "
                         "Default: elementor_schema.json#elementor_version del probe")
    ap.add_argument("--elementor-css", default="",
                    help="CSS generado de Elementor (post-<ID>.css) para leer layout real por data-id")
    ap.add_argument("--computed", default="",
                    help="Mapa de CSS computado (probe_computed.py) para layout, gap, padding y tipografía reales")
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
