#!/usr/bin/env python3
"""
compile_ir_to_elementor.py — stitch2elementor v20 · Etapa E2 (COMPILE)

Compila un IR JSON (salida de extract_ir.py) a un payload `_elementor_data`
válido para Elementor 3.x/4.x (flexbox containers). 100% determinista:

  - IDs de 7 chars hex derivados por uuid5 (mismo IR → mismos IDs, sin
    duplicados posibles por construcción).
  - Reglas responsive inyectadas MECÁNICAMENTE (R10): flex_direction_mobile
    column + width_mobile 100% en todo contenedor.
  - Encuadre R6: content_width boxed 1240px (configurable con --boxed-width).
  - Merge mecánico de header/footer (--header/--footer): el LLM jamás
    concatena arrays a mano (anti-V1).

Uso:
    python3 compile_ir_to_elementor.py ir.json -o page_elementor.json \
        [--header header.json] [--footer footer.json] \
        [--boxed-width 1240] [--page-settings page_settings.json] \
        [--elementor-target 4.2] [--allow-stale-schema]

Salida: archivo JSON = array `_elementor_data` listo para wp_slash().
Con --page-settings escribe además <out>.page_settings.json como ARRAY PHP
serializable (NUNCA string JSON — Lección 24).

Blindaje de versión (v25): exige 'elementor_target' en el IR (o
--elementor-target), lo valida contra la versión REAL registrada en
elementor_schema.json y bloquea si el schema lleva >14 días sin re-probeo
(regenerar con SCRIPTS/elementor_schema_probe.py vía Novamira MCP).

Stdlib-only. Exit codes: 0 OK · 1 error de entrada · 2 IR inválido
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


def new_id(seed_path):
    """ID determinista de 7 chars hex. El contador desambigua hermanos."""
    _id_counter["n"] += 1
    digest = uuid.uuid5(NAMESPACE, f"{seed_path}#{_id_counter['n']}").hex
    return digest[:7]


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
    _apply_typography(child, result["settings"])
    return result


def w_paragraph(child, path):
    result = {
        "id": new_id(path), "elType": "widget", "widgetType": "text-editor",
        "settings": {"editor": f"<p>{child.get('text', '')}</p>",
                     "align": child.get("align", "left")},
        "elements": [],
    }
    _apply_typography(child, result["settings"], is_text_editor=True)
    return result


ASSET_BASE = [""]  # relleno desde --asset-base (normaliza src relativos)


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
    # OJO: si se emite image.id, Elementor reemplaza el alt por el de la biblioteca
    # y se pierde el marcador R24. Solo se usa cuando el IR lo pide explícitamente.
    if child.get("attach_id"):
        img["id"] = int(child["attach_id"])
    settings = {
        "image": img,
        "image_size": "full",
    }
    if child.get("object_fit") in ("cover", "contain"):
        settings["object-fit"] = child["object_fit"]
    # R4 mecánico: si el asset es un logo, fijar 36px (L20: ≤40px, QA falla >45px)
    haystack = f"{child.get('src','')} {child.get('alt','')}".lower()
    if "logo" in haystack:
        settings["image_height"] = {"unit": "px", "size": 36}
    return {
        "id": new_id(path), "elType": "widget", "widgetType": "image",
        "settings": settings,
        "elements": [],
    }


def w_button(child, path):
    href = child.get("href", "")
    is_ext = child.get("is_external", False) or bool(re.match(r"^(https?://|//|wa\.me/)", href, re.IGNORECASE))
    return {
        "id": new_id(path), "elType": "widget", "widgetType": "button",
        "settings": {
            "text": child.get("text", "Ver más"),
            "link": {"url": href, "is_external": is_ext},
        },
        "elements": [],
    }


def w_link(child, path):
    text = child.get("text", "")
    href = child.get("href", "")
    is_ext = child.get("is_external", False) or bool(re.match(r"^(https?://|//|wa\.me/)", href, re.IGNORECASE))
    target_attr = ' target="_blank" rel="noopener noreferrer"' if is_ext else ''
    return {
        "id": new_id(path), "elType": "widget", "widgetType": "text-editor",
        "settings": {"editor": f'<p><a href="{href}"{target_attr}>{text}</a></p>'},
        "elements": [],
    }


def w_list(child, path):
    # E13/Lección 28: widget nativo editable en vez de HTML opaco
    items = "".join(f"<li>{i}</li>" for i in child.get("items", []))
    return {
        "id": new_id(path), "elType": "widget", "widgetType": "text-editor",
        "settings": {"editor": f'<ul class="ws-list">{items}</ul>'},
        "elements": [],
    }


def w_divider(child, path):
    return {
        "id": new_id(path), "elType": "widget", "widgetType": "divider",
        "settings": {"style": "solid", "weight": {"unit": "px", "size": 1}},
        "elements": [],
    }


def w_quote(child, path):
    return {
        "id": new_id(path), "elType": "widget", "widgetType": "text-editor",
        "settings": {"editor": f'<blockquote><p>{child.get("text", "")}</p></blockquote>'},
        "elements": [],
    }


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
# Contenedores
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Estilo real (Modo E-Fiel): gap, padding, tipografía y responsive medidos por
# probe_computed.py. Sin estos datos el IR sigue funcionando igual que en v29.
# ---------------------------------------------------------------------------

def _dims(pad):
    return {"unit": "px", "top": str(pad.get("top", 0)), "right": str(pad.get("right", 0)),
            "bottom": str(pad.get("bottom", 0)), "left": str(pad.get("left", 0)),
            "isLinked": False}


def _apply_gap(settings, obj, is_grid=False):
    gap = obj.get("gap")
    if not gap:
        return
    payload = {"column": str(gap), "row": str(gap), "isLinked": True,
               "unit": "px", "size": gap}
    settings["grid_gap" if is_grid else "flex_gap"] = payload


def _apply_typography(child, settings, is_text_editor=False):
    style = child.get("style") or {}
    size = style.get("font_size")
    if size:
        settings["typography_typography"] = "custom"
        settings["typography_font_size"] = {"unit": "px", "size": size}
        if child.get("font_size_mobile"):
            settings["typography_font_size_mobile"] = {"unit": "px", "size": child["font_size_mobile"]}
    weight = style.get("font_weight")
    if weight:
        settings["typography_typography"] = "custom"
        settings["typography_font_weight"] = str(weight)
    line_height = style.get("line_height")
    if line_height:
        settings["typography_typography"] = "custom"
        settings["typography_line_height"] = {"unit": "em", "size": line_height}
    letter = style.get("letter_spacing")
    if letter is not None:
        settings["typography_typography"] = "custom"
        settings["typography_letter_spacing"] = {"unit": "px", "size": letter}
    color = style.get("color")
    if color:
        settings["text_color" if is_text_editor else "title_color"] = color


def container_settings(kind, boxed_width, container_type="", classes=None, keep_row=False):
    """Settings de contenedor raíz con reglas R6 + R10 + R17 mecánicas.

    container_type: 'flex' por defecto (R17). Si el IR declara un valor explícito
    ('grid', p. ej.), se respeta: el compilador no pisa decisiones del autor.
    """
    ct = str(container_type or "").strip().lower()
    if ct not in ("flex", "grid"):
        ct = "flex"
    cls = " ".join([str(x).strip() for x in (classes or []) if str(x).strip()])
    settings = {
        # R17 — Flexbox Container explícito (elType=container + container_type=flex|grid)
        "container_type": ct,
        "content_width": "boxed",
        "boxed_width": {"unit": "px", "size": boxed_width},
        "flex_direction": "column",
        # R10 / Lección 21 — responsive inyectado por regla, no por memoria.
        # Excepción declarada: filas que deben seguir en fila en móvil (header con
        # logo + hamburguesa, pares de CTAs, filas de iconos) vía keep_row_mobile.
        "flex_direction_mobile": "row" if keep_row else "column",
        "width_mobile": {"unit": "%", "size": 100},
        "_ws_section_kind": kind,
    }
    # Lección 26bis: en contenedores la clave es css_classes (sin guion bajo);
    # _css_classes en un contenedor se ignora en silencio.
    if cls:
        settings["css_classes"] = cls
    # Etiqueta semántica real para L10 (chromePresent): <header>/<footer>, no solo div.
    if kind == "header":
        settings["html_tag"] = "header"
    elif kind == "footer":
        settings["html_tag"] = "footer"
    if keep_row:
        # Marcador auditable doble: la clave _ws_* la purga Elementor cuando un humano
        # re-guarda la página; la clase s2e-keep-row sí sobrevive al re-guardado.
        settings["_ws_keep_row"] = True
        settings["css_classes"] = (settings.get("css_classes", "") + " s2e-keep-row").strip()
    return settings


def group_settings(group, boxed_width):
    """Contenedor para un grupo del IR (fila, columna o grid), sin CSS externo."""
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
    if role == "nav":
        settings["html_tag"] = "nav"
        settings["justify_content"] = "space-between"
        settings["align_items"] = "center"
    elif role == "card":
        settings["flex_direction"] = "column"
    if classes:
        settings["css_classes"] = classes
    _apply_gap(settings, group, is_grid=layout == "grid")
    if group.get("padding"):
        settings["padding"] = _dims(group["padding"])
    mobile_layout = str(group.get("layout_mobile") or "").lower()
    if mobile_layout and layout != "grid":
        settings["flex_direction_mobile"] = "row" if mobile_layout == "row" else "column"
    bg = group.get("background_image")
    if bg:
        settings["background_background"] = "classic"
        settings["background_image"] = {"url": bg}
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
        # Los widgets SÍ usan _css_classes (Lección 26bis: el inverso del contenedor).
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
    settings = container_settings(section.get("kind", "section"),
                                  boxed_width,
                                  section.get("container_type", ""),
                                  section.get("classes") or [],
                                  bool(section.get("keep_row_mobile")))
    layout = str(section.get("layout") or "").lower()
    if layout == "grid":
        cols = int(section.get("cols") or 3)
        settings["container_type"] = "grid"
        settings["grid_columns_grid"] = {"unit": "fr", "size": cols}
        settings["grid_columns_grid_tablet"] = {"unit": "fr", "size": min(cols, 2)}
        settings["grid_columns_grid_mobile"] = {"unit": "fr", "size": 1}
    elif layout == "row":
        settings["flex_direction"] = "row"
        settings["flex_direction_mobile"] = "column"
    _apply_gap(settings, section, is_grid=settings.get("container_type") == "grid")
    if section.get("padding"):
        settings["padding"] = _dims(section["padding"])
    mobile_layout = str(section.get("layout_mobile") or "").lower()
    if mobile_layout and settings.get("container_type") != "grid":
        settings["flex_direction_mobile"] = "row" if mobile_layout == "row" else "column"
    if str(section.get("role") or "").lower() == "nav":
        settings["html_tag"] = "nav"
        settings["justify_content"] = "space-between"
        settings["align_items"] = "center"
    bg = section.get("background_image")
    if bg:
        settings["background_background"] = "classic"
        settings["background_image"] = {"url": bg}
    return {
        "id": new_id(path),
        "elType": "container",
        "isInner": False,
        "settings": settings,
        "elements": children,
    }


def _rehash_ids(el, label):
    """Re-asigna IDs de forma recursiva al fusionar elementos externos.

    Garantiza unicidad global por construcción (anti-V1): aunque el
    header/footer se haya compilado del mismo IR que el body, los IDs
    resultantes nunca colisionan. Determinista: semilla = label + id original.
    """
    old = el.get("id", "noid")
    el["id"] = new_id(f"{label}:{old}")
    for child in el.get("elements", []):
        if isinstance(child, dict):
            _rehash_ids(child, label)


def load_elements(json_path, label):
    """Carga un array de elementos Elementor (header/footer) y re-hashea IDs."""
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


def check_elementor_target_version(ir, target_override="", allow_stale=False):
    target = target_override or ir.get("elementor_target")
    if not target:
        print("ERROR: IR inválido — el documento debe declarar 'elementor_target' (ej: '4.2' o '4.2.2')",
              file=sys.stderr)
        sys.exit(2)

    schema_path = Path(__file__).resolve().parent / "elementor_schema.json"
    installed_version = "4.2.2"
    s_data = {}
    if schema_path.exists():
        try:
            s_data = json.loads(schema_path.read_text(encoding="utf-8"))
            installed_version = s_data.get("elementor_version", installed_version)
        except Exception:
            pass
    else:
        print("ERROR: falta elementor_schema.json — ejecutar primero "
              "pipeline/elementor_schema_probe.py (Novamira MCP)", file=sys.stderr)
        sys.exit(2)

    # Frescura del schema: un probe viejo puede ocultar un upgrade de Elementor.
    # Un escape (--allow-stale-schema) SIEMPRE deja rastro audible: nada de bypass silencioso.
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
                    print(msg)                          # stdout: visible para el agente
                    print(msg, file=sys.stderr)         # stderr: visible para el operador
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


IR_KINDS = ("header", "section", "footer")


def validate_ir(ir):
    """Contrato formal del IR (espejo ejecutable de pipeline/ir.schema.json).

    Falla con exit 2 ante IR estructuralmente inválido: mejor detenerse antes de
    compilar que producir un payload con forma inesperada. Stdlib puro.
    """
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
               target_override="", allow_stale=False):
    check_elementor_target_version(ir, target_override, allow_stale=allow_stale)
    validate_ir(ir)

    body = [compile_section(s, i, boxed_width)
            for i, s in enumerate(ir["sections"])]

    elements = []
    if header_path:                       # merge mecánico (anti-V1)
        elements += load_elements(header_path, "header")
    elements += body
    if footer_path:
        elements += load_elements(footer_path, "footer")
    return elements


def default_page_settings():
    """_elementor_page_settings como estructura PHP-array serializable (L24)."""
    return {"hide_title": "yes"}


def inject_deploy_marker(elements, marker):
    """Inyecta el marcador ALT de despliegue en el primer widget image cuyo
    src/alt sugiera logo o hero (R24). Devuelve True si lo inyectó."""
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
                    help="Marcador ALT único de despliegue (ej. s2e-v7-home). Se inyecta "
                         "en el alt del logo/hero de forma determinista (R24); E4.5 lo verifica por HTTP.")
    ap.add_argument("--asset-base", default="",
                    help="Base URL para normalizar src relativos (ej. https://sitio/wp-content/uploads/s2e/)")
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

    elements = compile_ir(ir, args.boxed_width, args.header, args.footer,
                          target_override=args.elementor_target,
                          allow_stale=args.allow_stale_schema)

    if args.deploy_marker:
        if inject_deploy_marker(elements, args.deploy_marker):
            print(f"OK deploy-marker: alt=\"{args.deploy_marker}\" inyectado en logo/hero (R24)")
        else:
            print(f"ERROR: --deploy-marker '{args.deploy_marker}' no encontró widget image "
                  "de logo/hero. Declara el alt en el IR y recompila.", file=sys.stderr)
            sys.exit(2)

    out = Path(args.output)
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
