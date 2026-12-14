#!/usr/bin/env python3
"""
selftest.py — Prueba funcional del pipeline E1→E2→E3 sobre un fixture propio.

No confía en la documentación: ejecuta los scripts y verifica contratos.

  T1  E1 sobre el fixture → exit 0 y IR con 'elementor_target' no vacío
  T2  E2 → exit 0 y payload con contenedores flexbox
  T3  E3 (linter) → exit 0, 0 errores, 0 warnings
  T4  IDs: patrón ^[a-f0-9]{7,8}$ y únicos en todo el árbol
  T5  Determinismo: dos compilaciones producen bytes idénticos (uuid5)
  T6  Guardián de versión: IR sin 'elementor_target' ⇒ E2 falla con exit 2
  T7  Guardián de schema: aviso R25 visible al usar --allow-stale-schema

Uso:
    python3 tests/selftest.py [--json tests/reports/selftest.json] [-v]

Exit codes: 0 PASS · 1 FAIL
"""

import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PIPE = ROOT / "pipeline"
PY = sys.executable or "python3"
FIXTURE = ROOT / "fixtures" / "stitch_landing.html"
ID_RE = re.compile(r"^[a-f0-9]{7,8}$")


class Checks:
    def __init__(self):
        self.results = []

    def add(self, tid, name, ok, detail=""):
        self.results.append({"id": tid, "name": name, "ok": bool(ok), "detail": detail})
        mark = "✅" if ok else "❌"
        print(f"  {mark} {tid} {name}" + (f" — {detail}" if detail and not ok else ""))
        return ok

    @property
    def ok(self):
        return all(r["ok"] for r in self.results)


def run(args, timeout=120):
    p = subprocess.run([PY] + [str(a) for a in args], capture_output=True, text=True,
                       timeout=timeout)
    return p.returncode, p.stdout, p.stderr


def walk(el, acc):
    """Recorre dicts o listas de elementos Elementor (ambos casos)."""
    if isinstance(el, list):
        for item in el:
            walk(item, acc)
        return acc
    if isinstance(el, dict):
        acc.append(el)
        for child in el.get("elements") or []:
            walk(child, acc)
    return acc


