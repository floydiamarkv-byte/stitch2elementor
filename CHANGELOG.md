# Changelog

All notable changes to the `stitch2elementor` skill are documented here.

---

## [32.0.0] - 2026-12-14 — FIDELIDAD DE DISEÑADOR CDP, NOVAMIRA NATIVO Y ROUND-TRIP ELEMENTOR 4.4.3

> Auditoría integral extremo a extremo con pruebas reales sobre `kuamikiachi.org` (Elementor 4.4.3 / Pro 4.4.2, 80 abilities Novamira) y runner Playwright Proxmox CT114.

### Corregido (P0 — Pérdida de contenido, layout y estabilidad PHP/QA)
- **S2E-01 (`extract_ir.py`)**: preservación completa de texto inline y enlaces dentro de `<p>`, `<h1..h6>`, `<blockquote>` y `<li>` (`full_text()` + `rich_inline_html()`). Corrige la pérdida silenciosa de `<p><a href="/privacidad">Privacidad</a></p>` y énfasis `<strong>`/`<span>`.
- **S2E-02 (`extract_ir.py`)**: preservación de `padding` cuando uno o más lados valen `0px` (`padding: 48px 0` ya no se descarta por evaluar `0.0` como falso).
- **S2E-03 (`probe_computed.py` + `extract_ir.py`)**: indexación contextual por ancestro (`by_scoped`: `ancestro.clase>tag|clases`) y blindaje de `by_tag`, eliminando la contaminación `object-fit: cover` de `.card img` hacia el logo del header y de párrafos del cuerpo hacia el footer.
- **S2E-04 (`extract_ir.py`)**: resolución dinámica de viewports móviles (`<=480px`, soportando `375x812` y `390x844`) y tablet (`<=1024px`), aplicando `typography_font_size_mobile` en widgets `heading`/`text-editor` (antes código muerto en contenedores).
- **S2E-05 (`clone_elementor_doc.py`, `rollback.py`, `purge_and_verify.py`)**: `_elementor_page_settings` se guarda como array PHP nativo en la rama fallback de Modo C (cumpliendo L7/L24); `rollback.py` usa reflexión segura sobre `Endurance_Page_Cache` (evita Fatal Error estático en PHP 8.3) e invalida `_elementor_element_cache` (Elementor 4.4); `purge_and_verify.py` acepta `?v=` y `?ver=`.
- **S2E-06 (`qa_assertions.js`, `probe_computed.py`, `verify_parity.py`)**: resolución ascendente de `playwright-core` a prueba de symlinks, soporte nativo `--ws` / `S2E_PLAYWRIGHT_WS` hacia CT114 (`ws://192.168.1.238:3000/playwright`) + fallback `/usr/bin/chromium`, SHA-256 por captura PNG y las 7 aserciones `#vetado` de la Regla del Único Certificador (acotando `logoSize` al header real y excluyendo iconos `.e-font-icon-svg` de `noGiantSVG`).

### Añadido (P1/P2 — Fidelidad CDP, Round-Trip y Gobernanza Novamira MCP)
- **S2E-07 (`probe_computed.py` + `compile_ir_to_elementor.py`)**: captura CDP `CSS.getMatchedStylesForNode` para expresiones fluidas `clamp()` (`unit: "custom"`), variables `var(--*)`, estados `:hover`/`:focus`, pseudo-elementos `::before`/`::after` (`custom_css` puntual) y guarda anti-solape `.elementor-motion-effects-layer`. Estilizado nativo completo de `w_button` (fondo, radio, padding, borde ghost y hover), columnas flex proporcionales (`_element_width: "custom"`) y enlace `--brandbook` a `__globals__`.
- **S2E-08 (`compile_ir_to_elementor.py`, `deploy_elementor.php`)**: normalización numérica sin floats `.0`, limpieza de `_elementor_element_cache` y aplicación opcional de `page_settings` array PHP en `deploy_elementor.php`, más test `T30` de round-trip simulando el re-guardado del editor Elementor (purga de claves `_ws_*`).
- **S2E-09 (`elementor_schema_probe.py`, `MCP_CONFIGURATION_GUIDE.md`, `contract_test.py`)**: soporte `--client`, integración con `env_loader` (cero parseo manual de `.env`), header `novamira_review`, descubrimiento dinámico de abilities (`create-upload-link`, `check-design`, `get-active-design`), captura de `kit_globals` del Kit activo y puerta `C5` que bloquea plantillas con MCPs deprecados.
- **S2E-10 (`selftest.py`, `SKILL.md`, `README.md`)**: flag `--schema` para que `T7` no mute `pipeline/elementor_schema.json` en disco; documentación unificada en `v32.0.0`.

### Verificado
- Re-probeo en vivo contra `kuamikiachi.org`: Elementor `4.4.3` (Pro `4.4.2`), `130` widgets, `80` abilities Novamira (`create-upload-link=True`, `check-design=True`), `15` colores y `16` tipografías globales del Kit.
- `tests/selftest.py`: **31/31 checks PASS (`exit 0`)**; `tests/contract_test.py`: **0 incumplimientos (`exit 0`)**.

---

## [31.0.0] - 2026-12-01 — MODO E-FIEL (CSS COMPUTADO) Y CRÍTICA EXTERNA

> Revisión de Neon sobre v30: el computado por nodo no basta para editar; hay que capturar
> reglas declaradas y medir por franjas. Se implementó lo viable ahora y se documentó el resto.

### Añadido
- **`pipeline/probe_computed.py`**: captura el CSS computado del render en N viewports
  (display, flex/grid, gap, padding, tipografía, color, fondo, posición) agrupado por firma de
  clases, por clase y por etiqueta; guarda deltas responsive. 214 firmas / 317 clases en la home real.
- **`extract_ir.py --computed`**: el IR obedece al render (grid real, gap, padding, tipografía,
  color, `layout_mobile`) en lugar de heurísticas.
- **Compilador**: emite `flex_gap`/`grid_gap`, `padding`, `typography_*` (tamaño, peso, line-height,
  letter-spacing, color) y overrides móviles.
