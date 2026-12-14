#!/usr/bin/env python3
"""
elementor_schema_probe.py — stitch2elementor v32 · Introspección Real de Elementor y Novamira MCP.

Consulta la instalación real de WordPress exclusivamente vía Novamira MCP:
  1. Descubre dinámicamente las abilities activas (`mcp-adapter-discover-abilities`),
     detectando soporte nativo para `execute-php`, `run-wp-cli`, `create-upload-link`,
     `check-design` y `get-active-design` (gate E3.5).
  2. Ejecuta sonda PHP (`novamira/execute-php`) de solo lectura para obtener:
     - `ELEMENTOR_VERSION` y `ELEMENTOR_PRO_VERSION`
     - Whitelist real de `widget_types` registrados
     - Tokens globales del Kit activo (`system_colors`, `custom_colors`, `system_typography`)

Seguridad (Regla 4 AGENTS.md): prohibido parsear `.env` a mano con `split("=")`;
usa `SCRIPTS/env_loader.py` o variables de entorno limpias, y nunca imprime secretos.

Uso:
    python3 pipeline/elementor_schema_probe.py --client kuami [--dry-run]
    S2E_NOVAMIRA_API_URL=https://sitio.com/wp-json/mcp/novamira S2E_NOVAMIRA_APP_PASS=... \
        python3 pipeline/elementor_schema_probe.py [--dry-run]

Exit codes: 0 OK · 1 fallo de red/RPC · 2 Elementor ausente · 3 credenciales/uso inválido.
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path

PACKAGE_ROOT = Path(__file__).resolve().parent.parent


def _find_workspace_root() -> Path:
    for anc in [PACKAGE_ROOT, *PACKAGE_ROOT.parents]:
        if (anc / "SCRIPTS" / "env_loader.py").exists():
            return anc
    return PACKAGE_ROOT.parent.parent.parent


WORKSPACE_ROOT = _find_workspace_root()

SCHEMA_TARGETS = [str(PACKAGE_ROOT / "pipeline" / "elementor_schema.json")]
for _extra in os.environ.get("S2E_SCHEMA_TARGETS", "").split(os.pathsep):
    if _extra.strip():
        SCHEMA_TARGETS.append(_extra.strip())

CLIENT_MAP = {
    "kuami": ("https://kuamikiachi.org", "S17_CLIENT3_KUAMIKIACHI"),
    "kuamikiachi": ("https://kuamikiachi.org", "S17_CLIENT3_KUAMIKIACHI"),
    "wattsaver": ("https://wattsaver.com", "S17_CLIENT4_WATTSAVER"),
    "coquita": ("https://coquita.site", "S17_CLIENT6_CCROCHET"),
    "gabriela": ("https://gabrielayejo.com", "S17_CLIENT7_GYEJO"),
    "floydia": ("https://floydia.site", "S17_CLIENT1_FLOYDIA"),
}

PHP_PROBE = r"""
if (!class_exists('\Elementor\Plugin')) {
    return ['error' => 'Elementor plugin class not found'];
}
$plugin = \Elementor\Plugin::$instance;
$widgets_manager = $plugin->widgets_manager;
$widget_types = array_keys($widgets_manager->get_widget_types());
sort($widget_types);

$kit_id = (int) get_option('elementor_active_kit');
$kit_colors = [];
$kit_typo = [];
if ($kit_id > 0) {
    $kit_settings = get_post_meta($kit_id, '_elementor_page_settings', true);
    if (is_array($kit_settings)) {
        foreach (['system_colors', 'custom_colors'] as $ck) {
            if (!empty($kit_settings[$ck]) && is_array($kit_settings[$ck])) {
                foreach ($kit_settings[$ck] as $item) {
                    if (is_array($item) && !empty($item['_id'])) {
                        $kit_colors[] = [
                            'id' => (string) $item['_id'],
                            'title' => (string) ($item['title'] ?? ''),
                            'color' => (string) ($item['color'] ?? ''),
                        ];
                    }
                }
            }
        }
        foreach (['system_typography', 'custom_typography'] as $tk) {
            if (!empty($kit_settings[$tk]) && is_array($kit_settings[$tk])) {
                foreach ($kit_settings[$tk] as $item) {
                    if (is_array($item) && !empty($item['_id'])) {
                        $kit_typo[] = [
                            'id' => (string) $item['_id'],
                            'title' => (string) ($item['title'] ?? ''),
                            'font_family' => (string) ($item['typography_font_family'] ?? ''),
                        ];
                    }
                }
            }
        }
    }
}

