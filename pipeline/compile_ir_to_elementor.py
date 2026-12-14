#!/usr/bin/env python3
"""
compile_ir_to_elementor.py — stitch2elementor v32 · Etapa E2 (COMPILE + Modo E-Fiel)

Compila un IR JSON (salida de extract_ir.py) a un payload `_elementor_data`
válido para Elementor 3.x/4.x (Flexbox & Grid Containers). 100% determinista:

  - IDs de 7 chars hex derivados por uuid5 (mismo IR → mismos IDs, cero colisiones).
  - Reglas responsive inyectadas MECÁNICAMENTE (R10): flex_direction_mobile
    column + width_mobile 100% (salvo keep_row_mobile → s2e-keep-row).
  - Encuadre R6: content_width boxed 1240px (configurable con --boxed-width).
  - Fidelidad E-Fiel v32: tipografía fluida clamp(), responsive móvil/tablet real,
    caja completa (background, border, border-radius, padding con lados 0px),
    alineación flex, columnas proporcionales (_element_width=custom), estilos y
    estados :hover nativos en botones, pseudo-elementos en custom_css y tokens
    globales (__globals__) desde Brandbook o Kit activo.

Stdlib-only. Exit codes: 0 OK · 1 error de entrada · 2 IR inválido / schema obsoleto
"""

import argparse
import json
import re
import sys
import uuid
from pathlib import Path

# Namespace estable derivado del proyecto (constante entre ejecuciones)
NAMESPACE = uuid.uuid5(uuid.NAMESPACE_DNS, "stitch2elementor.v20")

_id_counter = {"n": 0}
GLOBAL_TOKENS = {"colors": {}}  # poblado por --brandbook o kit_globals


def new_id(seed_path):
    """ID determinista de 7 chars hex. El contador desambigua hermanos."""
    _id_counter["n"] += 1
    digest = uuid.uuid5(NAMESPACE, f"{seed_path}#{_id_counter['n']}").hex
    return digest[:7]


def _num(val):
    """Normaliza floats exactos (18.0 -> 18) para evitar 'Settings validation failed' en Elementor v4."""
    try:
        f = float(val)
        return int(f) if f.is_integer() else round(f, 3)
    except (TypeError, ValueError):
        return 0


def _nstr(val):
    return str(_num(val))


def _norm_color_key(val: str) -> str:
    s = str(val or "").strip().lower()
    if s.startswith("#") and len(s) == 4:
        return "#" + "".join(ch * 2 for ch in s[1:])
    m = re.match(r"rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)", s)
    if m:
        r, g, b = int(m.group(1)), int(m.group(2)), int(m.group(3))
        return f"#{r:02x}{g:02x}{b:02x}"
    return s


def load_brandbook_tokens(brandbook_path=None, schema_data=None):
    """Carga mapa de colores globales (var/--token o #hex -> id global de Elementor Kit)."""
    colors = {}
    if schema_data and isinstance(schema_data.get("kit_globals"), dict):
        for item in schema_data["kit_globals"].get("colors", []):
            cid = str(item.get("id") or "").strip()
            cval = _norm_color_key(item.get("color") or "")
            title = str(item.get("title") or "").strip().lower().replace(" ", "-")
            if cid and cval:
                colors[cval] = cid
            if cid and title:
                colors[f"--{title}"] = cid
    if brandbook_path:
        raw = json.loads(Path(brandbook_path).read_text(encoding="utf-8"))
        src_colors = raw.get("colors") if isinstance(raw, dict) and "colors" in raw else raw
        if isinstance(src_colors, dict):
            for k, v in src_colors.items():
                if isinstance(v, dict):
                    gid = str(v.get("global_id") or v.get("id") or k).strip()
                    hex_v = _norm_color_key(v.get("value") or v.get("hex") or v.get("color") or "")
                    if hex_v:
                        colors[hex_v] = gid
                    colors[f"--{k.lstrip('-').lower()}"] = gid
                elif isinstance(v, str):
                    gid = k.lstrip("-").lower()
                    colors[_norm_color_key(v)] = gid
                    colors[f"--{gid}"] = gid
    GLOBAL_TOKENS["colors"] = colors