- **`verify_parity.py`**: diff por franjas de 600 px (`--band-max`, default 1.0 %), espera
  `document.fonts.ready` y reporta la peor franja. Umbral de copia exacta: 0.1 % global + bandas.
- SKILL §8.5/§19: riesgos de Element Caching, dependencias del Kit, dynamic tags, colisiones de ID
  y límites del computado.

### Verificado
- Home real: `probe` → `extract --computed` → `compile` → `lint` = PASS (137 IDs, 0 errores).
- Paridad del clon: 0.000 % (1440) y 0.002 % (390), bandas sin desviación.
- `tests/selftest.py` 24/24; `tests/contract_test.py` 64 rutas · 29 comandos · 0 incumplimientos.

---

## [30.0.0] - 2026-12-01 — TRADUCCIÓN EXACTA (Modo C) Y PARIDAD MEDIDA

> Una página reconstruida desde HTML nunca fue idéntica: 5145 px vs 4723 px y solapes de fondo.
> La traducción exacta copia el documento Elementor y deja que Elementor regenere su CSS.

### Añadido
- **Modo C (§8.5)**: `pipeline/clone_elementor_doc.py` copia `_elementor_data`,
  `_elementor_page_settings`, `_wp_page_template`, `_elementor_edit_mode`,
  `_elementor_template_type`, `_elementor_version` y `_elementor_page_assets` de un documento
  origen a una página de prueba nueva y noindex; `files_manager->clear_cache()` regenera el CSS.
  Modo `--php-out` para revisar antes de ejecutar y `--execute` para desplegar por RPC.
- **`pipeline/verify_parity.py`**: mide estructura (contenedores/widgets/imágenes/enlaces),
  altura y diff de píxeles fullPage en varios viewports. Captura en estado estable y con
  contexto limpio por URL (reutilizar la pestaña producía un 4 % de diff falso).
- Puerta **C4** en la chuleta y en el checklist §13 (diff ≤0.5 %, Δaltura ≤ tolerancia,
  contadores en 0).
- §19 Lecciones de campo (L1–L9) y regla anti-grid: grid solo si el CSS computado dice `display:grid`.

### Verificado
- Clon de la home real: 0.000 % (1440) y 0.002 % (390), altura 4723 px idéntica,
  contadores idénticos → PASS.
- `tests/selftest.py` 24/24 PASS; `tests/contract_test.py` 62 rutas · 26 comandos · 0 incumplimientos.

### Notas
- `Uploads_Manager::get_file_path()` no existe en Elementor 4.4.2; se comprueba el CSS con `wp_upload_dir()`.
- Los fondos motion siguen fuera del alcance del Modo E: viven en `.elementor-motion-effects-layer`.

---

## [29.3.0] - 2026-11-22 — STAGE REAL EN PRODUCCIÓN (kuamikiachi.org) Y E20

> Primer despliegue del pipeline contra un WordPress vivo de cliente (WP 7.1.5, **Elementor 4.4.1**,
> Bluehost/Endurance, Novamira instalado). Lo que sigue salió de ejecutar, no de leer.

### Corregido
- **Imágenes con `src` relativo (P0 silencioso)**: el HTML de Stitch trae `assets/hero.webp` y el
  payload lo propagaba; en WordPress eso resuelve a `https://assets/…` y la imagen queda rota
  (detectado por E5 con 4 `brokenImages`). Nueva puerta **E20** y flag `--asset-base` que normaliza
  los `src` relativos al compilar.
- **CSS maestro nunca enlazado**: el linter validaba un `master.css` que el deploy no subía, así que
  la página renderizaba sin estilos. El flujo ahora exige subir la hoja a `uploads/` y enlazarla con
  `?ver=<mtime>` (el stage lo hizo con un mu-plugin scopeado al post).

### Aprendizajes de campo (documentados, no todos accionables por código)
- **Elementor 4.4.1 ≠ 4.2.2**: el schema del probe tenía 94 días; R25 lo bloqueó y se usó el bypass
  con WARNING audible. El desfase de versión es real y hay que re-probear en cada sitio.
- **`Endurance_Page_Cache::purge_all()` ya no existe**: es método no estático; la clase expone
  `purge_cdn`, `schedule_purge_all`, `scheduled_purge_all`. La llamada estática del skill falla con
  "Non-static method cannot be called statically".
- **Playwright remoto exige versión exacta**: servidor 1.64 vs cliente 1.59 ⇒ 428 "version mismatch".
  El QA debe correr con un cliente de la misma minor.
- **`X-Robots-Tag` sí, `wp_robots` no**: el meta lo reescribe un filtro posterior (aun con prioridad
  9999); la cabecera por `template_redirect` es la que manda para noindex.
- **Limitación conocida (no resuelta)**: el compilador apila los hijos de una sección; un
  `<div class="grid-bento">` con 3 tarjetas sale en una columna, no en rejilla.

---

## [29.2.0] - 2026-11-22 — SEGUNDA RONDA DE CRÍTICA (NEON) Y CICLO DE VIDA REAL

> La ronda 2 del diálogo externo refutó tres de mis arreglos con escenarios de ciclo de vida.
> Dos eran correctos y están implementados; uno era falso positivo y está razonado.

### Corregido (ciclo de vida)
- **`_ws_keep_row` no sobrevive al editor**: Elementor purga las claves `_ws_*` cuando un humano
  re-guarda la página, así que E11 habría fallado en un header sano tras la primera edición.
  Ahora el compilador añade además la clase `s2e-keep-row` y E11 acepta `row` con clave **o** clase.
- **Rollback sin guard de doble escape**: el PHP emitido ahora hace `json_decode` **antes** de
  `update_post_meta` y re-verifica **después**; si el respaldo ya venía escapado, aborta en vez de
  corromper el postmeta.

### Agregado
- **E18 (clases huérfanas, solo con `--css`)**: evalúa únicamente el espacio propio (`s2e-*`, `ws-*`
  y utilidades Tailwind) contra los selectores del CSS maestro. Criterio aportado por la crítica:
  no se evalúan clases de tema ni de plugins, así que no hay falsos positivos.
