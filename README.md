<div align="center">

# ⚡ `stitch2elementor` (v32.0.0)

### **Puente Determinista Triple-Modo: Google Stitch / HTML ➔ WordPress Elementor v4 (Modo E-Fiel & Modo C) & Web Estática (Modo S)**

[![Floydia Project](https://img.shields.io/badge/Powered%20By-Floydia-00E676.svg?style=for-the-badge&logoColor=white&labelColor=18181b)](https://floydia.site)
[![Version](https://img.shields.io/badge/version-32.0.0-00e676.svg?style=for-the-badge&labelColor=18181b)](CHANGELOG.md)
[![Novamira MCP](https://img.shields.io/badge/Novamira%20MCP-SSOT%20Native-00bcd4.svg?style=for-the-badge&logo=wordpress&logoColor=white&labelColor=18181b)](https://github.com/floydiamarkv-byte/stitch2elementor)
[![Elementor v4.4](https://img.shields.io/badge/Elementor-Flexbox%20%26%20Grid%20v4.4-ff6d00.svg?style=for-the-badge&logo=elementor&logoColor=white&labelColor=18181b)](https://elementor.com)
[![License](https://img.shields.io/badge/License-MIT-a855f7.svg?style=for-the-badge&labelColor=18181b)](LICENSE)

</div>

---

## 📌 Arquitectura General (v32.0.0)

`stitch2elementor` desacopla la **orquestación del agente IA** de la **compilación determinista del AST**, eliminando alucinaciones de esquema, pérdida de estilos responsivos y corrupción de comillas en WordPress Elementor 4.2–4.4+:

- **Modo E-Fiel (HTML/CSS → Elementor v4 editable)**:
  1. `pipeline/probe_computed.py`: captura en Playwright (CT114 `ws://192.168.1.238:3000/playwright` o Chromium local) el CSS computado agrupado por ancestro (`by_scoped`) y las reglas declaradas vía **CDP `CSS.getMatchedStylesForNode`** (`clamp()`, `var(--*)`, `:hover`, `:focus`, `::before`/`::after` y detección `.elementor-motion-effects-layer`).
  2. `pipeline/extract_ir.py`: construye el IR JSON preservando HTML inline rico (`<strong>`, `<span>`, `<p><a>`), paddings con lados `0px`, deltas móviles (`375px`/`390px`) y cajas/botones.
  3. `pipeline/compile_ir_to_elementor.py`: emite contenedores Flexbox/Grid (`elType: "container"`) con IDs `uuid5`, widgets atómicos editables (`heading`, `text-editor`, `image`, `button`, `divider`), enlace de tokens globales (`--brandbook` → `__globals__`), hover nativo y columnas proporcionales (`_element_width: "custom"`).
  4. `pipeline/lint_elementor_json.py`: compuerta obligatoria `E1`–`E20` (`exit 0` requerido antes de desplegar).
- **Modo C (Clon Exacto Elementor → Elementor)**:
  - `pipeline/clone_elementor_doc.py` copia `_elementor_data`, `_elementor_page_settings` (array PHP), plantilla y activos en una sola transacción vía Novamira MCP, verificado por `pipeline/verify_parity.py` (diff global y por franjas de 600 px ≤ 1.0 %).
- **Modo S (Sitio Estático sin CMS)**:
  - `pipeline/build_static.py` + `pipeline/asset_matrix.py` + despliegue FTPS verificado.

---

## 🚀 Inicio Rápido (CLI)

```bash
# E0: Re-probear schema real de Elementor y abilities Novamira (R25 <= 14 días)
python3 pipeline/elementor_schema_probe.py --client kuami

# E1c + E1: Capturar CSS computado/CDP y extraer IR fiel
python3 pipeline/probe_computed.py https://sitio.com/ -o ir/computed.json --viewports 1440x900,1024x768,768x1024,375x812
python3 pipeline/extract_ir.py fixtures/stitch_landing.html -o ir.json --pretty --computed ir/computed.json

# E2: Compilar a Flexbox/Grid Containers v4 con marcador ALT determinista
python3 pipeline/compile_ir_to_elementor.py ir.json -o page_elementor.json --elementor-target 4.4 --deploy-marker 's2e-v32-home' --page-settings

# E3: Compuerta Linter E1–E20
python3 pipeline/lint_elementor_json.py page_elementor.json --expect-marker 's2e-v32-home' --strict-v4

# E4.5 + E5: Verificación post-purga y Único Certificador en CT114
python3 pipeline/purge_and_verify.py https://sitio.com/ --marker 'alt="s2e-v32-home"' --report purge_report.json
S2E_PLAYWRIGHT_WS="ws://192.168.1.238:3000/playwright" node pipeline/qa_assertions.js https://sitio.com/ qa/home

# C4: Paridad visual por franjas de 600 px
python3 pipeline/verify_parity.py --source https://sitio.com/origen/ --target https://sitio.com/stage/ --viewports 1440x900,375x812 --out qa/parity
```

---

## 🧪 Autotests Deterministas

Antes de cualquier despliegue o release, ambas suites deben devolver `exit 0`:

```bash
python3 tests/selftest.py
python3 tests/contract_test.py
```

---

## 🛡️ Gobernanza y Seguridad

1. **Novamira MCP como SSOT único**: toda administración WordPress ocurre vía `novamira-mcp` (`execute-php`, `run-wp-cli`, `read-file`, `write-file`, `create-upload-link`, `check-design`).
2. **Transporte Out-of-Band (R23)**: payloads en `wp-content/uploads/s2e_payloads/` protegidos con `.htaccess` (`Deny from all` + `php_flag engine off`) e inyectados con validación SHA-256 (`pipeline/deploy_elementor.php`) y `wp_slash()`.
3. **Regla del Único Certificador (R22)**: ningún despliegue se cierra sin PNGs en CT114 (`375x812` y `1440x900`), sus hashes SHA-256, JSON de aserciones en `PASS` e inspección visual real.
