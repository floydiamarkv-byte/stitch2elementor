#!/usr/bin/env python3
"""
contract_test.py — Contrato documentación↔disco↔CLI del skill stitch2elementor.

Falla (exit 1) si la documentación promete algo que el paquete no cumple:
  C1  Toda ruta de archivo entre backticks existe en el paquete.
  C2  Todo comando `python3 <script> ... --flag` apunta a un script real y a
      flags que ese script acepta de verdad (introspección de --help).

Motivación: el linaje v22–v27 documentaba `scripts/*.py` mientras los scripts
vivían en `pipeline/`, y prometía flags inexistentes. Un agente que obedece la
doc choca contra "file not found". Este test convierte ese fallo en exit 1.

Uso:
    python3 tests/contract_test.py [--json reports/contract.json] [-v]

Exit codes: 0 PASS · 1 FAIL
"""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY = sys.executable or "python3"

# Artefactos que la doc nombra pero que el pipeline GENERA en tiempo de ejecución
# (nunca se embarcan). Se comparan por nombre base.
GENERATED = {
    "ir.json", "lint.json", "build_report.json", "asset_matrix.json",
    "purge_report.json", "page_elementor.json", "elementor_data.json",
    "styles.css", "probe.html", "meta.json", "report.json",
    "package.json", "package-lock.json", "mcp_config.json",
    "screen_map.json", "page_manifest.json", "memoria_estado.md",
    "design_system.json", "homepage.html", "header.json", "footer.json",
    "hero_section.json", "features.json", "wp-load.php",
}
# Rutas de runtime del entorno del operador (no del paquete).
EXTERNAL_PREFIXES = ("memory-bank/", "wp-content/", "/uploads", "s2e_backups/",
                     "build/", "ir/", "lint/", "logs/")

PATH_RE = re.compile(
    r"`([A-Za-z0-9_][A-Za-z0-9_./\-]*\.(?:py|php|js|mjs|json|md|html|sh|css))`")
CMD_RE = re.compile(r"python3\s+([A-Za-z0-9_./\-]+\.py)([^`\n]*)")


class Report:
    def __init__(self):
        self.errors = []
        self.checked_paths = 0
        self.checked_cmds = 0

    def err(self, code, where, msg):
        self.errors.append({"code": code, "where": where, "msg": msg})


def md_files():
    for p in sorted(ROOT.rglob("*.md")):
        if any(part in {"node_modules", ".git", "tests"} for part in p.parts):
            continue
        yield p


def resolves(path_str, base):
    """¿La ruta existe, o existe con el mismo basename en un directorio del paquete?"""
    if (base / path_str).exists():
        return True
    name = path_str.split("/")[-1]
    for sub in ("pipeline", "docs", "references", "templates", "fixtures", "tests"):
        if (ROOT / sub / name).exists():
            return True
    return False


def check_paths(rep):
    for md in md_files():
        rel = md.relative_to(ROOT)
        # CHANGELOG es historia append-only: cita archivos de versiones pasadas
        # legítimamente. Exento de C1 por diseño; C2 (comandos) sí se le aplica.
        if md.name == "CHANGELOG.md":
            continue
        text = md.read_text(encoding="utf-8", errors="ignore")
        for m in PATH_RE.finditer(text):
            raw = m.group(1)
            if "[" in raw or "<" in raw:
                continue                      # plantilla: [SLUG], <pagina>
            if raw.startswith(EXTERNAL_PREFIXES):
                continue
            if raw.split("/")[-1] in GENERATED:
                continue
            rep.checked_paths += 1
            if not resolves(raw, ROOT):
                rep.err("C1", str(rel), f"ruta inexistente: {raw}")


def script_flags(script):
    """Flags aceptados por un script, introspección de --help. None si no corre."""
    try:
        out = subprocess.run([PY, str(script), "--help"], capture_output=True,
                             text=True, timeout=25)
    except (OSError, subprocess.SubprocessError):
        return None
    if out.returncode != 0 and not out.stdout:
        return None
    return set(re.findall(r"--[a-z][a-z0-9\-]+", out.stdout))