- **E19 (`!important` sobre propiedades editables)**: falla si una regla **base** fija `color` o
  `font-size` con `!important` (dentro de `@media` se permite: es ajuste de layout móvil).
- **Tests T18–T21** (22 checks): clase huérfana, `!important` base vs dentro de `@media`, y
  supervivencia de E11 al re-guardado.

### Rechazado (con razón)
- **«Prohibir ambas claves en todo nodo»**: los widgets **deben** llevar `_css_classes`; prohibirla en
  todos los nodos rechazaría cada widget correctamente estilizado. E17 es por tipo de nodo a propósito.

---

## [29.1.0] - 2026-11-22 — CORRECCIONES DE LA CRÍTICA EXTERNA (GEMINI NEON)

> Ronda 1 del diálogo externo (Neon) devolvió 4 huecos y una trampa de instrucción.
> Todo lo aceptado está implementado y probado; lo rechazado está razonado.

### Corregido
- **E11 apilaba todo en móvil (trampa real)**: forzar `flex_direction_mobile: column` en *todo* contenedor
  con hijos destruye el header (logo + hamburguesa), los pares de CTA y las filas de iconos. Ahora el IR
  puede declarar `keep_row_mobile: true`; el compilador emite `row` + marcador `_ws_keep_row`, y E11 solo
  acepta `row` cuando ese marcador existe.
- **E17 asimétrica**: además de rechazar `_css_classes` en contenedores, ahora rechaza `css_classes` en
  widgets (simétrico: cada tipo de nodo tiene su clave y el error inverso también se ignora en silencio).
- **Orden de purga documentado con CDN**: `wp elementor flush-css` → `wp cache flush` → page cache del
  hosting → **CDN** → verificación HTTP. Purgar el edge antes de regenerar CSS deja HTML cacheado apuntando
  a hojas viejas.
- **Alcance de `!important` (R15)**: solo overrides de layout móvil; prohibido fijar con `!important`
  propiedades que el editor humano tocará en Elementor.

### Agregado
- **`pipeline/rollback.py`**: valida el respaldo (estructura + SHA-256) y emite el plan de rollback
  determinista (respaldo del estado actual → `wp_slash` → purga en orden → verificación por marcador).
  No ejecuta red: el agente lo aplica vía Novamira con confirmación humana (§10.2).
- **Tests T15/T16/T17** (18 checks en total): E17 por tipo de nodo, E11 con y sin `keep_row_mobile`,
  y el plan de rollback.

### Rechazado (con razón)
- **E18 «clases huérfanas» contra el CSS maestro**: se evaluó y se descartó convertirlo en puerta. El
  payload mezcla clases del CSS maestro con clases del tema y de plugins; una comprobación así produce
  falsos positivos en cada página y convertiría un PASS en un exit 2 sistemático. Queda como riesgo
  declarado, no como gate ruidosa.

---

## [29.0.0] - 2026-11-22 — PARIDAD CON ELEMENTOR 4.2.2 Y CERTIFICACIÓN ÚNICA

> Origen: cuadernos NotebookLM de producción (`[WEB] NOVAMIRA` y `[WEB] STITCH2ELEMENTOR`,
> WordPress 7.0.4 / PHP 8.3.33 / Elementor 4.2.2 / Bluehost) cruzados con el código, más un
> diálogo externo de 4 rondas con Gemini Neon.

### Corregido (bloqueante para el render)
- **Las clases del HTML se perdían (P0)**: `extract_ir.py` capturaba `classes` por sección
  (`hero`, `features`, `site-header`) pero el compilador no emitía ninguna, así que el CSS maestro
  (R13), la especificidad móvil (R15) y el reset de Canvas (R16) apuntaban a clases inexistentes.
  Ahora el compilador las propaga con **la clave correcta por tipo de nodo** (Lección 26bis):
  `css_classes` en contenedores y `_css_classes` en widgets. Al revés se ignora en silencio.
- **`_elementor_page_settings` y `wp_slash()`** documentados como obligatorios en el flujo de deploy.
- **`elementor_schema_probe.py` portable**: sin URL de cliente ni credenciales embebidas; exige
  `S2E_NOVAMIRA_API_URL` y `S2E_NOVAMIRA_APP_PASS` (exit 3 si faltan).

### Agregado
- **Puerta E17**: rechaza `_css_classes` en un contenedor (error silencioso de Elementor 4.2.2).
- **Tests T13/T14**: verifican la propagación por tipo y que E17 bloquee el caso inverso (15 checks).
- **Preflight E0**: auditoría de `mu-plugins` legacy (renombrar a `.php.disabled`, nunca borrar) y
  limpieza de papelera para evitar slugs `-2`.
- **`.htaccess` obligatorio** en `s2e_payloads` (`Deny from all` + `php_flag engine off`).
- **Regla del Único Certificador** en E5: PNG + SHA-256 + JSON con `pass:true` en
  `horizontalOverflow`, `imagesLoaded`, `hamburgerMobile` y `contrastFallback`.
- **Endpoint canónico** Playwright: `ws://192.168.1.238:3000/playwright` (CT114).

### Nota de diseño
- El compilador **no emite `flex_gap`**: en Elementor 4.2.2 no produce variables CSS confiables.
  El gap se fija por regla CSS sobre la clase del contenedor.

---

## [28.0.0] - 2026-11-15 — PRODUCCIÓN VERIFICADA (CONTRATO DOC↔DISCO)

> Versión producida por auditoría de producción con crítica externa multi-modelo
> (5 canales API + diálogo web de 4 rondas) y verificación mecánica local.
> El criterio de esta release: **nada se declara hecho sin un exit code que lo pruebe.**

### Corregido (bloqueantes)
- **Rutas fantasma (P0)**: `SKILL.md` y los docs ordenaban `scripts/extract_ir.py`,
  `compile_ir_to_elementor.py`, `lint_elementor_json.py`, `asset_matrix.py`,
  `purge_and_verify.py`, `build_static.py` y `qa_assertions.js`, pero los archivos viven en
  `pipeline/`. Un agente que seguía la doc chocaba con "file not found" en la primera etapa.
  Alineadas 20+ referencias en prosa y en las tablas de comandos.