def main():
    ap = argparse.ArgumentParser(description="Selftest del pipeline stitch2elementor")
    ap.add_argument("--json", help="Escribe reporte JSON")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()

    c = Checks()
    print("selftest: fixture → E1 → E2 → E3")

    if not FIXTURE.exists():
        c.add("T0", "fixture presente", False, f"falta {FIXTURE}")
        return finish(c, args)

    with tempfile.TemporaryDirectory(prefix="s2e-selftest-") as td:
        tmp = Path(td)
        ir_a, ir_b = tmp / "a.ir.json", tmp / "b.ir.json"
        el_a, el_b = tmp / "a.el.json", tmp / "b.el.json"

        # T1 — E1
        rc, out, err = run([PIPE / "extract_ir.py", FIXTURE, "-o", ir_a, "--pretty"])
        ir = json.loads(ir_a.read_text(encoding="utf-8")) if ir_a.exists() else {}
        c.add("T1", "E1 EXTRACT exit 0 + elementor_target declarado",
              rc == 0 and bool(ir.get("elementor_target")),
              f"exit={rc} target={ir.get('elementor_target')!r} {err.strip()[:120]}")
        sections = len(ir.get("sections") or [])
        c.add("T1b", "IR con secciones semánticas", sections >= 3, f"sections={sections}")

        # T2 — E2
        rc, out, err = run([PIPE / "compile_ir_to_elementor.py", ir_a, "-o", el_a,
                            "--allow-stale-schema"])
        data = json.loads(el_a.read_text(encoding="utf-8")) if el_a.exists() else []
        nodes = walk(data, []) if isinstance(data, list) else []
        flex = [n for n in nodes if n.get("elType") == "container"
                and (n.get("settings") or {}).get("container_type") == "flex"]
        c.add("T2", "E2 COMPILE exit 0 + contenedores flex", rc == 0 and len(flex) >= 6 and len(nodes) >= 20,
              f"exit={rc} flex={len(flex)} {err.strip()[:160]}")

        # T3 — E3
        rc, out, err = run([PIPE / "lint_elementor_json.py", el_a])
        c.add("T3", "E3 LINT exit 0 (puerta PASS)",
              rc == 0 and "PASS" in (out or ""), f"exit={rc} {out.strip()[:160]}")

        # T4 — IDs
        ids = [n.get("id") for n in nodes if n.get("id")]
        bad = [i for i in ids if not ID_RE.match(str(i))]
        dup = len(ids) - len(set(ids))
        c.add("T4", "IDs con patrón y únicos", not bad and dup == 0,
              f"inválidos={bad[:3]} duplicados={dup}")

        # T5 — determinismo
        run([PIPE / "extract_ir.py", FIXTURE, "-o", ir_b])
        run([PIPE / "compile_ir_to_elementor.py", ir_b, "-o", el_b, "--allow-stale-schema"])
        h = lambda p: hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else ""
        c.add("T5", "Compilación determinista (uuid5)", h(el_a) == h(el_b) and h(el_a) != "",
              f"{h(el_a)[:12]} vs {h(el_b)[:12]}")

        # T6 — guardián de versión
        broken = json.loads(ir_a.read_text(encoding="utf-8"))
        broken.pop("elementor_target", None)
        ir_broken = tmp / "broken.ir.json"
        ir_broken.write_text(json.dumps(broken), encoding="utf-8")
        rc, out, err = run([PIPE / "compile_ir_to_elementor.py", ir_broken,
                            "-o", tmp / "broken.el.json", "--allow-stale-schema"])
        c.add("T6", "Guardián: IR sin target ⇒ E2 exit 2",
              rc == 2 and "elementor_target" in (err or ""),
              f"exit={rc} {err.strip()[:140]}")

        # T7 — aviso R25 visible usando --schema temporal (cero mutación en pipeline/elementor_schema.json)
        sch = PIPE / "elementor_schema.json"
        sdata = json.loads(sch.read_text(encoding="utf-8"))
        sdata["probed_at"] = "2020-01-01T00:00:00+00:00"
        stale_sch = tmp / "stale_schema.json"
        stale_sch.write_text(json.dumps(sdata), encoding="utf-8")
        rc, out, err = run([PIPE / "compile_ir_to_elementor.py", ir_a,
                            "-o", tmp / "c.el.json", "--schema", stale_sch,
                            "--allow-stale-schema"])
        c.add("T7", "Aviso de schema obsoleto emitido sin mutar repo (--schema)",
              rc == 0 and "schema obsoleto" in (out + err), (out + err).strip()[:140])

        # T8 — R17 positiva: sin container_type el linter debe RECHAZAR
        r17 = json.loads(el_a.read_text(encoding="utf-8"))
        for n in walk(r17, []):
            (n.get("settings") or {}).pop("container_type", None)
        bad_r17 = tmp / "no_container_type.el.json"
        bad_r17.write_text(json.dumps(r17), encoding="utf-8")
        rc, out, err = run([PIPE / "lint_elementor_json.py", bad_r17])
        c.add("T8", "R17: container sin container_type ⇒ lint FAIL (E16)",
              rc == 1 and "E16" in (out + err), f"exit={rc} {out.strip()[:120]}")

        # T9 — R17 negativa: sección legacy ⇒ warning sin --strict-v4, error con él
        legacy = json.loads(el_a.read_text(encoding="utf-8"))
        legacy[0]["elType"] = "section"
        bad_legacy = tmp / "legacy.el.json"
        bad_legacy.write_text(json.dumps(legacy), encoding="utf-8")
        rc_w, out_w, _ = run([PIPE / "lint_elementor_json.py", bad_legacy])
        rc_s, out_s, _ = run([PIPE / "lint_elementor_json.py", bad_legacy, "--strict-v4"])
        c.add("T9", "R17: sección legacy ⇒ WARN sin --strict-v4 y FAIL con él",
              "E15" in (out_w + out_s) and rc_s == 1,
              f"warn_exit={rc_w} strict_exit={rc_s}")

        # T10 — robustez de tipo: elementor_target numérico (4.2 como float) debe funcionar
        num = json.loads(ir_a.read_text(encoding="utf-8"))
        num["elementor_target"] = 4.2
        ir_num = tmp / "num.ir.json"
        ir_num.write_text(json.dumps(num), encoding="utf-8")
        rc, out, err = run([PIPE / "compile_ir_to_elementor.py", ir_num,
                            "-o", tmp / "num.el.json", "--allow-stale-schema"])
        c.add("T10", "elementor_target numérico (4.2) tolerado", rc == 0,
              f"exit={rc} {err.strip()[:120]}")

        # T11 — contrato formal del IR: child sin 'type' ⇒ E2 exit 2
        bad = json.loads(ir_a.read_text(encoding="utf-8"))
        bad["sections"][0]["children"].append({"texto": "sin type"})
        bad_ir = tmp / "bad_contract.ir.json"
        bad_ir.write_text(json.dumps(bad), encoding="utf-8")
        rc, out, err = run([PIPE / "compile_ir_to_elementor.py", bad_ir,
                            "-o", tmp / "bad_contract.el.json", "--allow-stale-schema"])
        c.add("T11", "IR fuera de contrato ⇒ E2 exit 2",
              rc == 2 and "contrato" in (err or ""), f"exit={rc} {err.strip()[:120]}")

        # T12 — UTF-8 multibyte: tildes, ñ, CJK y emoji sobreviven el pipeline
        marca = "Diseño ágil · niño über 中文 🚀 — ¿listo?"
        html_mb = tmp / "mb.html"
        html_mb.write_text(
            "<html><head><title>Prueba ñ</title></head><body>"
            "<main><section class=\'s\'><h1>" + marca + "</h1>"
            "<p>" + marca + "</p></section></main></body></html>",
            encoding="utf-8")
        rc1, _, e1 = run([PIPE / "extract_ir.py", html_mb, "-o", tmp / "mb.ir.json"])
        rc2, _, e2 = run([PIPE / "compile_ir_to_elementor.py", tmp / "mb.ir.json",
                          "-o", tmp / "mb.el.json", "--allow-stale-schema"])
        blob = (tmp / "mb.el.json").read_text(encoding="utf-8") if (tmp / "mb.el.json").exists() else ""
        c.add("T12", "UTF-8 multibyte íntegro (tildes/ñ/CJK/emoji)",
              rc1 == 0 and rc2 == 0 and blob.count(marca) >= 2,
              f"E1={rc1} E2={rc2} ocurrencias={blob.count(marca)}")

        # T13 — Lección 26bis: clases por tipo (contenedor css_classes / widget _css_classes)
        roots = [n for n in nodes if n.get("elType") == "container" and not n.get("isInner")]
        with_cls = [n["settings"]["css_classes"] for n in roots
                    if (n.get("settings") or {}).get("css_classes")]
        widgets_cls = [n["settings"]["_css_classes"] for n in nodes
                       if n.get("widgetType") and (n.get("settings") or {}).get("_css_classes")]
        c.add("T13", "Clases propagadas por tipo (css_classes / _css_classes)",
              len(with_cls) >= 5 and len(widgets_cls) >= 1,
              f"contenedores={with_cls[:3]} widgets={widgets_cls[:2]}")

        # T14 — E17: _css_classes en un contenedor debe ser rechazado
        bad17 = json.loads(el_a.read_text(encoding="utf-8"))
        bad17[0].setdefault("settings", {})["_css_classes"] = "hero"
        f17 = tmp / "e17.el.json"
        f17.write_text(json.dumps(bad17), encoding="utf-8")
        rc, out, err = run([PIPE / "lint_elementor_json.py", f17])
        c.add("T14", "E17: _css_classes en contenedor ⇒ lint FAIL",
              rc == 1 and "E17" in (out + err), f"exit={rc} {out.strip()[:120]}")

        # T15 — E17 simétrica: css_classes en un widget debe ser rechazado
        bad15 = json.loads(el_a.read_text(encoding="utf-8"))
        wid = next(n for n in walk(bad15, []) if n.get("widgetType") == "heading")
        wid.setdefault("settings", {})["css_classes"] = "hero-title"
        f15 = tmp / "e17_widget.el.json"
        f15.write_text(json.dumps(bad15), encoding="utf-8")
        rc, out, err = run([PIPE / "lint_elementor_json.py", f15])
        c.add("T15", "E17: css_classes en widget ⇒ lint FAIL",
              rc == 1 and "E17" in (out + err), f"exit={rc}")

        # T16 — E11 opt-out: 'row' en móvil exige el marcador _ws_keep_row
        bad16 = json.loads(el_a.read_text(encoding="utf-8"))
        bad16[0]["settings"]["flex_direction_mobile"] = "row"
        f16 = tmp / "row_sin_marca.el.json"
        f16.write_text(json.dumps(bad16), encoding="utf-8")
        rc, out, _ = run([PIPE / "lint_elementor_json.py", f16])
        bad16[0]["settings"]["_ws_keep_row"] = True
        f16b = tmp / "row_con_marca.el.json"
        f16b.write_text(json.dumps(bad16), encoding="utf-8")
        rc2, out2, _ = run([PIPE / "lint_elementor_json.py", f16b])
        c.add("T16", "E11: 'row' móvil solo con keep_row_mobile declarado",
              rc == 1 and "E11" in out and rc2 in (0, 2), f"sin_marca={rc} con_marca={rc2}")

        # T17 — rollback determinista: respaldo válido planea, basura falla
        rc, out, err = run([PIPE / "rollback.py", "--post-id", "123", "--backup", el_a, "--json"])
        badb = tmp / "no_elementor.json"
        badb.write_text('{"x":1}', encoding="utf-8")
        rc2, _, err2 = run([PIPE / "rollback.py", "--post-id", "1", "--backup", badb])
        c.add("T17", "rollback.py: valida respaldo y emite plan",
              rc == 0 and "backup_sha256" in out and rc2 == 1, f"ok={rc} basura={rc2}")

        # T18 — E18: clase propia emitida al payload ausente del CSS maestro
        css_ok = tmp / "master_ok.css"
        css_ok.write_text("*, *::before, *::after { box-sizing: border-box !important; }\n"
                          "body { overflow-x: hidden !important; }\n"
                          ".elementor { background: transparent !important; }\n", encoding="utf-8")
        ghost = json.loads(el_a.read_text(encoding="utf-8"))
        ghost[0].setdefault("settings", {})["css_classes"] = "s2e-ghost-clase"
        ghost_f = tmp / "ghost.el.json"
        ghost_f.write_text(json.dumps(ghost), encoding="utf-8")
        rc, out, _ = run([PIPE / "lint_elementor_json.py", ghost_f, "--css", css_ok])
        c.add("T18", "E18: clase propia huérfana ⇒ FAIL", rc == 1 and "E18" in out, f"exit={rc}")

        # T19/T20 — E19: !important en propiedad editable fuera de @media falla; dentro pasa
        css_bad = tmp / "master_bad.css"
        css_bad.write_text(css_ok.read_text(encoding="utf-8") +
                           ".hero { font-size: 48px !important; }\n", encoding="utf-8")
        css_media = tmp / "master_media.css"
        css_media.write_text(css_ok.read_text(encoding="utf-8") +
                             "@media (max-width: 768px) { .hero { font-size: 28px !important; } }\n",
                             encoding="utf-8")
        rc_b, out_b, _ = run([PIPE / "lint_elementor_json.py", el_a, "--css", css_bad])
        rc_m, out_m, _ = run([PIPE / "lint_elementor_json.py", el_a, "--css", css_media])
        c.add("T19", "E19: !important base en font-size ⇒ FAIL", rc_b == 1 and "E19" in out_b, f"exit={rc_b}")
        c.add("T20", "E19: !important dentro de @media ⇒ sin E19", "E19" not in out_m, f"exit={rc_m}")

        # T21 — A2 ciclo de vida: Elementor purga _ws_keep_row al re-guardar; la clase sobrevive
        life = json.loads(el_a.read_text(encoding="utf-8"))
        cont = life[0]
        cont.setdefault("settings", {}).update(
            {"flex_direction_mobile": "row", "_ws_keep_row": True,
             "css_classes": "s2e-keep-row"})
        cont["settings"].pop("_ws_keep_row", None)          # simula re-guardado desde el editor
        life_f = tmp / "re_saved.el.json"
        life_f.write_text(json.dumps(life), encoding="utf-8")
        rc, out, _ = run([PIPE / "lint_elementor_json.py", life_f])
        c.add("T21", "E11 sobrevive al re-guardado (clase s2e-keep-row)",
              rc in (0, 2) and "E11" not in out, f"exit={rc}")

        # T22/T23 — E20: src relativo rompe en WordPress; --asset-base lo normaliza
        base = "https://sitio.example/wp-content/uploads/"
        rel_ir = json.loads(ir_a.read_text(encoding="utf-8"))

        def _rel_walk(nodes):
            for ch in nodes:
                if ch.get("type") == "group":
                    _rel_walk(ch.get("children", []))
                    continue
                if ch.get("type") == "image" and ch.get("src"):
                    ch["src"] = "assets/" + ch["src"].rsplit("/", 1)[-1]

        for sec in rel_ir["sections"]:
            _rel_walk(sec.get("children", []))
        rel_f = tmp / "rel.ir.json"
        rel_f.write_text(json.dumps(rel_ir), encoding="utf-8")
        run([PIPE / "compile_ir_to_elementor.py", rel_f, "-o", tmp / "rel.el.json",
             "--allow-stale-schema"])
        rc_rel, out_rel, _ = run([PIPE / "lint_elementor_json.py", tmp / "rel.el.json"])
        run([PIPE / "compile_ir_to_elementor.py", rel_f, "-o", tmp / "abs.el.json",
             "--allow-stale-schema", "--asset-base", base])
        rc_abs, out_abs, _ = run([PIPE / "lint_elementor_json.py", tmp / "abs.el.json"])
        c.add("T22", "E20: imagen con src relativo ⇒ FAIL",
              rc_rel == 1 and "E20" in out_rel, f"exit={rc_rel}")
        c.add("T23", "--asset-base normaliza y pasa E20", rc_abs in (0, 2) and "E20" not in out_abs,
              f"exit={rc_abs}")

        # T24 — S2E-01: enlaces inline y énfasis dentro de <p> (<p><a>Privacidad</a></p>) sobreviven
        el_a_txt = el_a.read_text(encoding="utf-8")
        html_inline = tmp / "inline.html"
        html_inline.write_text(
            "<html><head><title>Inline</title></head><body>"
            "<main><section class='s'><h1>Título <span>Destacado</span></h1>"
            "<p>Conoce <strong>nuestro sistema</strong> en <a href='/casos'>casos</a>.</p>"
            "</section></main><footer><p><a href='/privacidad'>Privacidad</a></p></footer></body></html>",
            encoding="utf-8")
        run([PIPE / "extract_ir.py", html_inline, "-o", tmp / "inline.ir.json"])
        run([PIPE / "compile_ir_to_elementor.py", tmp / "inline.ir.json",
             "-o", tmp / "inline.el.json", "--allow-stale-schema"])
        inline_blob = (tmp / "inline.el.json").read_text(encoding="utf-8")
        c.add("T24", "S2E-01: texto inline (<strong>, <span>, <p><a>) preservado íntegro",
              "/privacidad" in el_a_txt and "Título Destacado" in inline_blob
              and "<strong>nuestro sistema</strong>" in inline_blob and "/casos" in inline_blob,
              "falta texto/enlace inline")

        # T25/T26/T27/T29 — Modo E-Fiel v32: padding con 0px, by_scoped sin contaminación,
        # responsive 375px, clamp(), :hover, __globals__, _element_width y motion-layer guard
        comp_mock = {
            "baseline": 1440,
            "viewports": ["1440x900", "375x812"],
            "by_scoped": {
                "header.site-header": {"display": "flex", "flexDirection": "row", "rowGap": "24px",
                                       "paddingTop": "18px", "paddingRight": "0px",
                                       "paddingBottom": "18px", "paddingLeft": "0px",
                                       "justifyContent": "space-between", "alignItems": "center"},
                "a.brand>img": {"objectFit": "fill"},
                "article.card>img": {"objectFit": "cover", "borderRadius": "14px"},
                "section.hero": {"display": "flex", "flexDirection": "row", "columnGap": "32px",
                                 "paddingTop": "48px", "paddingRight": "0px",
                                 "paddingBottom": "48px", "paddingLeft": "0px",
                                 "hasMotionLayer": True,
                                 "backgroundImage": "url(\"https://example.com/motion-bg.webp\")"},
                "section.hero>div|hero-copy": {"display": "block", "rect": [0, 0, 584, 220]},
                "section.hero>div|hero-media": {"display": "block", "rect": [616, 0, 584, 320]},
                "div.hero-copy>h1": {
                    "fontSize": "44px", "fontWeight": "700", "lineHeight": "48.4px",
                    "color": "rgb(247, 250, 255)",
                    "rawTokens": {"font-size": "clamp(28px, 4vw, 44px)", "color": "var(--paper)"}
                },
                "div.hero-actions>a|btn btn-primary": {
                    "fontSize": "15px", "fontWeight": "600", "color": "rgb(255, 255, 255)",
                    "backgroundColor": "rgb(18, 161, 80)", "borderRadius": "10px",
                    "paddingTop": "12px", "paddingRight": "20px", "paddingBottom": "12px", "paddingLeft": "20px",
                    "rawTokens": {"background-color": "var(--brand)"},
                    "hover": {"background-color": "#0e7a3d", "color": "#ffffff"}
                },
                "section.cta-final": {"display": "block", "textAlign": "center",
                                      "paddingTop": "56px", "paddingRight": "0px",
                                      "paddingBottom": "56px", "paddingLeft": "0px",
                                      "pseudo": {"before": {"content": "\"\"", "opacity": "0.2"}}},
                "footer.site-footer>p": {"fontSize": "14px", "color": "rgb(143, 161, 184)"}
            },
            "by_signature": {},
            "by_class": {},
            "by_tag": {"img": {"objectFit": "cover"}, "p": {"fontSize": "16px", "color": "rgb(199, 210, 224)"}},
            "media": {
                "375": {
                    "by_scoped": {
                        "div.hero-copy>h1": {"fontSize": "28px"},
                        "section.hero": {"flexDirection": "column"}
                    }
                }
            }
        }
        comp_f = tmp / "computed_mock.json"
        comp_f.write_text(json.dumps(comp_mock), encoding="utf-8")
        bb_f = tmp / "brandbook.json"
        bb_f.write_text(json.dumps({"colors": {
            "brand": {"id": "brand_green", "value": "#12A150"},
            "paper": {"id": "paper_light", "value": "#F7FAFF"},
        }}), encoding="utf-8")
        ir_ef = tmp / "efiel.ir.json"
        el_ef = tmp / "efiel.el.json"
        rc_e1, _, err_e1 = run([PIPE / "extract_ir.py", FIXTURE, "-o", ir_ef, "--computed", comp_f])
        rc_e2, _, err_e2 = run([PIPE / "compile_ir_to_elementor.py", ir_ef, "-o", el_ef,
                                "--brandbook", bb_f, "--allow-stale-schema"])
        rc_e3, out_e3, _ = run([PIPE / "lint_elementor_json.py", el_ef, "--strict-v4"])
        ef_nodes = walk(json.loads(el_ef.read_text(encoding="utf-8")), []) if el_ef.exists() else []

        hero_sec = next((n for n in ef_nodes if "hero" == (n.get("settings") or {}).get("css_classes")), {})
        hero_pad = (hero_sec.get("settings") or {}).get("padding") or {}
        c.add("T25", "S2E-02: padding con lados 0px preservado (48/0/48/0, sin floats .0)",
              hero_pad.get("top") == "48" and hero_pad.get("left") == "0" and rc_e3 == 0,
              f"pad={hero_pad} lint={rc_e3}")

        logo_w = next((n for n in ef_nodes if n.get("widgetType") == "image"
                       and (n.get("settings") or {}).get("image_height")), {})
        card_img = next((n for n in ef_nodes if n.get("widgetType") == "image"
                         and "Icono" in str(((n.get("settings") or {}).get("image") or {}).get("alt", ""))), {})
        footer_p = [n for n in ef_nodes if n.get("widgetType") == "text-editor"
                    and "Latinoamérica" in str((n.get("settings") or {}).get("editor", ""))]
        fp_size = (((footer_p[0].get("settings") or {}).get("typography_font_size") or {}).get("size")
                   if footer_p else None)
        c.add("T26", "S2E-03: by_scoped evita contaminación by_tag en logo y footer",
              (logo_w.get("settings") or {}).get("object-fit") == "contain"
              and (card_img.get("settings") or {}).get("object-fit") == "cover"
              and fp_size == 14,
              f"logo_fit={(logo_w.get('settings') or {}).get('object-fit')} fp_size={fp_size}")

        h1_w = next((n for n in ef_nodes if n.get("widgetType") == "heading"
                     and (n.get("settings") or {}).get("header_size") == "h1"), {})
        h1_s = h1_w.get("settings") or {}
        c.add("T27", "S2E-04: responsive móvil 375px + clamp() fluido en heading",
              (h1_s.get("typography_font_size_mobile") or {}).get("size") == 28
              and (h1_s.get("typography_font_size") or {}).get("unit") == "custom"
              and "clamp(" in str((h1_s.get("typography_font_size") or {}).get("size")),
              f"h1_settings={h1_s}")

        # T28 — S2E-05: clone_elementor_doc.py array PHP, rollback Endurance seguro y purge ?ver=
        _, php_clone, _ = run([PIPE / "clone_elementor_doc.py", "--source-id", "21", "--target-id", "99"])
        _, rb_plan, _ = run([PIPE / "rollback.py", "--post-id", "123", "--backup", el_a, "--json"])
        sys.path.insert(0, str(PIPE))
        import purge_and_verify as pv_mod
        ev_ver = pv_mod.evaluate('<link rel="stylesheet" href="/styles.css?ver=abc987"><img alt="s2e-v1">',
                                 'alt="s2e-v1"', "abc987")
        c.add("T28", "S2E-05: _elementor_page_settings array PHP, Endurance no-estático y CSS ?ver=",
              "update_post_meta($dst, '_elementor_page_settings', $ps);" in php_clone
              and "Endurance_Page_Cache::purge_all()" not in rb_plan
              and ev_ver.get("css_hash_ok") is True,
              f"ev_ver={ev_ver}")

        # T29 — S2E-07: botones con caja/hover, __globals__, columnas 50% (_element_width) y motion guard
        hero_copy = next((n for n in ef_nodes if "hero-copy" == (n.get("settings") or {}).get("css_classes")), {})
        cta_btn = next((n for n in ef_nodes if n.get("widgetType") == "button"
                        and "Agendar" in str((n.get("settings") or {}).get("text", ""))), {})
        cta_sec = next((n for n in ef_nodes if "cta-final" == (n.get("settings") or {}).get("css_classes")), {})
        bs = cta_btn.get("settings") or {}
        c.add("T29", "S2E-07: fidelidad diseñador (hover, __globals__, _element_width=custom, pseudo, motion guard)",
              bs.get("button_background_hover_color") == "#0e7a3d"
              and (bs.get("__globals__") or {}).get("background_color") == "globals/colors?id=brand_green"
              and (hero_copy.get("settings") or {}).get("_element_width") == "custom"
              and "background_image" not in (hero_sec.get("settings") or {})
              and "selector::before" in str((cta_sec.get("settings") or {}).get("custom_css", "")),
              f"btn_globals={bs.get('__globals__')} hero_bg={(hero_sec.get('settings') or {}).get('background_image')}")

        # T30 — S2E-08: round-trip completo en editor Elementor (purga de todas las claves _ws_*)
        rt_payload = json.loads(el_ef.read_text(encoding="utf-8"))
        for n in walk(rt_payload, []):
            st = n.get("settings") or {}
            for k in [k for k in st if k.startswith("_ws_")]:
                st.pop(k, None)
        rt_f = tmp / "roundtrip_saved.el.json"
        rt_f.write_text(json.dumps(rt_payload), encoding="utf-8")
        rc_rt, out_rt, _ = run([PIPE / "lint_elementor_json.py", rt_f, "--strict-v4"])
        c.add("T30", "S2E-08: round-trip editor Elementor (sin claves _ws_*) pasa lint estricto",
              rc_rt == 0 and "PASS" in out_rt, f"exit={rc_rt} {out_rt[:120]}")

        counts = {"nodes": len(nodes), "flex": len(flex), "ids": len(ids)}

    return finish(c, args, counts)


def finish(c, args, counts=None):
    payload = {"ok": c.ok, "counts": counts or {},
               "checks": c.results}
    if args.json:
        out = Path(args.json)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                       encoding="utf-8")
    ok_n = sum(1 for r in c.results if r["ok"])
    print(f"\nRESULTADO: {'PASS' if c.ok else 'FAIL'} "
          f"({ok_n}/{len(c.results)} checks) (exit {0 if c.ok else 1})")
    sys.exit(0 if c.ok else 1)


if __name__ == "__main__":
    main()