def _bind_color(settings, setting_key, color_val, token_expr=""):
    """Asigna el color directo y, si coincide con un token global cargado, enlaza __globals__."""
    if not color_val:
        return
    settings[setting_key] = color_val
    if not GLOBAL_TOKENS["colors"]:
        return
    gid = None
    if token_expr:
        m = re.search(r"var\(\s*(--[A-Za-z0-9_-]+)", token_expr)
        if m:
            gid = GLOBAL_TOKENS["colors"].get(m.group(1).lower())
    if not gid:
        gid = GLOBAL_TOKENS["colors"].get(_norm_color_key(color_val))
    if gid:
        settings.setdefault("__globals__", {})[setting_key] = f"globals/colors?id={gid}"


# ---------------------------------------------------------------------------
# Widgets (mapeo IR → widgetType)
# ---------------------------------------------------------------------------

def w_heading(child, path):
    level = min(max(child.get("level", 2), 1), 6)
    result = {
        "id": new_id(path), "elType": "widget", "widgetType": "heading",
        "settings": {
            "title": child.get("text", ""),
            "header_size": f"h{level}",
            "title_tag": f"h{level}",
            "align": child.get("align", "left"),
        },
        "elements": [],
    }
    _apply_typography(child, result["settings"], color_key="title_color")
    return result


def w_paragraph(child, path):
    body_html = child.get("html") or child.get("text", "")
    result = {
        "id": new_id(path), "elType": "widget", "widgetType": "text-editor",
        "settings": {"editor": f"<p>{body_html}</p>",
                     "align": child.get("align", "left")},
        "elements": [],
    }
    _apply_typography(child, result["settings"], color_key="text_color")
    return result


ASSET_BASE = [""]


def _abs_asset(src):
    """Devuelve el src absoluto; prefija ASSET_BASE si es relativo."""
    src = str(src or "").strip()
    if not src or src.startswith(("http://", "https://", "//", "data:")):
        return src
    base = ASSET_BASE[0].rstrip("/")
    return f"{base}/{src.lstrip('/')}" if base else src


def _normalize_data_uri(url: str) -> str:
    """Convierte data:image/svg+xml;utf8,<svg...> a base64 (Chrome rechaza el utf8 crudo)."""
    import base64 as _b64
    u = str(url or "").strip()
    for prefix in ("data:image/svg+xml;utf8,", "data:image/svg+xml;charset=utf-8,"):
        if u.startswith(prefix):
            svg = u[len(prefix):]
            return "data:image/svg+xml;base64," + _b64.b64encode(svg.encode("utf-8")).decode("ascii")
    return u


def w_image(child, path):
    img = {"url": _normalize_data_uri(_abs_asset(child.get("src", ""))), "alt": child.get("alt", "")}
    if child.get("attach_id"):
        img["id"] = int(child["attach_id"])
    settings = {
        "image": img,
        "image_size": "full",
    }
    haystack = f"{child.get('src','')} {child.get('alt','')}".lower()
    is_logo = "logo" in haystack
    if child.get("object_fit") in ("cover", "contain") and not is_logo:
        settings["object-fit"] = child["object_fit"]
    elif is_logo:
        settings["object-fit"] = "contain"
        settings["image_height"] = {"unit": "px", "size": 36}
    if child.get("border_radius"):
        br = _num(child["border_radius"])
        settings["image_border_radius"] = {
            "unit": "px", "top": str(br), "right": str(br), "bottom": str(br), "left": str(br), "isLinked": True
        }
    return {
        "id": new_id(path), "elType": "widget", "widgetType": "image",
        "settings": settings,
        "elements": [],
    }