- **Cadena E1→E2 muerta (P0)**: E1 nunca emitía `elementor_target`, E2 lo exigía y abortaba con
  `exit 2`; no existía flag para proveerlo. Ahora E1 lo emite con precedencia
  `--elementor-target` > `elementor_schema.json#elementor_version` > sin resolver (warning,
  y E2 aborta: la versión del destino nunca se inventa).
- **`NameError: name 're' is not defined` (P0)**: el compilador v27 usaba `re.match` sin importar
  `re`; cualquier IR con un enlace/CTA tumbaba E2 con traceback. Detectado al ejecutar la etapa.
- **R17 declarada pero no implementada (P0)**: el compilador no escribía `container_type: "flex"`
  y el linter no lo verificaba, así que la regla "Flexbox Containers obligatorio" solo existía en
  prosa. Ahora el compilador lo emite y la nueva puerta **E16** rechaza contenedores sin él.
- **Bypass silencioso de R25 (P1)**: `--allow-stale-schema` saltaba la frescura del schema sin
  dejar rastro. Ahora emite `WARNING … R25 OMITIDO` por stderr (escape audible y auditable).

### Agregado
- **`tests/selftest.py`** — autotest funcional sobre `fixtures/stitch_landing.html`: 10 checks
  (exit codes reales, secciones semánticas, contenedores flex, linter PASS, IDs con patrón y
  únicos, determinismo byte a byte por uuid5, guardián de versión, aviso R25, E16 y E15).
- **`tests/contract_test.py`** — contrato documentación↔disco↔CLI: valida cada ruta entre backticks
  y cada comando `python3 <script> … --flag` contra el `--help` real del script. Convierte la
  deriva documental en `exit 1`.
- **`fixtures/stitch_landing.html`** — HTML Stitch sintético (sin datos de cliente) que cubre header,
  hero, grid de features, CTA y footer.
- **`docs/README.md`** reescrito como índice real del paquete.

- **`pipeline/ir.schema.json`** + `validate_ir()` — contrato formal del IR, verificado en
  código antes de compilar (un child sin `type` aborta con exit 2 en vez de producir un payload raro).
- **Test UTF-8 multibyte (T12)** — tildes, ñ, CJK y emoji atraviesan E1→E2 sin corrupción.
- **Comprobación C4 del contrato** — el prefijo `scripts` no puede sobrevivir en ningún `.md`/`.py`;
  detecta rutas por concatenación (`os.path.join("…","scripts","x.json")`) que C1/C2 no ven.
- **Cobertura declarada** — SKILL.md §18 explicita qué NO cubre el autotest (transacción real contra
  WordPress), para que nadie confunda verde local con despliegue certificado.

### Corregido además
- **`elementor_schema_probe.py` portable**: `SCHEMA_TARGETS` traía rutas de cliente hardcodeadas
  (incluido un segmento `scripts`). Ahora apunta al schema del propio paquete y acepta copias
  extra vía `S2E_SCHEMA_TARGETS`; el binario MCP se puede sobreescribir con `S2E_MCP_WORDPRESS_BIN`.
- **WARNING de R25 por stdout y stderr**: un agente que solo captura stdout ya no se pierde el bypass.

### Removido
- `schemas/elementor_data.schema.json` — segundo esquema, contradictorio con el del probe
  ("array plano" vs árbol anidado). SSOT única: `pipeline/elementor_schema.json`.
- `docs/AUDIT_stitch2elementor_CLAUDE_PROMPT.md`, `references/PROMPT_WEB_MAESTRO_v2.md`,
  `references/PROMPT_SEGMENT.md`, `references/Stitch_Elementor_Guide_GENERAL_V1.md` y `patches/`:
  documentación de la era v2–v20 que apuntaba a archivos inexistentes (41 rutas rotas en total).
- Los payloads `elementor_jsons/` con datos de cliente que fallaban el propio linter (49 errores
  E4/E11): un "ejemplo" que no pasa la puerta enseña la forma equivocada.

### Nota de compatibilidad
- E16 es más estricto que v27: un payload legacy con `elType: "container"` y sin
  `container_type` ahora falla el linter. Es intencional (R17) y solo afecta a payloads
  recompilables; recompilar con `pipeline/compile_ir_to_elementor.py` los corrige.

---

## [27.0.0] - 2026-08-20 — INTERACTIVE MENU, DETERMINISTIC DEPLOY MARKER & STATIC BUILD S1

### Agregado
- **Menú Interactivo de 9 Opciones**: Sistema Menu-First de onboarding de 60 segundos, semáforo de puertas (🟢 PASS · 🟡 WARN · 🔴 FAIL), glosario técnico y chuleta de comandos de referencia rápida en `SKILL.md`.
- **R24 Marcador ALT Determinista (`--deploy-marker`)**: Inyección automática en `compile_ir_to_elementor.py` en el primer widget de imagen logo/hero.
- **Puerta E14 en Linter (`--expect-marker`)**: Validación estricta en `lint_elementor_json.py` para asegurar que el marcador de versión está presente antes de cualquier despliegue.
- **Puerta E15 para Estructuras Legacy (`--strict-v4`)**: Detección y bloqueo opcional ante contenedores `section`/`column` legacy.
- **Modo S Formalizado (`build_static.py` - S1)**: Motor determinista stdlib-only para copia `src/` → `site/`, inyección de marcadores HTML y auditoría de enlaces rotos.
- **QA Visual E5/S3 (`qa_assertions.js`)**: Runner Playwright modular con autoScroll, soporte SSL y capturas multi-viewport (375px/1440px).
- **Transporte Out-of-Band R23 (`s2e_deploy.sh` & `deploy_elementor.php`)**: Plantillas con verificación criptográfica SHA256 antes de inyección en BD.
- **AST Enriquecido (`extract_ir.py` & `compile_ir_to_elementor.py`)**: Soporte completo para `h1` a `h6`, divisores `<hr>` (`w_divider`), citas `<blockquote>` (`w_quote`), detección de enlaces externos (`is_external: True`) y soporte para `<picture>`/`<source>` en `asset_matrix.py`.

