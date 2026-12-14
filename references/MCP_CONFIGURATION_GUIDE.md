# Guía de Configuración de MCP Servers para `stitch2elementor` (v32 — Novamira SSOT)

> **ADVERTENCIA DE SEGURIDAD**: NUNCA hagas commit de `mcp_config.json` ni escribas credenciales literales en archivos del proyecto. Usa siempre variables de entorno (`${VAR_NAME}`) cargadas desde el gestor de secretos del entorno.

## 1. Autoridad Única WordPress (`novamira-mcp`)

- **`novamira-mcp` (`@automattic/mcp-wordpress-remote` → `/wp-json/mcp/novamira`)** es la **única vía autorizada (SSOT)** para administrar WordPress y Elementor.
- Los servidores legacy están **TERMINANTEMENTE PROHIBIDOS** (INV-1 / Lección 35): no instales ni actives adaptadores Elementor de terceros; corrompen esquemas v4 y disparan bloqueos ModSecurity HTTP 406.

### Abilities Nativas Utilizadas por el Pipeline
| Ability | Rol en `stitch2elementor` |
|---|---|
| `mcp-adapter-discover-abilities` | Descubrimiento dinámico en `E0` y `pipeline/elementor_schema_probe.py` |
| `novamira/execute-php` | Sonda de schema/Kit (`R25`), clon exacto Modo C y purga `Endurance_Page_Cache` (`R14`) |
| `novamira/run-wp-cli` | Respaldo `E4.0`, inyección OOB `s2e_deploy()`, `wp elementor flush-css` y `wp cache flush` |
| `novamira/read-file` / `novamira/write-file` | Verificación `.htaccess` en `s2e_payloads/` y escritura de CSS maestro (`R13`) |
| `novamira/create-upload-link` | Subida HTTP PUT directa de payloads grandes y activos WebP (`R8`/`R23`) sin WAF 406 |
| `check-design` / `get-active-design` | Compuerta opcional `E3.5` (Novamira Pro) para validar tokens contra el diseño activo |

## 2. Instalación del Adaptador Remoto

```bash
npm install -g @automattic/mcp-wordpress-remote
```

## 3. Variables de Entorno Requeridas

- `S2E_NOVAMIRA_API_URL`: `https://tu-dominio.com/wp-json/mcp/novamira`
- `S2E_WP_USER`: usuario dedicado con Application Password habilitada
- `S2E_NOVAMIRA_APP_PASS`: Application Password de WordPress (`${S2E_NOVAMIRA_APP_PASS}`)
- `S2E_PLAYWRIGHT_WS`: runner Playwright canónico en Proxmox CT114 (`ws://192.168.1.238:3000/playwright`)

## 4. Plantilla `mcp_config.json`

Consulta `mcp_config.example.json` en la raíz del skill. Mantén deshabilitados los MCPs ajenos a la sesión activa para reducir ruido de herramientas.