def w_button(child, path):
    href = child.get("href", "")
    is_ext = child.get("is_external", False) or bool(re.match(r"^(https?://|//|wa\.me/)", href, re.IGNORECASE))
    settings = {
        "text": child.get("text", "Ver más"),
        "link": {"url": href, "is_external": is_ext},
    }
    if child.get("align"):
        settings["align"] = child["align"]
    _apply_typography(child, settings, color_key="button_text_color")

    style = child.get("style") or {}
    if style.get("background_color"):
        _bind_color(settings, "background_color", style["background_color"], style.get("background_token", ""))
    elif style.get("border"):
        # Botón ghost transparente con borde explícito
        settings["background_color"] = "rgba(0,0,0,0)"
    if style.get("border_radius"):
        br = _nstr(style["border_radius"])
        settings["border_radius"] = {
            "unit": "px", "top": br, "right": br, "bottom": br, "left": br, "isLinked": True
        }
    if style.get("padding"):
        settings["text_padding"] = _dims(style["padding"])
    if isinstance(style.get("border"), dict):
        b = style["border"]
        bw = _nstr(b.get("width", 1))
        settings["border_border"] = b.get("style", "solid")
        settings["border_width"] = {
            "unit": "px", "top": bw, "right": bw, "bottom": bw, "left": bw, "isLinked": True
        }
        if b.get("color"):
            _bind_color(settings, "border_color", b["color"])
    hover = style.get("hover") or {}
    if hover.get("background_color"):
        _bind_color(settings, "button_background_hover_color", hover["background_color"])
    if hover.get("color"):
        _bind_color(settings, "hover_color", hover["color"])
    if hover.get("border_color"):
        _bind_color(settings, "button_hover_border_color", hover["border_color"])

    return {
        "id": new_id(path), "elType": "widget", "widgetType": "button",
        "settings": settings,
        "elements": [],
    }


def w_link(child, path):
    text = child.get("text", "")
    href = child.get("href", "")
    is_ext = child.get("is_external", False) or bool(re.match(r"^(https?://|//|wa\.me/)", href, re.IGNORECASE))
    target_attr = ' target="_blank" rel="noopener noreferrer"' if is_ext else ''
    result = {
        "id": new_id(path), "elType": "widget", "widgetType": "text-editor",
        "settings": {"editor": f'<p><a href="{href}"{target_attr}>{text}</a></p>'},
        "elements": [],
    }
    _apply_typography(child, result["settings"], color_key="text_color")
    return result


def w_list(child, path):
    tag = "ol" if child.get("ordered") else "ul"
    items = "".join(f"<li>{i}</li>" for i in child.get("items", []))
    return {
        "id": new_id(path), "elType": "widget", "widgetType": "text-editor",
        "settings": {"editor": f'<{tag} class="ws-list">{items}</{tag}>'},
        "elements": [],
    }


def w_divider(child, path):
    return {
        "id": new_id(path), "elType": "widget", "widgetType": "divider",
        "settings": {"style": "solid", "weight": {"unit": "px", "size": 1}},
        "elements": [],
    }


def w_quote(child, path):
    body_html = child.get("html") or child.get("text", "")
    result = {
        "id": new_id(path), "elType": "widget", "widgetType": "text-editor",
        "settings": {"editor": f'<blockquote><p>{body_html}</p></blockquote>'},
        "elements": [],
    }
    _apply_typography(child, result["settings"], color_key="text_color")
    return result


WIDGET_MAP = {
    "heading": w_heading,
    "paragraph": w_paragraph,
    "image": w_image,
    "button": w_button,
    "link": w_link,
    "list": w_list,
    "divider": w_divider,
    "quote": w_quote,
}


# ---------------------------------------------------------------------------
# Estilo real (Modo E-Fiel v32): gap, padding, caja, tipografía fluida y responsive
# ---------------------------------------------------------------------------

def _dims(pad):
    t, r, b, l = _nstr(pad.get("top", 0)), _nstr(pad.get("right", 0)), _nstr(pad.get("bottom", 0)), _nstr(pad.get("left", 0))
    linked = (t == r == b == l)
    return {"unit": "px", "top": t, "right": r, "bottom": b, "left": l, "isLinked": linked}


def _apply_gap(settings, obj, is_grid=False):
    gap = obj.get("gap")
    if not gap:
        return
    g_num = _num(gap)
    g_str = str(g_num)
    payload = {"column": g_str, "row": g_str, "isLinked": True,
               "unit": "px", "size": g_num}
    settings["grid_gap" if is_grid else "flex_gap"] = payload