### Cambiado
- **R25 Bloqueo Duro de Schema sin `probed_at`**: La falta de timestamp de probe en `elementor_schema.json` bloquea con `exit 2`.
- `SKILL.md` actualizado formalmente a v27.0.0.

---

## [25.0.0] - 2026-08-19 — NOVAMIRA-CAPABILITY DRIVEN HARDENING: PURGE E4.5, SCHEMA FRESHNESS & E13 EDITABILITY

### Agregado
- **R24 / Etapa E4.5 — `purge_and_verify.py`**: Nuevo script de purga multinivel vía Novamira MCP (`wp elementor flush-css` → `wp cache flush` → `Endurance_Page_Cache::purge_all()` en `execute-php`) con verificación posterior por marcador ALT en el HTML servido y hash del CSS regenerado (Lecciones 21/24).
- **R25 — Frescura del Schema Probed**: `compile_ir_to_elementor.py` ahora lee `probed_at` de `elementor_schema.json` y bloquea la compilación si el schema supera 14 días de antigüedad (escape: `--allow-stale-schema`). Refuerza el blindaje de versión Elementor detectada por `elementor_schema_probe.py`.
- **R26 / E13 — Editabilidad Total Track B**: `lint_elementor_json.py` rechaza widgets HTML opacos cuando existe widget nativo equivalente migrable (`heading`, `text-editor`, `image`, `button`); fixture `w_list` migrado a `text-editor` (Lección 28).

### Cambiado
- `SKILL.md` → v25.0.0: reglas R24–R26, etapa E4.5 en el pipeline y capacidades Novamira mapeadas (`execute-php`, `run-wp-cli`, filesystem R23, `create-upload-link`).
- `pipeline/elementor_schema.json`: regenerado con `probed_at` y claves reales de Elementor 4.2.2.

### Validación
- compile + lint PASS sobre fixture v25; fixture de regresión E13 falla con exit 1; schema obsoleto bloquea con exit 2; `py_compile` limpio en los 4 scripts del pipeline.
---

## [23.0.0] - 2026-08-18 — NOVAMIRA MCP SSOT, VISUAL QA & SVG DIMENSIONAL HARDENING

### Agregado
- **Novamira MCP como SSOT Primario**: Adopción formal de `novamira-mcp` (vía `mcp-adapter-execute-ability` con `novamira/run-wp-cli`) como la herramienta rectora #1 para la gestión y purga en WordPress (`wp elementor flush-css` y `wp cache flush`).
- **Deprecación de MCPs Legacy**: Los servidores `elementor-mcp` y `wp-elementor-mcp` quedan marcados como oficialmente obsoletos.
- **R19 Blindaje Dimensional de Logotipos & SVGs (Lección 32)**: Prohibición estricta de SVGs con lienzos nativos gigantes (ej. 1985×2066 px); rasterizado previo obligatorio a PNG/WebP (360×375 px) y forzado de dimensiones inline y CSS (`max-height: 38px !important; width: auto !important; max-width: 160px !important;`).
- **R20 Contraste Forzado & Fallbacks en Micro-degradados (Lección 34)**: Inyección obligatoria de colores de fondo sólidos de respaldo (`bg-[#0F3D24]`), badges ámbar (`#FBBF24`) y texto de alto contraste (`#E2EFE7`) para evitar textos blancos invisibles por clases no compiladas de Tailwind.
- **R21 Carga Inmediata en Bento Cards (Lección 33)**: Erradicación de `loading="lazy"` en tarjetas de catálogo y líneas de producto en la portada para evitar recuadros blancos en capturas y primeros renders.
- **R22 Protocolo de QA Visual Realista (Cero Falsos Positivos, Lección 33)**: Prohibición de dar "PASS" basándose únicamente en código HTTP 200 o `overflow-x: false`. Se establece autoScroll previo mandatorio en Playwright Proxmox CT252 e inspección visual de las capturas completas antes de certificar.
- **Google Colab Pro GPU Offloading**: Procedimiento formal para delegar cómputo pesado de Python (generación masiva, optimización de medios, ML/tensores) a la GPU en la nube (`eliutec.aux.ia1@gmail.com`).

### Cambiado
- `SKILL.md` → v23.0.0: Matriz ampliada a V1–V10, reglas R0–R22, integración de Novamira MCP y checklist de aceptación enriquecido.

---

## [22.0.0] - 2026-08-18 — ATOMIC FLEXBOX & NATIVE EDITABLE WIDGETS

### Agregado
- **Flexbox Containers Mandatorios (R17)**: Migración obligatoria a `elType: "container"` con `container_type: "flex"`, eliminando por completo `elType: "section"` y `elType: "column"` legacy. Estructura requerida con `flex_direction`, `flex_direction_mobile: column`, `justify_content`, `align_items`, `gap` y `_css_classes`.
- **Mapeo de Widgets Atómicos Nativo-Editable (R18)**: Descomposición semántica de cada elemento HTML en su widget nativo correspondiente para 100% de editabilidad visual en Elementor:
  - `<h1>`–`<h4>` → `widgetType: "heading"`
  - `<p>` → `widgetType: "text-editor"`
  - `<img>` → `widgetType: "image"`
  - `<a>` (CTAs) → `widgetType: "button"`
  - Componentes interactivos (terminal, SVG) → `widgetType: "html"`
- **Directorio `pipeline/`**: Los scripts E1–E3 + `asset_matrix.py` + `elementor_schema.json` ahora viven en `pipeline/` como directorio canónico del repo (independiente de la carpeta `scripts/` legacy v4.x).

### Cambiado
- `SKILL.md` → v22.0.0: Checklist ampliado con R17 y R18; documentación de `flex_basis`, `flex_grow`, `flex_shrink` para columnas porcentuales.
- `README.md` → Reescritura profesional completa con arquitectura del pipeline, tabla de reglas R0–R18, estructura del proyecto, menú interactivo, y Quick Start.