def check_commands(rep):
    cache = {}
    for md in md_files():
        rel = md.relative_to(ROOT)
        text = md.read_text(encoding="utf-8", errors="ignore")
        for m in CMD_RE.finditer(text):
            script_rel, rest = m.group(1), m.group(2)
            script = ROOT / script_rel
            if not script.exists():
                alt = ROOT / "pipeline" / script.name
                if alt.exists():
                    rep.err("C2", str(rel),
                            f"comando apunta a {script_rel} pero el script vive en "
                            f"pipeline/{script.name}")
                    script = alt
                else:
                    rep.err("C2", str(rel), f"comando con script inexistente: {script_rel}")
                    continue
            rep.checked_cmds += 1
            key = str(script)
            if key not in cache:
                cache[key] = script_flags(script)
            flags = cache[key]
            if flags is None:
                rep.err("C2", str(rel), f"{script_rel} no responde a --help")
                continue
            for flag in re.findall(r"--[a-z][a-z0-9\-]+", rest):
                if flag not in flags:
                    rep.err("C2", str(rel),
                            f"{script_rel} no acepta {flag} (flags reales: "
                            f"{', '.join(sorted(flags))})")


def check_no_legacy_prefix(rep):
    """C4: el prefijo 'scripts/' no debe sobrevivir en docs ni en código.

    Cubre el punto ciego de C1/C2: una ruta construida por concatenación o citada
    en prosa no se detecta por backticks. CHANGELOG (historia) y tests/ (mensajes
    del propio verificador) quedan exentos.
    """
    targets = [p for p in list(ROOT.rglob("*.md")) + list(ROOT.rglob("*.py"))
               if "node_modules" not in p.parts and ".git" not in p.parts
               and "tests" not in p.parts and p.name != "CHANGELOG.md"]
    for p in targets:
        for n, line in enumerate(p.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
            legacy_slash = "scripts/" in line
            # ruta por segmentos (os.path.join("...","scripts","x.json")) o f-string
            legacy_segment = re.search(r"""["']scripts["']\s*[,)/]""", line) is not None
            if legacy_slash or legacy_segment:
                rep.err("C4", f"{p.relative_to(ROOT)}:{n}",
                        "prefijo/directorio legacy 'scripts' (canónico: pipeline/)")


def check_schema_singular(rep):
    """C3: una sola fuente de verdad del esquema Elementor."""
    schemas = [p for p in ROOT.rglob("elementor_schema.json")
               if "node_modules" not in p.parts]
    if len(schemas) != 1:
        rep.err("C3", "paquete",
                f"se esperaba 1 elementor_schema.json, hay {len(schemas)}: "
                f"{[str(s.relative_to(ROOT)) for s in schemas]}")
    for p in ROOT.rglob("elementor_data.schema.json"):
        rep.err("C3", str(p.relative_to(ROOT)),
                "esquema duplicado/contradictorio (usar el del probe)")


def check_no_deprecated_mcps(rep):
    """C5: las plantillas y guías MCP no deben configurar MCPs prohibidos (INV-1)."""
    guarded = [
        ROOT / "mcp_config.example.json",
        ROOT / "templates" / "mcp_config.example.json",
        ROOT / "references" / "MCP_CONFIGURATION_GUIDE.md",
    ]
    for p in guarded:
        if not p.exists():
            continue
        txt = p.read_text(encoding="utf-8", errors="ignore")
        for forbidden in ("wp-elementor-mcp", "elementor-mcp"):
            if forbidden in txt:
                rep.err("C5", str(p.relative_to(ROOT)),
                        f"referencia a MCP deprecado/prohibido '{forbidden}' (SSOT: novamira-mcp)")


def main():
    ap = argparse.ArgumentParser(description="Contrato doc↔disco↔CLI")
    ap.add_argument("--json", help="Escribe reporte JSON")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()

    rep = Report()
    check_paths(rep)
    check_commands(rep)
    check_no_legacy_prefix(rep)
    check_schema_singular(rep)
    check_no_deprecated_mcps(rep)

    payload = {
        "ok": not rep.errors,
        "checked_paths": rep.checked_paths,
        "checked_commands": rep.checked_cmds,
        "errors": rep.errors,
    }
    if args.json:
        out = Path(args.json)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                       encoding="utf-8")

    print(f"contract_test: {rep.checked_paths} rutas · {rep.checked_cmds} comandos · "
          f"{len(rep.errors)} incumplimientos")
    for e in rep.errors[:40]:
        print(f"  ❌ [{e['code']}] {e['where']}: {e['msg']}")
    if len(rep.errors) > 40:
        print(f"  … {len(rep.errors) - 40} más")
    if rep.errors:
        print("RESULTADO: FAIL (exit 1)")
        sys.exit(1)
    print("RESULTADO: PASS (exit 0)")


if __name__ == "__main__":
    main()