def _apply_typography(child, settings, color_key="title_color"):
    style = child.get("style") or {}
    raw_fs = style.get("font_size_raw")
    size = style.get("font_size")
    if raw_fs and str(raw_fs).lower().startswith("clamp("):
        settings["typography_typography"] = "custom"
        settings["typography_font_size"] = {"unit": "custom", "size": str(raw_fs)}
    elif size:
        settings["typography_typography"] = "custom"
        settings["typography_font_size"] = {"unit": "px", "size": _num(size)}
    if child.get("font_size_tablet"):
        settings["typography_typography"] = "custom"
        settings["typography_font_size_tablet"] = {"unit": "px", "size": _num(child["font_size_tablet"])}
    if child.get("font_size_mobile"):
        settings["typography_typography"] = "custom"
        settings["typography_font_size_mobile"] = {"unit": "px", "size": _num(child["font_size_mobile"])}
    weight = style.get("font_weight")
    if weight:
        settings["typography_typography"] = "custom"
        settings["typography_font_weight"] = str(weight)
    line_height = style.get("line_height")
    if line_height:
        settings["typography_typography"] = "custom"
        settings["typography_line_height"] = {"unit": "em", "size": _num(line_height)}
    letter = style.get("letter_spacing")
    if letter is not None:
        settings["typography_typography"] = "custom"
        settings["typography_letter_spacing"] = {"unit": "px", "size": _num(letter)}
    color = style.get("color")
    if color:
        _bind_color(settings, color_key, color, style.get("color_token", ""))


def _apply_container_box(settings, obj):
    """Aplica propiedades visuales del contenedor (padding, alineación flex, fondo, borde, radio, pseudo)."""
    if obj.get("padding"):
        settings["padding"] = _dims(obj["padding"])
    if obj.get("padding_mobile"):
        settings["padding_mobile"] = _dims(obj["padding_mobile"])
    if obj.get("justify_content") and settings.get("container_type") == "flex":
        settings["justify_content"] = obj["justify_content"]
    if obj.get("align_items") and settings.get("container_type") == "flex":
        settings["align_items"] = obj["align_items"]

    if not obj.get("has_motion_layer"):
        bg_img = obj.get("background_image")
        bg_col = obj.get("background_color")
        if bg_img:
            settings["background_background"] = "classic"
            settings["background_image"] = {"url": _abs_asset(bg_img)}
        if bg_col:
            settings["background_background"] = "classic"
            _bind_color(settings, "background_color", bg_col)

    if obj.get("border_radius"):
        br = _nstr(obj["border_radius"])
        settings["border_radius"] = {
            "unit": "px", "top": br, "right": br, "bottom": br, "left": br, "isLinked": True
        }
    if isinstance(obj.get("border"), dict):
        b = obj["border"]
        bw = _nstr(b.get("width", 1))
        settings["border_border"] = b.get("style", "solid")
        settings["border_width"] = {
            "unit": "px", "top": bw, "right": bw, "bottom": bw, "left": bw, "isLinked": True
        }
        if b.get("color"):
            _bind_color(settings, "border_color", b["color"])

    pseudo = obj.get("pseudo")
    if isinstance(pseudo, dict) and pseudo:
        rules = []
        for ptype in ("before", "after"):
            pprops = pseudo.get(ptype)
            if isinstance(pprops, dict) and pprops:
                body = "; ".join(f"{k}: {v}" for k, v in pprops.items())
                rules.append(f"selector::{ptype} {{ {body}; }}")
        if rules:
            settings["custom_css"] = "\n".join(rules)


def container_settings(kind, boxed_width, container_type="", classes=None, keep_row=False):
    ct = str(container_type or "").strip().lower()
    if ct not in ("flex", "grid"):
        ct = "flex"
    cls = " ".join([str(x).strip() for x in (classes or []) if str(x).strip()])
    settings = {
        "container_type": ct,
        "content_width": "boxed",
        "boxed_width": {"unit": "px", "size": boxed_width},
        "flex_direction": "column",
        "flex_direction_mobile": "row" if keep_row else "column",
        "width_mobile": {"unit": "%", "size": 100},
        "_ws_section_kind": kind,
    }
    if cls:
        settings["css_classes"] = cls
    if kind == "header":
        settings["html_tag"] = "header"
    elif kind == "footer":
        settings["html_tag"] = "footer"
    if keep_row:
        settings["_ws_keep_row"] = True
        settings["css_classes"] = (settings.get("css_classes", "") + " s2e-keep-row").strip()
    return settings


