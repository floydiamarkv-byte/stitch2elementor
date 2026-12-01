# stitch2elementor — Documentation (v28)

Reference documentation for the stitch2elementor skill. The agent entrypoint is
`SKILL.md` at the package root; everything here is supporting depth.

## Files in this folder

| File | Purpose |
|---|---|
| `elementor-json-schema.md` | Complete Elementor Flexbox JSON structure reference with examples. |
| `widget-mapping.md` | HTML element → Elementor widget mapping with JSON examples. |
| `examples.md` | Full input/output examples (hero, features grid, CTA section). |
| `gotchas.md` | Critical real-world issues. Read before generating any JSON. |

## Related paths (package root)

| Path | Purpose |
|---|---|
| `SKILL.md` | Agent entrypoint — menu, pipeline stages E0–E5/S1–S5, guardrails R0–R26, checklist |
| `pipeline/` | Deterministic stages: E1 extract, E2 compile, E3 lint, E4.5 purge-verify, S1 build, schema probe |
| `templates/` | Fill-in artifacts (page manifest, screen map, design system, state memory) |
| `fixtures/` | Synthetic Stitch HTML used by the autotest (no client data) |
| `tests/` | `selftest.py` (E1→E3 functional) and `contract_test.py` (doc↔disk↔CLI contract) |
| `CHANGELOG.md` | Version history; historical entries cite files that no longer ship |

## Verifying the package

```bash
python3 tests/selftest.py       # E1→E3 on the fixture + 22 contract checks
python3 tests/contract_test.py  # every documented path/flag exists for real
```

Both must exit 0. `contract_test.py` exists precisely so documentation cannot
drift away from the files on disk again (the v22–v27 lineage documented
the old `scripts` prefix while the files lived in `pipeline/`).