### Validación
- Verificación dual Playwright en Proxmox CT252: Desktop (1440px) y Mobile (375px) con `isOverflow: false` en 100% de páginas con Contenedores Flexbox.

---

## [21.0.0] - 2026-08-17 — ANTI-ESCAPING HELL & MOBILE HARDENING

### Agregado
- **Transporte Base64 Obligatorio (R12)**: Todo payload HTML/JSON transferido a WordPress mediante JSON-RPC, REST API o PHP scripts se codifica en Base64 (`base64_encode`/`base64_decode`). Prohibido el escaping manual de comillas.
- **Desacoplamiento de CSS Maestro (R13)**: Prohibido inyectar 20KB+ de CSS inline en `_elementor_data`. Patrón: compilar hoja maestra (`v6-styles.css`) en `/wp-content/uploads/{marca}/` con query-string de versión (`?v=hash`).
- **Purga Obligatoria Multinivel (R14)**: Tras cada escritura en `_elementor_data`:
  1. `delete_post_meta($post_id, '_elementor_css')`
  2. `\Elementor\Plugin::$instance->files_manager->clear_cache()`
  3. `wp_cache_flush()`
  4. `wp_update_post(['ID' => $post_id, 'post_content' => ''])`
- **Especificidad Mandatoria en Mobile (R15)**: `!important` en media queries estructurales (`box-sizing`, `grid-template-columns`, `overflow-x`, `white-space`). Validación Playwright: `document.body.scrollWidth === window.innerWidth` en 375px.
- **Canvas Reset & Aislamiento (R16)**: Resets globales para `.elementor`, `.elementor-section`, `.elementor-container`, `.elementor-widget-wrap`, `.elementor-widget` con `background-color: transparent !important`.
- **Vectores de falla V5–V8** documentados con mitigaciones deterministas.
- **Lección Crítica `_elementor_page_settings`**: Debe inyectarse como array PHP asociativo, NUNCA como JSON string (provoca `Cannot access offset of type string on string` → página en blanco).

### Cambiado
- `SKILL.md` → v21.0.0: Checklist ampliado con R12–R16 y verificación dual-viewport obligatoria.

---

## [20.0.0] - 2026-08-16 — DETERMINISTIC HYBRID PIPELINE (non-frontier models)

### Agregado
- **Pipeline Híbrido Determinista E1→E4** en `pipeline/` (Python stdlib, cero dependencias):
  - `extract_ir.py` (E1): HTML Stitch → IR JSON (secciones, headings, imgs, CTAs, meta).
  - `compile_ir_to_elementor.py` (E2): IR → `_elementor_data` con IDs uuid5 deterministas (7 hex), boxed 1240px (R6), responsive mecánico R10, merge `--header/--footer` con **re-hash recursivo de IDs** (unicidad por construcción) y `page_settings` como array PHP.
  - `lint_elementor_json.py` (E3): puerta pre-flight E1–E7 (parse, IDs únicos recursivos, elType/widgetType, boxed, responsive, logo R4, integridad) con exit codes contractuales (0/1/2/3).
  - `asset_matrix.py`: matriz página→archivo→ratio+presupuesto WebP (`scan`) y verificación de cobertura/timestamps (`verify`) contra omisiones silenciosas de generación IA.
  - `elementor_schema.json`: SSOT de enumeraciones/patrones para el linter.
- **Reglas nuevas R9–R11**: R9 prohíbe generar/editar `_elementor_data` a mano; R10 inyecta responsive y Tailwind `important: true` por regla mecánica; R11 exige artefacto JSON + exit code por etapa (2 fallos ⇒ escalar al usuario).
- **Matriz de vectores de falla V1–V4** documentada en SKILL.md (alucinación de esquema, corrupción responsive, ambigüedad, activos/cuotas).

### Cambiado
- `SKILL.md` → v20.0.0: el LLM orquesta y valida; los scripts transforman. Checklist de aceptación ampliado (lint exit=0, page_settings array PHP, asset_matrix verify exit=0).
- R8 formaliza el pipeline de activos IA con contingencia de cuota (Gemini web, cuentas alternas) y verificación por matriz.

### Validación
- 8/8 pruebas PASS: round-trip E1→E2→E3 · idempotencia byte-idéntica (`cmp`) · negativo ID duplicado · negativo responsive · merge header/footer (detectó colisión real de IDs → motivó el re-hash) · asset_matrix scan/verify · `py_compile` ×4.

---

## [4.6.7] - 2026-04-26 - SECURITY & PIPELINE HARDENING

### Agregado
- Script `fix_buttons.js` para aplicar colores del BrandBook añadido a `package.json`
- JSON Schema de validación en `schemas/elementor_data.schema.json`
- `.gitignore` actualizado y `mcp_config.example.json` para protección de credenciales
- `package.json` con scripts npm declarados
- Guía técnica actualizada (unificación de versiones y typos)

### Cambiado
- Curl con `--fail --max-time 30` en pipeline para detección de errores HTTP
- Validación pre-inyección estricta del JSON antes de inyectar en WordPress

## [4.6.6] - 2026-04-18 — AUDIT-DRIVEN HARDENING

### 🔧 Bug Fixes
- **`maintenance_only.js`**: Fixed PHP namespace escaping bug — `class_exists()` was receiving double-backslash (`\\Elementor\\Plugin`) instead of single-backslash (`\Elementor\Plugin`), causing silent failure of Elementor cache flush.
- **`sync_and_inject.js`**: Now parses JSON responses from all PHP scripts instead of logging raw text. Validates `success === true` and exits on failure. Previously reported "completed successfully" even when PHPs returned errors.

### 🚀 Features
- **`sync_and_inject.js`**: Auto-updates `page_manifest.json` with new WordPress IDs from `inject_all_pages.php` `id_map` response. This fully automates the "Protocolo AHORA SÍ" — no manual ID capture required. Also auto-updates `home_id`, `blog_id`, `last_injection_date`, and `migration_status`.
- **`create_hf_native.php`**: Added `'Main Menu'` as intermediate fallback in menu discovery chain (Ppal Desktop → Main Menu → first available).

