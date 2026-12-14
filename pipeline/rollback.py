#!/usr/bin/env python3
"""
rollback.py — stitch2elementor v29 · Rollback determinista de un deploy Elementor.

No ejecuta nada por sí solo: valida el respaldo y emite la secuencia exacta de
comandos que el agente debe ejecutar vía Novamira MCP. La decisión humana sigue
en §10.2 del skill; este script elimina el error de transcripción, no la compuerta.

Uso:
    python3 pipeline/rollback.py --post-id 123 --backup s2e_backups/home-20260819.json
    python3 pipeline/rollback.py --post-id 123 --backup x.json --marker 'alt="s2e-v7-home"' --json

Exit codes: 0 plan emitido · 1 respaldo inválido · 3 mal uso
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path

MAX_BYTES = 8 * 1024 * 1024


def load_backup(path: Path):
    """Devuelve (payload, error). Acepta lista de elementos o dict con 'elements'."""
    if not path.is_file():
        return None, f"no existe {path}"
    if path.stat().st_size > MAX_BYTES:
        return None, f"respaldo demasiado grande ({path.stat().st_size} bytes)"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return None, f"JSON inválido: {exc}"
    if isinstance(data, dict):
        data = data.get("elements", data)
    if not isinstance(data, list) or not data:
        return None, "el respaldo no es una lista de elementos no vacía"
    for i, el in enumerate(data[:50]):
        if not isinstance(el, dict) or "elType" not in el:
            return None, f"elemento {i} sin 'elType' — no parece _elementor_data"
    return data, None


def build_plan(post_id, backup_path, payload, marker, css_hash=""):
    sha = hashlib.sha256(backup_path.read_bytes()).hexdigest()
    steps = [
        {"n": 0, "stage": "PRE",
         "action": "verificar respaldo",
         "detail": f"SHA256 {sha} · {len(payload)} elementos raíz"},
        {"n": 1, "stage": "E4.0",
         "action": "respaldo del estado actual antes de tocar nada",
         "tool": "novamira/run-wp-cli",
         "command": f"wp post meta get {post_id} _elementor_data --format=json",
         "save_to": f"s2e_backups/{post_id}-pre-rollback.json"},
        {"n": 2, "stage": "ROLLBACK",
         "action": "restaurar _elementor_data con wp_slash()",
         "tool": "novamira/execute-php",
         "php": ("$path = ABSPATH . 'wp-content/uploads/s2e_payloads/"
                 f"rollback-{post_id}.json'; "
                 "$json = file_get_contents($path); "
                 # guard anti doble-escape (wp_slash sobre un JSON ya escapado corrompe)
                 "if (json_decode($json) === null) { return 'ABORT: el respaldo no es JSON válido'; } "
                 "update_post_meta(" + str(int(post_id)) + ", '_elementor_data', wp_slash($json)); "
                 "$stored = get_post_meta(" + str(int(post_id)) + ", '_elementor_data', true); "
                 "return json_decode($stored) === null ? 'ABORT: escritura corrupta' : 'ok';"),
         "payload_target": f"wp-content/uploads/s2e_payloads/rollback-{post_id}.json"},
        {"n": 3, "stage": "R14",
         "action": "purgar CSS compilado de Elementor (antes de object/page cache)",
         "tool": "novamira/run-wp-cli", "command": "wp elementor flush-css"},
        {"n": 4, "stage": "R14",
         "action": "purgar object cache",
         "tool": "novamira/run-wp-cli", "command": "wp cache flush"},
        {"n": 5, "stage": "R14",
         "action": "purgar Element Caching v4.4 y page cache del hosting (Endurance/Bluehost)",
         "tool": "novamira/execute-php",
         "php": (f"delete_post_meta({int(post_id)}, '_elementor_css'); "
                 f"delete_post_meta({int(post_id)}, '_elementor_element_cache'); "
                 "if (class_exists('Endurance_Page_Cache')) { "
                 "$cls = 'Endurance_Page_Cache'; "
                 "foreach (['instance', 'get_instance'] as $f) { "
                 "if (method_exists($cls, $f)) { $o = call_user_func([$cls, $f]); break; } } "
                 "if (!isset($o) || !is_object($o)) { $o = new $cls(); } "
                 "foreach (['purge_cdn', 'purge_all'] as $m) { "
                 "if (is_object($o) && method_exists($o, $m)) { $o->$m(); return 'endurance_' . $m; } } "
                 "if (method_exists($cls, 'schedule_purge_all')) { "
                 "call_user_func([$cls, 'schedule_purge_all']); return 'endurance_scheduled'; } "
                 "return 'endurance_presente_sin_metodo'; } "
                 "return 'endurance_absent';")},
    ]
    if css_hash:
        steps.append({"n": 6, "stage": "R13",
                      "action": "restaurar la versión previa del CSS maestro",
                      "detail": f"volver a enlazar styles.css?v={css_hash} en el payload restaurado"})
    steps.append({"n": len(steps), "stage": "E4.5",
                  "action": "verificar por HTTP que lo servido es el respaldo",
                  "tool": "shell",
                  "command": ("python3 pipeline/purge_and_verify.py <URL> "
                              f"--marker '{marker}' --report purge_report_rollback.json"
                              if marker else
                              "python3 pipeline/purge_and_verify.py <URL> --report purge_report_rollback.json")})
    steps.append({"n": len(steps), "stage": "CIERRE",
                  "action": "documentar en journal y reportar al operador",
                  "detail": "incluir SHA256 del respaldo aplicado y el resultado de E4.5"})
    return {"post_id": int(post_id), "backup": str(backup_path), "backup_sha256": sha,
            "elements": len(payload), "marker": marker or None, "steps": steps}


def main():
    ap = argparse.ArgumentParser(description="Plan de rollback determinista (no ejecuta red)")
    ap.add_argument("--post-id", type=int, required=True)
    ap.add_argument("--backup", required=True, help="JSON de respaldo (_elementor_data)")
    ap.add_argument("--marker", default="", help='marcador ALT a verificar, ej. alt="s2e-v7-home"')
    ap.add_argument("--css-hash", default="", help="hash del CSS maestro previo, si se desplegó uno")
    ap.add_argument("--json", action="store_true", help="salida JSON")
    args = ap.parse_args()

    backup = Path(args.backup)
    payload, err = load_backup(backup)
    if err:
        print(f"ERROR: respaldo no usable — {err}", file=sys.stderr)
        sys.exit(1)

    plan = build_plan(args.post_id, backup, payload, args.marker, args.css_hash)
    if args.json:
        print(json.dumps(plan, ensure_ascii=False, indent=2))
    else:
        print(f"PLAN DE ROLLBACK · post {plan['post_id']} · {plan['elements']} elementos "
              f"· sha256 {plan['backup_sha256'][:16]}…")
        for st in plan["steps"]:
            print(f"  [{st['n']}] {st['stage']:<8} {st['action']}")
            for key in ("command", "detail", "save_to"):
                if st.get(key):
                    print(f"        {key}: {st[key]}")
        print("\nNingún paso se ejecutó: el agente los aplica vía Novamira con confirmación humana (§10.2).")
    sys.exit(0)


if __name__ == "__main__":
    main()
