#!/usr/bin/env python3
"""
clone_elementor_doc.py — stitch2elementor v30 · Modo C (traducción exacta)

Copia un documento Elementor real (post origen) a una página de PRUEBA
(post destino) reproduciendo su estructura de datos, no una reconstrucción
heurística desde HTML. Elementor regenera el CSS del destino a partir de los
mismos datos, por lo que el resultado es idéntico por construcción.

Qué copia además de `_elementor_data`:
  - `_elementor_page_settings` (custom CSS, layout, condiciones)
  - `_wp_page_template` (p. ej. elementor_canvas)
  - `_elementor_edit_mode`, `_elementor_template_type`, `_elementor_version`
  - `_elementor_page_assets`

Seguridad: no imprime secretos, no contiene credenciales. La ejecución remota
se delega a un runner RPC ya existente (p. ej. `SCRIPTS/novamira_rpc.py`).

Uso:
    # 1) Generar el PHP y revisarlo (no toca el servidor)
    python3 pipeline/clone_elementor_doc.py --source-id 21 --target-id 4953 --php-out clone.php

    # 2) Ejecutarlo por RPC (requiere preflight y aprobación humana)
    python3 pipeline/clone_elementor_doc.py --source-id 21 --target-id 4953 \
        --execute --client kuamikiachi --rpc SCRIPTS/novamira_rpc.py --json

Exit codes: 0 PASS (datos iguales) · 1 FAIL · 2 mal uso / runner ausente.
"""

import argparse
import json
import subprocess
import sys
import uuid
from pathlib import Path

PHP_TEMPLATE = r"""<?php
$src = {src};
$dst = {dst};
$raw = get_post_meta($src, '_elementor_data', true);
$data = json_decode($raw, true);
if (!is_array($data)) {{ return ['error' => 'origen sin _elementor_data válido']; }}

$ps = get_post_meta($src, '_elementor_page_settings', true);
if (!is_array($ps)) {{ $ps = []; }}

$saved = false;
if (class_exists('\Elementor\Plugin') && \Elementor\Plugin::$instance->documents->get($dst)) {{
    $doc = \Elementor\Plugin::$instance->documents->get($dst);
    $doc->save(['elements' => $data, 'settings' => $ps]);
    $saved = true;
}} else {{
    update_post_meta($dst, '_elementor_data', wp_slash(wp_json_encode($data)));
    // L7/L24 (#vetado): _elementor_page_settings DEBE ser array PHP, nunca string JSON
    update_post_meta($dst, '_elementor_page_settings', $ps);
}}

// Limpiar CSS compilado y Element Caching v4.4 en el destino antes de regenerar
delete_post_meta($dst, '_elementor_css');
delete_post_meta($dst, '_elementor_element_cache');

foreach (['_wp_page_template', '_elementor_edit_mode', '_elementor_template_type',
          '_elementor_version', '_elementor_page_assets'] as $k) {{
    $v = get_post_meta($src, $k, true);
    if ($v !== '' && $v !== false) {{ update_post_meta($dst, $k, $v); }}
}}

{robots}
if (class_exists('\Elementor\Plugin')) {{
    \Elementor\Plugin::$instance->files_manager->clear_cache();
}}
$now = json_decode((string) get_post_meta($dst, '_elementor_data', true), true);
$up = wp_upload_dir();
$css = trailingslashit($up['basedir']) . 'elementor/css/post-' . $dst . '.css';
return [
    'elements_eq' => ($now === $data),
    'top' => is_array($now) ? count($now) : -1,
    'bytes' => strlen((string) get_post_meta($dst, '_elementor_data', true)),
    'save_via_document' => $saved,
    'css_file' => file_exists($css),
];
"""


def build_php(src: int, dst: int, noindex: bool) -> str:
    robots = ("update_post_meta($dst, 'rank_math_robots', ['noindex','nofollow']);"
              if noindex else "")
    return PHP_TEMPLATE.format(src=src, dst=dst, robots=robots)


CLIENT_ALIASES = {"kuami": "kuamikiachi"}


def run_rpc(rpc: str, client: str, php: str, call_id: str) -> dict:
    client = CLIENT_ALIASES.get(client.strip().lower(), client.strip())
    review = {
        "attention": 7,
        "summary": "Clonar un documento Elementor real en la página de PRUEBA indicada",
        "call_id": call_id,
    }
    payload = {"code": php, "novamira_review": review}
    proc = subprocess.run(
        [sys.executable, rpc, client, "call", "novamira/execute-php",
         json.dumps(payload)],
        capture_output=True, text=True, timeout=300)
    out = (proc.stdout or "").strip()
    try:
        return json.loads(out)
    except json.JSONDecodeError:
        return {"success": False, "raw": out[:4000], "stderr": proc.stderr[:1000]}


def main() -> int:
    ap = argparse.ArgumentParser(description="Clona un documento Elementor (Modo C).")
    ap.add_argument("--source-id", type=int, required=True, help="ID del post Elementor origen")
    ap.add_argument("--target-id", type=int, required=True, help="ID de la página de PRUEBA destino")
    ap.add_argument("--noindex", action="store_true", help="Marcar el destino como noindex (recomendado en pruebas)")
    ap.add_argument("--php-out", help="Guardar el PHP generado en esta ruta y no ejecutar")
    ap.add_argument("--execute", action="store_true", help="Ejecutar por RPC (sin esto solo valida)")
    ap.add_argument("--client", default="", help="Cliente Novamira (p. ej. kuamikiachi)")
    ap.add_argument("--rpc", default="SCRIPTS/novamira_rpc.py", help="Runner RPC local")
    ap.add_argument("--json", action="store_true", help="Salida JSON")
    args = ap.parse_args()

    php = build_php(args.source_id, args.target_id, args.noindex)

    if args.php_out or not args.execute:
        if args.php_out:
            Path(args.php_out).write_text(php, encoding="utf-8")
        result = {"dry_run": True, "php": php if not args.php_out else f"escrito: {args.php_out}"}
        print(json.dumps(result, ensure_ascii=False, indent=2) if args.json else php)
        return 0

    if not args.client:
        print("ERROR: --execute requiere --client", file=sys.stderr)
        return 2
    if not Path(args.rpc).exists():
        print(f"ERROR: runner RPC no encontrado: {args.rpc}", file=sys.stderr)
        return 2

    resp = run_rpc(args.rpc, args.client, php, f"s2e-clone-{uuid.uuid4().hex[:12]}")
    rv = ((resp.get("data") or {}).get("return_value")) or {}
    ok = bool(rv.get("elements_eq"))
    if args.json:
        print(json.dumps(resp, ensure_ascii=False, indent=2))
    else:
        print(f"elements_eq={ok} top={rv.get('top')} bytes={rv.get('bytes')} "
              f"css={rv.get('css_file')} via_document={rv.get('save_via_document')}")
        if resp.get("state") == "pending_confirmation":
            print("PENDIENTE DE APROBACIÓN:", resp.get("dashboard_url", ""))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