### 🧹 Cleanup & Decontamination
- **`page_manifest_example.json`**: Rewritten with generic placeholder data (`"My Website"`, `"About Us"`, etc.). Previously contained Evergreen Venezuela project-specific pages and IDs.
- **`design_system_template.json`**: Rewritten with neutral placeholder colors (`#1A1A2E`, `#0F3460`, `#E94560`). Previously contained Evergreen Venezuela palette.
- **`robust_inject_template.php`**: Moved to `archive/`. Had hardcoded Kit ID, Evergreen colors, and no auto-destruction. Functionality replaced by `flush_cache.php` + `sync_and_inject.js`.
- **`fotos_web/`**: Deleted. Obsolete since v4.6.2 (deprecated local image folders).
- **`archive/tests/`**: Deleted (empty directory).
- **`logs/stitch_image_urls.json`**: Moved to `archive/` (project-specific snapshot, not part of generic skill).

### ⚡ Performance
- **`compiler_v4.js`**: Removed Material Symbols Outlined CSS from font loader. The pipeline purges all Material Symbols from JSON, so the ~400KB font was loading for nothing.

### 📄 Version Sync
- All PHP scripts, JS scripts, SKILL.md, README.md, package.json, and PROMPT_WEB_MAESTRO_v2.md synchronized to v4.6.6.

---

## [4.6.5] - 2026-04-18 — PROTOCOLO ID SHIFTING & POST-INYECCIÓN

### 📄 Documentación — Protocolo ID Shifting Formalizado
- **`SKILL.md`**: Nueva sección `## ⚠️ ID Shifting — Comportamiento Crítico` con Protocolo "AHORA SÍ" como lista numerada obligatoria, Modo Config-Only, y advertencia sobre IDs fijos obsoletos.
- **`SKILL.md`**: Sección 7.2 (Cache Flush) anotada con advertencia de que IDs deben estar actualizados en manifest ANTES de ejecutar flush.
- **`README.md`**: Advertencia de ID Shifting añadida en Quick Start. Ejemplo hardcodeado `1054` reemplazado por `<NEW_HOMEPAGE_ID>`.
- **`PROMPT_WEB_MAESTRO_v2.md`**: Ya contenía Protocolo AHORA SI y Modo Config-Only (integrado en v4.6.1). Confirmado vigente — sin cambios adicionales requeridos.
- **`PROMPT_SEGMENT.md` / `PROMPT_CORRECCION_SEGMENT.md`**: No aplica — fueron consolidados en `PROMPT_WEB_MAESTRO_v2.md` desde v4.6.4.

### 🔑 Conocimiento Crítico Codificado
- **ID Shifting es inherente a WordPress**: Cada `sync_and_inject.js` crea posts nuevos con IDs nuevos. Los IDs previos son inmediatamente obsoletos.
- **Protocolo AHORA SÍ (4 pasos)**: Inyectar → Capturar nuevo ID → Actualizar manifest → Ejecutar flush_cache.php. OBLIGATORIO sin excepción.
- **Modo Config-Only**: `maintenance_only.js` para cambiar Homepage sin re-inyectar (protege IDs estables).
- **IDs fijos marcados como referenciales**: `1054` y otros IDs históricos anotados como ejemplo/referencial, no como valor vigente.

---

## [4.6.4] - 2026-04-16 - AUDITORÍA MASIVA Y REFACTORIZACIÓN MODULAR

### 🚀 Mejoras de Eficiencia
- **Iconos Purgados Nativamente**: Se integró un pre-procesamiento en cheerio para limpiar spans con clases `.material-symbols-outlined` previo al recorrido del AST en `compiler_v4.js`. Esto evita tener que inyectar el script externo `fix_material_symbols.js`.
- **Limpieza de Array Root**: `wrapAsTemplate` fue simplificado para evitar el wrapper versionado (`{ version, content }`) y obligar una entrega estricta de array puro, evadiendo errores recurrentes de importación Elementor. 

### 🧹 Limpieza y Consolidación ("De-cluttering")
- **Prompts Modulares Consolidables**: Eliminadas reglas duales ambiguas en `PROMPT_SEGMENT.md` y `PROMPT_CORRECCION_SEGMENT.md`. Toda lógica modular "segment!" ahora vive de forma centralizada en el `PROMPT_WEB_MAESTRO_v2.md`.
- **Test Scripts Zombis**: Todos los scripts de mock experimentales dentro de la carpeta `archive/tests/` fueron purgados por causar conflicto contextual.

---

## [4.6.3] – 2026-04-16 — AUDITORÍA: DESVINCULAR COMPILER DE PROYECTO ESPECÍFICO

### 🔴 Bugs Corregidos
- **Fix A1 — Hardcodes eliminados de `compiler_v4.js`**:
  - Logo URL, logoAlt, logoText → placeholders vacíos. Deben definirse en `design_system.json`
  - `'LUMEN INDUSTRIAL'` removido del logo detection → ahora usa `CONFIG.logoText.toUpperCase()` genérico
  - WhatsApp number `wa.me/584123118100` → `CONFIG.whatsappUrl` (configurable por proyecto)
  - Banner `COMPILER V4.2 — Nativización Perfecta` → `COMPILER V4 — stitch2elementor`
- **Fix A6 — `google_maps` widget**: `zoom` corregido de `{unit:'px', size:14}` (incorrecto) a `14` (entero plano que Elementor espera)

### ✨ Nuevos Campos en `design_system.json`
- `whatsappUrl` — URL de WhatsApp del header (requerido para nav)
- `instagramUrl` — URL de Instagram (opcional, para footer/social)
- `facebookUrl` — URL de Facebook (opcional, para footer/social)
- Todos documentados en `design_system_template.json`

### 🗑️ Archivos Eliminados (Limpieza B5, A5)
- `orchestrator_go.js` (raíz) — duplicado, la versión activa está en `archive/`
- `scripts/ftp_injector.js` — duplicado, la versión activa está en `archive/`