return [
    'elementor_version' => defined('ELEMENTOR_VERSION') ? ELEMENTOR_VERSION : 'unknown',
    'elementor_pro_version' => defined('ELEMENTOR_PRO_VERSION') ? ELEMENTOR_PRO_VERSION : null,
    'active_kit_id' => $kit_id,
    'widget_types_count' => count($widget_types),
    'widget_types' => $widget_types,
    'kit_globals' => [
        'colors' => $kit_colors,
        'typography' => $kit_typo,
    ],
];
"""


def _load_clean_env() -> dict:
    """Carga variables usando SCRIPTS/env_loader.py (prohibido parsear .env con split manual)."""
    env = {}
    scripts_dir = WORKSPACE_ROOT / "SCRIPTS"
    if (scripts_dir / "env_loader.py").exists():
        sys.path.insert(0, str(scripts_dir))
        try:
            from env_loader import load_env  # type: ignore
            env.update(load_env())
        except Exception:
            pass
    for k, v in os.environ.items():
        if v:
            env[k] = v
    return env


def resolve_endpoint(client: str) -> tuple[str, str, str]:
    env = _load_clean_env()
    if client:
        key = client.strip().lower()
        if key not in CLIENT_MAP:
            print(f"ERROR: cliente '{client}' desconocido (válidos: {', '.join(sorted(CLIENT_MAP))})",
                  file=sys.stderr)
            sys.exit(3)
        default_domain, prefix = CLIENT_MAP[key]
        domain = (env.get(f"{prefix}_DOMAIN") or default_domain).rstrip("/")
        user = (env.get(f"{prefix}_NOVAMIRA_USER")
                or env.get(f"{prefix}_USER")
                or env.get(f"{prefix}_WP_USER")
                or "")
        pwd = env.get(f"{prefix}_NOVAMIRA_APLIC_PASS") or env.get(f"{prefix}_PASS") or ""
        if not (user and pwd):
            print(f"ERROR: faltan credenciales en env_loader para '{client}' ({prefix})", file=sys.stderr)
            sys.exit(3)
        return f"{domain}/wp-json/mcp/novamira", user, pwd

    api_url = (env.get("S2E_NOVAMIRA_API_URL") or "").strip()
    user = (env.get("S2E_WP_USER") or "admin").strip()
    pwd = (env.get("S2E_NOVAMIRA_APP_PASS") or "").strip()
    if not api_url or not pwd:
        print("ERROR: definí --client <sitio> o S2E_NOVAMIRA_API_URL y S2E_NOVAMIRA_APP_PASS.",
              file=sys.stderr)
        sys.exit(3)
    if "/wp-json/" not in api_url:
        api_url = api_url.rstrip("/") + "/wp-json/mcp/novamira"
    return api_url, user, pwd


class NovamiraSession:
    """Cliente JSON-RPC directo sobre HTTP/SSE hacia Novamira MCP (compatible con WAF Bluehost)."""

    def __init__(self, endpoint: str, user: str, pwd: str):
        self.endpoint = endpoint
        self.user = user
        self.pwd = pwd
        self.sid = None
        self.seq = 0

    def _rpc(self, method: str, params: dict) -> dict:
        self.seq += 1
        payload = {"jsonrpc": "2.0", "id": self.seq, "method": method, "params": params}
        with tempfile.NamedTemporaryFile(prefix="s2e_mcp_hdr_", delete=False) as tf:
            hdr_path = tf.name
        try:
            # Pasar usuario:clave por config stdin de curl (-K -) evita exponer secretos en argv/ps
            curl_cfg = f'user = "{self.user}:{self.pwd}"\n'
            cmd = [
                "curl", "-sS", "-m", "120", "-K", "-",
                "-H", "Content-Type: application/json",
                "-H", "Accept: application/json, text/event-stream",
            ]
            if self.sid:
                cmd += ["-H", f"Mcp-Session-Id: {self.sid}"]
            cmd += ["-D", hdr_path, "-X", "POST", self.endpoint, "-d", json.dumps(payload)]
            proc = subprocess.run(cmd, input=curl_cfg, capture_output=True, text=True, timeout=130)
            if proc.returncode != 0:
                raise RuntimeError(f"curl falló (exit {proc.returncode}): {proc.stderr[:240]}")
            try:
                for line in Path(hdr_path).read_text(encoding="utf-8", errors="replace").splitlines():
                    if line.lower().startswith("mcp-session-id:"):
                        self.sid = line.split(":", 1)[1].strip()
            except OSError:
                pass
            body = proc.stdout.strip()
            if body.startswith("event:") or body.startswith("data:"):
                data_lines = [ln[5:].strip() for ln in body.splitlines() if ln.startswith("data:")]
                body = data_lines[-1] if data_lines else body
            return json.loads(body)
        finally:
            try:
                os.unlink(hdr_path)
            except OSError:
                pass

    def initialize(self):
        self._rpc("initialize", {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "s2e-schema-probe", "version": "32.0.0"},
        })

    def call_tool(self, tool_name: str, arguments: dict) -> dict:
        resp = self._rpc("tools/call", {"name": tool_name, "arguments": arguments})
        if "error" in resp:
            raise RuntimeError(f"RPC error en {tool_name}: {resp['error']}")
        res = resp.get("result") or {}
        if res.get("isError"):
            raise RuntimeError(f"Tool error en {tool_name}: {res}")
        texts = [c.get("text", "") for c in (res.get("content") or []) if c.get("type") == "text"]
        joined = "\n".join(texts).strip()
        return json.loads(joined) if joined else {}


def summarize_abilities(discovered: dict) -> dict:
    raw_list = discovered.get("abilities") if isinstance(discovered, dict) else []
    if not isinstance(raw_list, list):
        raw_list = []
    names = sorted({str(a.get("name") or "").strip() for a in raw_list if isinstance(a, dict) and a.get("name")})

    def has_any(*candidates):
        return any(c in names or f"novamira/{c}" in names for c in candidates)

    return {
        "total_discovered": len(names),
        "execute_php": has_any("execute-php"),
        "run_wp_cli": has_any("run-wp-cli"),
        "write_file": has_any("write-file"),
        "read_file": has_any("read-file"),
        "create_upload_link": has_any("create-upload-link"),
        "check_design": has_any("check-design"),
        "get_active_design": has_any("get-active-design"),
        "abilities": names,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Introspecciona Elementor y abilities de Novamira MCP.")
    parser.add_argument("--client", default="",
                        help="Alias de cliente en env_loader (ej. kuami, kuamikiachi, wattsaver, gabriela)")
    parser.add_argument("--out", default="",
                        help="Ruta opcional adicional donde guardar elementor_schema.json")
    parser.add_argument("--dry-run", action="store_true",
                        help="Muestra el schema generado por stdout sin escribir en disco")
    args = parser.parse_args()

    endpoint, user, pwd = resolve_endpoint(args.client)
    site_host = endpoint.split("/wp-json/")[0]
    print(f"[*] Conectando a Novamira MCP en {site_host} ...")

    try:
        sess = NovamiraSession(endpoint, user, pwd)
        sess.initialize()
        discovered = {}
        try:
            discovered = sess.call_tool("mcp-adapter-discover-abilities", {})
        except Exception:
            discovered = {}
        abilities_info = summarize_abilities(discovered)

        outer = sess.call_tool("mcp-adapter-execute-ability", {
            "ability_name": "novamira/execute-php",
            "parameters": {
                "code": PHP_PROBE,
                "novamira_review": {
                    "attention": 1,
                    "summary": "Introspección de solo lectura de versión Elementor, widgets registrados y tokens del Kit activo (R25)",
                    "call_id": f"s2e-probe-{uuid.uuid4().hex[:12]}",
                },
            },
        })
        data = ((outer.get("data") or {}).get("return_value")) if isinstance(outer, dict) else {}
        if not isinstance(data, dict):
            data = {}
    except Exception as exc:
        sys.stderr.write(f"ERROR al introspeccionar Elementor vía Novamira MCP: {exc}\n")
        return 1

    if data.get("error"):
        sys.stderr.write(f"ERROR remoto: {data['error']}\n")
        return 2

    version = data.get("elementor_version", "unknown")
    pro_version = data.get("elementor_pro_version")
    widget_types = data.get("widget_types") or []
    if not widget_types:
        sys.stderr.write("ERROR: No se obtuvieron widget_types de Elementor.\n")
        return 2

    print(f"[✓] Elementor detectado: {version}" + (f" (Pro: {pro_version})" if pro_version else ""))
    print(f"[✓] Widgets registrados: {len(widget_types)}")
    print(f"[✓] Abilities Novamira descubiertas: {abilities_info['total_discovered']} "
          f"(create-upload-link={abilities_info['create_upload_link']}, "
          f"check-design={abilities_info['check_design']})")

    schema = {
        "_version_comment": f"Auto-generated by elementor_schema_probe.py v32 from live Elementor {version}",
        "elementor_version": version,
        "elementor_pro_version": pro_version,
        "probed_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "id_pattern": "^[a-f0-9]{7,8}$",
        "allowed_elTypes": ["container", "section", "column", "widget"],
        "allowed_widgetTypes": widget_types,
        "novamira_abilities": {
            k: v for k, v in abilities_info.items() if k != "abilities"
        },
        "kit_globals": data.get("kit_globals") or {"colors": [], "typography": []},
        "root_container_rules": {
            "boxed_width_min_px": 1140,
            "boxed_width_max_px": 1440,
        },
        "dimension_rules_R4": {
            "logo_height_px": {"min": 36, "max": 56},
        },
    }

    if args.dry_run:
        print(json.dumps(schema, indent=2, ensure_ascii=False))
        return 0

    targets = list(SCHEMA_TARGETS)
    if args.out:
        targets.append(args.out)

    for target in targets:
        p = Path(target)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(schema, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"[✓] Schema actualizado en: {p}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