def group_settings(group, boxed_width):
    """Contenedor para un grupo del IR (fila, columna o grid)."""
    layout = str(group.get("layout") or "column").lower()
    role = str(group.get("role") or "").lower()
    classes = " ".join([str(x).strip() for x in (group.get("classes") or []) if str(x).strip()])
    settings = {"content_width": "full", "_ws_section_kind": "group",
                "width_mobile": {"unit": "%", "size": 100}}
    if layout == "grid":
        cols = int(group.get("cols") or 3)
        kids = len(group.get("children") or [])
        rows = max(1, -(-kids // cols)) if kids else 1
        settings["container_type"] = "grid"
        settings["grid_columns_grid"] = {"unit": "fr", "size": cols}
        settings["grid_columns_grid_tablet"] = {"unit": "fr", "size": min(cols, 2)}
        settings["grid_columns_grid_mobile"] = {"unit": "fr", "size": 1}
        settings["grid_rows_grid"] = {"unit": "fr", "size": rows}
    else:
        settings["container_type"] = "flex"
        settings["flex_direction"] = "row" if layout == "row" else "column"
        if layout == "row":
            keep = role in ("nav", "actions") or bool(group.get("keep_row_mobile"))
            settings["flex_direction_mobile"] = "row" if keep else "column"
            if keep:
                settings["_ws_keep_row"] = True
                classes = (classes + " s2e-keep-row").strip()
        else:
            settings["flex_direction_mobile"] = "column"

    # Gotcha #22: columnas proporcionales dentro de fila flex
    if group.get("width_pct") and layout != "grid":
        wpct = _num(group["width_pct"])
        if 10 <= wpct < 100:
            settings["width"] = {"unit": "%", "size": wpct}
            settings["_element_width"] = "custom"

    if role == "nav":
        settings["html_tag"] = "nav"
        settings["justify_content"] = "space-between"
        settings["align_items"] = "center"
    elif role == "card":
        settings["flex_direction"] = "column"
    if classes:
        settings["css_classes"] = classes
    _apply_gap(settings, group, is_grid=layout == "grid")
    _apply_container_box(settings, group)
    mobile_layout = str(group.get("layout_mobile") or "").lower()
    if mobile_layout and layout != "grid" and not settings.get("_ws_keep_row"):
        if mobile_layout == "row":
            settings["flex_direction_mobile"] = "row"
            settings["_ws_keep_row"] = True
            settings["css_classes"] = (settings.get("css_classes", "") + " s2e-keep-row").strip()
        else:
            settings["flex_direction_mobile"] = "column"
    return settings


def compile_children(children, path, boxed_width):
    out = []
    for j, child in enumerate(children or []):
        if child.get("type") == "group":
            out.append(compile_group(child, f"{path}/group[{j}]", boxed_width))
            continue
        factory = WIDGET_MAP.get(child.get("type"))
        if not factory:
            continue
        node = factory(child, f"{path}/{child.get('type')}[{j}]")
        cls = " ".join([str(x).strip() for x in (child.get("classes") or []) if str(x).strip()])
        if cls:
            node.setdefault("settings", {})["_css_classes"] = cls
        out.append(node)
    return out


def compile_group(group, path, boxed_width):
    return {
        "id": new_id(path),
        "elType": "container",
        "isInner": True,
        "settings": group_settings(group, boxed_width),
        "elements": compile_children(group.get("children", []), path, boxed_width),
    }


def compile_section(section, idx, boxed_width):
    path = f"{section.get('kind','section')}[{idx}]"
    children = compile_children(section.get("children", []), path, boxed_width)
    keep_row = bool(section.get("keep_row_mobile"))
    settings = container_settings(section.get("kind", "section"),
                                  boxed_width,
                                  section.get("container_type", ""),
                                  section.get("classes") or [],
                                  keep_row)
    layout = str(section.get("layout") or "").lower()
    if layout == "grid":
        cols = int(section.get("cols") or 3)
        settings["container_type"] = "grid"
        settings["grid_columns_grid"] = {"unit": "fr", "size": cols}
        settings["grid_columns_grid_tablet"] = {"unit": "fr", "size": min(cols, 2)}
        settings["grid_columns_grid_mobile"] = {"unit": "fr", "size": 1}
    elif layout == "row":
        settings["flex_direction"] = "row"
        settings["flex_direction_mobile"] = "row" if keep_row else "column"
    _apply_gap(settings, section, is_grid=settings.get("container_type") == "grid")
    _apply_container_box(settings, section)
    mobile_layout = str(section.get("layout_mobile") or "").lower()
    if mobile_layout and settings.get("container_type") != "grid" and not keep_row:
        if mobile_layout == "row":
            settings["flex_direction_mobile"] = "row"
            settings["_ws_keep_row"] = True
            settings["css_classes"] = (settings.get("css_classes", "") + " s2e-keep-row").strip()
        else:
            settings["flex_direction_mobile"] = "column"
    if str(section.get("role") or "").lower() == "nav":
        settings["html_tag"] = "nav"
        settings.setdefault("justify_content", "space-between")
        settings.setdefault("align_items", "center")
    return {
        "id": new_id(path),
        "elType": "container",
        "isInner": False,
        "settings": settings,
        "elements": children,
    }


def _rehash_ids(el, label):
    old = el.get("id", "noid")
    el["id"] = new_id(f"{label}:{old}")
    for child in el.get("elements", []):
        if isinstance(child, dict):
            _rehash_ids(child, label)


def load_elements(json_path, label):
    data = json.loads(Path(json_path).read_text(encoding="utf-8"))
    if isinstance(data, dict) and "elements" in data:
        data = data["elements"]
    if not isinstance(data, list):
        print(f"ERROR: {label} ({json_path}) no es un array de elementos",
              file=sys.stderr)
        sys.exit(1)
    for el in data:
        if isinstance(el, dict):
            _rehash_ids(el, label)
    return data


SCHEMA_MAX_AGE_DAYS = 14


def check_elementor_target_version(ir, target_override="", allow_stale=False, schema_override=""):
    target = target_override or ir.get("elementor_target")
    if not target:
        print("ERROR: IR inválido — el documento debe declarar 'elementor_target' (ej: '4.4' o '4.4.2')",
              file=sys.stderr)
        sys.exit(2)

    schema_path = Path(schema_override) if schema_override else (Path(__file__).resolve().parent / "elementor_schema.json")
    installed_version = "4.2.2"
    s_data = {}
    if schema_path.exists():
        try:
            s_data = json.loads(schema_path.read_text(encoding="utf-8"))
            installed_version = s_data.get("elementor_version", installed_version)
        except Exception:
            pass
    else:
        print(f"ERROR: falta {schema_path} — ejecutar primero "
              "pipeline/elementor_schema_probe.py (Novamira MCP)", file=sys.stderr)
        sys.exit(2)

    probed_at = s_data.get("probed_at")
    if probed_at:
        try:
            from datetime import datetime, timezone
            age_days = (datetime.now(timezone.utc)
                        - datetime.fromisoformat(probed_at.replace("Z", "+00:00"))).days
            if age_days > SCHEMA_MAX_AGE_DAYS:
                if allow_stale:
                    msg = (f"WARNING: schema obsoleto — último probe hace {age_days} días "
                           f"({probed_at}, máx. {SCHEMA_MAX_AGE_DAYS}); R25 OMITIDO por "
                           "--allow-stale-schema. Re-probear con "
                           "pipeline/elementor_schema_probe.py antes de desplegar.")
                    print(msg)
                    print(msg, file=sys.stderr)
                else:
                    print(f"ERROR: schema obsoleto — último probe hace {age_days} días "
                          f"({probed_at}, máx. {SCHEMA_MAX_AGE_DAYS}). Regenerar con "
                          "pipeline/elementor_schema_probe.py o usar --allow-stale-schema",
                          file=sys.stderr)
                    sys.exit(2)
        except ValueError:
            if allow_stale:
                print(f"WARNING: probed_at no parseable {probed_at!r}; R25 OMITIDO por "
                      "--allow-stale-schema.", file=sys.stderr)
            else:
                print(f"ERROR: probed_at no parseable {probed_at!r} — schema NO APTO (R25 v27). "
                      "Re-probear con pipeline/elementor_schema_probe.py o usar --allow-stale-schema.",
                      file=sys.stderr)
                sys.exit(2)
    elif not allow_stale:
        print("ERROR: elementor_schema.json sin probed_at — schema NO APTO (R25 v27). "
              "Re-probear con pipeline/elementor_schema_probe.py vía Novamira MCP "
              "o usar --allow-stale-schema (escape documentado §10.5 del skill).",
              file=sys.stderr)
        sys.exit(2)
    else:
        print("WARNING: elementor_schema.json sin probed_at; R25 OMITIDO por "
              "--allow-stale-schema. Re-probear antes de desplegar.", file=sys.stderr)

    target_major = str(target).strip().split(".")[0]
    installed_major = str(installed_version).strip().split(".")[0]

    if target_major != installed_major:
        print(f"ERROR: Incompatibilidad de versión mayor Elementor — target declarado '{target}' "
              f"pero versión instalada es '{installed_version}' (major mismatch: {target_major} != {installed_major})",
              file=sys.stderr)
        sys.exit(2)
    return s_data


IR_KINDS = ("header", "section", "footer")


def validate_ir(ir):
    """Contrato formal del IR (espejo ejecutable de pipeline/ir.schema.json)."""
    problems = []
    if not isinstance(ir, dict):
        problems.append("el IR debe ser un objeto JSON")
    else:
        for key in ("source", "title"):
            if not isinstance(ir.get(key), str):
                problems.append(f"'{key}' debe ser string")
        sections = ir.get("sections")
        if not isinstance(sections, list) or not sections:
            problems.append("'sections' debe ser una lista no vacía")
        else:
            for i, sec in enumerate(sections):
                if not isinstance(sec, dict):
                    problems.append(f"sections[{i}] no es objeto")
                    continue
                if sec.get("kind") not in IR_KINDS:
                    problems.append(f"sections[{i}].kind inválido: {sec.get('kind')!r} "
                                    f"(esperado uno de {IR_KINDS})")
                if not isinstance(sec.get("children"), list):
                    problems.append(f"sections[{i}].children debe ser lista")
                    continue
                for j, child in enumerate(sec["children"]):
                    if not isinstance(child, dict):
                        problems.append(f"sections[{i}].children[{j}] no es objeto")
                    elif not isinstance(child.get("type"), str) or not child["type"]:
                        problems.append(f"sections[{i}].children[{j}].type ausente o vacío")
    if problems:
        print("ERROR: IR inválido — contrato incumplido (pipeline/ir.schema.json):",
              file=sys.stderr)
        for prob in problems[:8]:
            print(f"  · {prob}", file=sys.stderr)
        if len(problems) > 8:
            print(f"  · … {len(problems) - 8} problema(s) más", file=sys.stderr)
        sys.exit(2)


def compile_ir(ir, boxed_width=1240, header_path=None, footer_path=None,
               target_override="", allow_stale=False, schema_override="",
               brandbook_path=None):
    _id_counter["n"] = 0
    s_data = check_elementor_target_version(
        ir, target_override, allow_stale=allow_stale, schema_override=schema_override
    )
    validate_ir(ir)
    if brandbook_path:
        load_brandbook_tokens(brandbook_path, s_data)
    else:
        GLOBAL_TOKENS["colors"] = {}

    body = [compile_section(s, i, boxed_width)
            for i, s in enumerate(ir["sections"])]

    elements = []
    if header_path:
        elements += load_elements(header_path, "header")
    elements += body
    if footer_path:
        elements += load_elements(footer_path, "footer")
    return elements


def default_page_settings():
    """_elementor_page_settings como estructura PHP-array serializable (L24)."""
    return {"hide_title": "yes"}


def inject_deploy_marker(elements, marker):
    """Inyecta el marcador ALT de despliegue en el primer widget image logo/hero (R24)."""
    if not marker:
        return False

    def walk(el):
        if not isinstance(el, dict):
            return False
        if el.get("elType") == "widget" and el.get("widgetType") == "image":
            img = el.get("settings", {}).get("image", {})
            if isinstance(img, dict):
                haystack = f"{img.get('url', '')} {img.get('alt', '')}".lower()
                if "logo" in haystack or "hero" in haystack:
                    img["alt"] = marker
                    el["settings"]["image"] = img
                    return True
        return any(walk(c) for c in el.get("elements", []) if isinstance(c, dict))

    return any(walk(el) for el in elements if isinstance(el, dict))


def main():
    ap = argparse.ArgumentParser(description="IR JSON → _elementor_data (E2)")
    ap.add_argument("input", help="IR JSON de entrada (extract_ir.py)")
    ap.add_argument("-o", "--output", required=True,
                    help="Archivo de salida _elementor_data (array JSON)")
    ap.add_argument("--header", help="JSON de elementos header (opcional)")
    ap.add_argument("--footer", help="JSON de elementos footer (opcional)")
    ap.add_argument("--boxed-width", type=int, default=1240,
                    help="Ancho boxed px (default 1240, rango R6 1140–1440)")
    ap.add_argument("--page-settings", action="store_true",
                    help="Escribe además <output>.page_settings.json")
    ap.add_argument("--elementor-target", default="",
                    help="Override del 'elementor_target' declarado en el IR")
    ap.add_argument("--deploy-marker", default="",
                    help="Marcador ALT único de despliegue (ej. s2e-v7-home)")
    ap.add_argument("--asset-base", default="",
                    help="Base URL para normalizar src relativos (ej. https://sitio/wp-content/uploads/s2e/)")
    ap.add_argument("--brandbook", default="",
                    help="JSON de tokens de marca para enlazar __globals__ (globals/colors?id=...)")
    ap.add_argument("--schema", default="",
                    help="Ruta alternativa a elementor_schema.json (útil en pruebas aisladas)")
    ap.add_argument("--allow-stale-schema", action="store_true",
                    help="Permite compilar con schema de probe >14 días (emergencia)")
    args = ap.parse_args()

    ASSET_BASE[0] = (args.asset_base or "").strip()

    if not 1140 <= args.boxed_width <= 1440:
        print(f"ERROR: boxed-width {args.boxed_width} fuera de rango R6 "
              "(1140–1440)", file=sys.stderr)
        sys.exit(1)

    try:
        ir = json.loads(Path(args.input).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        print(f"ERROR leyendo IR: {e}", file=sys.stderr)
        sys.exit(1)

    elements = compile_ir(
        ir,
        args.boxed_width,
        args.header,
        args.footer,
        target_override=args.elementor_target,
        allow_stale=args.allow_stale_schema,
        schema_override=args.schema,
        brandbook_path=args.brandbook or None,
    )

    if args.deploy_marker:
        if inject_deploy_marker(elements, args.deploy_marker):
            print(f"OK deploy-marker: alt=\"{args.deploy_marker}\" inyectado en logo/hero (R24)")
        else:
            print(f"ERROR: --deploy-marker '{args.deploy_marker}' no encontró widget image "
                  "de logo/hero. Declara el alt en el IR y recompila.", file=sys.stderr)
            sys.exit(2)

    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(elements, ensure_ascii=False) + "\n",
                   encoding="utf-8")
    print(f"OK compile: {len(elements)} contenedores raíz → {out}")

    if args.page_settings:
        ps_path = out.with_suffix(out.suffix + ".page_settings.json")
        ps_path.write_text(json.dumps(default_page_settings(),
                                      ensure_ascii=False, indent=2) + "\n",
                           encoding="utf-8")
        print(f"OK page_settings (array PHP, Lección 24) → {ps_path}")


if __name__ == "__main__":
    main()