### 📄 Archivos Actualizados
- `compiler_v4.js` — Todos los fixes anteriores + comentario indicando "no hardcodear datos de cliente"
- `design_system_template.json` — Añadidos campos de contacto
- `SKILL.md`, `package.json` — Bump a `4.6.3`

---

## [4.6.2] – 2026-04-16 — IMAGEN WORKFLOW CLEANUP

### 🔴 Breaking Change (Conceptual)
- **Eliminado**: Toda referencia a carpetas locales de imágenes (`fotos_web/`, `IMAGENES_FUENTES`, `v9_images_temp/`)
- **Flujo único de imágenes**: Las imágenes provienen **exclusivamente** de Google Stitch. El PHP inyector (`inject_all_pages.php`) llama a `media_sideload_image()` de WordPress directamente sobre las URLs de Stitch — sin descarga local, sin carpetas intermedias, sin scripts adicionales.

### 📁 Archivos Actualizados
- `SKILL.md`: Eliminado `fotos_web/` de estructura de carpetas, eliminado `webp-optimizer` de skills transversales, reescrita sección 7.3 de flujo de imágenes
- `PROMPT_WEB_MAESTRO_v2.md`: Eliminado paso "Migrar imágenes" de FASE 3; URLs de Stitch se dejan intactas hasta la inyección PHP
- `README.md`: Feature actualizada a "Automatic Image Sideload", eliminado `webp-optimizer` de skills transversales, pipeline actualizado

---



### 🔴 Critical Knowledge (FUNDAMENTAL — No olvidar)
- **ID-Shifting**: `sync_and_inject.js` siempre asigna **NUEVOS** IDs en WordPress. Los IDs previos quedan obsoletos inmediatamente tras cada re-inyección.
- **Mantenimiento Post-Inyección OBLIGATORIO**: Siempre disparar `flush_cache.php` con el nuevo ID post-inyección para fijar Homepage.
- **Protocolo "AHORA SI"**: Flujo de éxito confirmado: Inyectar → Capturar nuevo ID de Homepage → Realinear Homepage con `flush_cache.php`.
- **Modo Config-Only**: Usar `maintenance_only.js` cuando solo se necesita cambiar Homepage sin re-inyectar contenido (protege IDs actuales).

### 🟢 Estado de Migración Evergreen Venezuela
- **Homepage Final**: ID **1054** — seteada exitosamente.
- **Fidelidad**: Caché regenerada y biblioteca Elementor sincronizada.
- **Pipeline**: Automatizado y documentado en versión de máxima estabilidad.

### 📁 Archivos Actualizados
- `page_manifest.json`: ID de Homepage actualizado a 1054, añadidos campos `home_id`, `blog_id`, `migration_status`, advertencia de ID-Shifting
- `PROMPT_WEB_MAESTRO_v2.md`: Protocolo AHORA SI y Modo Config-Only codificados en FASE 4 + reglas transversales 7 y 8
- `scripts/maintenance_only.js`: **[NUEVO]** Script de mantenimiento puro para realineación de Homepage sin re-inyección

---



### 🔴 Critical Fixes
- **A2**: Fixed `fix_material_symbols.js` targeting non-existent `elementor_json` → `elementor_jsons`
- **A3**: Fixed `sync_and_inject.js` loading `veclas.env` instead of root `.env`
- **A4**: Fixed `sync_and_inject.js` referencing `v9_json_payloads/` instead of `elementor_jsons/`
- **A7**: Normalized `isLinked` in `buildFlexGap()` from string `'1'` to boolean `true`
- **A10**: Extracted hardcoded logo URL/text to `CONFIG` (now configurable via `design_system.json`)
- **A11**: Created missing `inject_all_pages.php` script referenced by `sync_and_inject.js`

### 🟡 Sync & Docs
- Unified version to `4.6.0` across `package.json`, `SKILL.md`, `README.md`
- Complete rewrite of `PROMPT_WEB_MAESTRO_v2.md` (was 28 lines, now covers all 5 phases + segment mode)
- Updated compiler banner to use dynamic font names from CONFIG

### 🟢 New Capabilities  
- **`<form>` handler**: Forms now compile to `html` widget (preserving structure)
- **`<video>` handler**: Video elements compile to `html` widget with controls
- **`<iframe>` handler**: YouTube/Vimeo → native `video` widget, Google Maps → `google_maps` widget, others → `html`
- **`<table>` handler**: Tables compile to `text-editor` with overflow wrapper
- **`design_system_template.json`**: Template for customizing design system per-project
- **`inject_all_pages.php`**: Batch page injector with manifest support

### 📁 File Restructure
- Moved `ftp_injector.js` to `archive/` (duplicates `sync_and_inject.js`)
- Moved `orchestrator_go.js` to `archive/` (hardcoded SCREEN_MAP outdated)
- Moved `html-to-elementor-reference.md` to `archive/` (consolidated into `widget-mapping.md`)

---

## [4.5.1] – 2026-04-15

### Fixed
- Homepage ID realignment protocol for post-injection ID shifts
- `flush_cache.php` now handles `page_on_front` configuration
- SCREEN_MAP IDs updated for latest WordPress state

---

## [4.5.0] – 2026-04-15

### Added
- Hybrid FTP+PHP injection pipeline to bypass WAF 406 errors
- `create_hf_native.php` for Theme Builder templates
- `robust_inject_template.php` for Global Kit injection
- Nav-menu auto-discovery and injection

---

## [4.4.0] – 2026-04-14

### Added
- Logo override in compiler (text→image replacement)
- Stitch-native asset workflow (removed dependency on IMAGENES_FUENTES)
- Material Symbols cleanup integrated into compiler

### Fixed
- JSON output format: plain array instead of wrapper objects

---

## [4.3.0] – 2026-04-14

### Added
- Initial DOM Walker compiler (`compiler_v4.js`)
- Cheerio-based HTML parsing
- Tailwind-to-Elementor class mapping
- FULL+BOXED container pattern
- Responsive flex direction mapping

---

## [4.0.0] – 2026-04-13

### Added
- Pipeline architecture design
- MCP configuration guide
- Widget mapping reference docs
- Gotchas document with 18 known issues
