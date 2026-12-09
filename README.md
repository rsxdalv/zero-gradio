# zero-gradio

Convert and validate Gradio extension UIs (TTS WebUI) **without invoking a model**: the goal is to prove that the UI the shim serves
and the frontend draws is equivalent to the UI real Gradio would serve, at every point where the two can be observed from outside.

The plan, the definition of "perfect" and the milestones are in [docs/PLAN.md](docs/PLAN.md). Where it stands:

| level | what | state |
|---|---|---|
| L0 | surface census (static, AST): every Gradio name an extension uses is in `spec/supported.json` | `zg/scan.py`, `zg/census.py` |
| L1 | build parity: the config real Gradio builds equals the shim's | `zg/extract.py`, `zg/compare.py` |
| L2 | wire parity: every component type's `preprocess` / `postprocess` against the shim's `_from_wire` / `_to_wire`, plus which wire-relevant configurations the catalog uses that no case covers | `zg/wire_*.py` |
| L3 | runtime parity: every handler replaced by a stub, the same calls on real Gradio (the browser's queue protocol) and the shim, answers, notices, progress and streamed parts compared | `zg/l3_*.py` |
| L4 | page parity: each tab converted to a Bundled page by the host's own converter, built as an untrusted page, and every button pressed on the page and on the Mirror engine, calls and fields compared | `pages` job (TypeScript, in the host's frontend: `src/ext-pages/pageParity.ts`) |
| L5–L6 | handler contract, renderer | planned |

## State

Last matrix (2026-12-09, shim from `rsxdalv/TTS-WebUI` branch `claude/tender-darwin-4hy97a`): **55 of 55 buildable extensions pass L1; 51 pass L3 and 4 have no handlers (918 calls compared); L2 agrees on 44 of 46 cases with 2 known differences**. 19 catalog entries have no public repo.
Run the workflow with `host_ref` set to the TTS-WebUI ref whose shim you want to test; the nightly run uses `main`.

## The matrix (CI)

`.github/workflows/matrix.yml` reads the live [extension catalog](https://github.com/rsxdalv/tts-webui-extension-catalog), and for each extension with a
public repo clones it, builds its tab under real Gradio 5 and under the shim (from `rsxdalv/TTS-WebUI`, `tts_webui/zero_gradio/shim`), and compares.
Heavy imports (`torch`, ...) are stubbed (`zg/stubs.py`); no handler is called. The run summary is the matrix; the `matrix` artifact has `matrix.md` and `matrix.json`.
It runs on demand, nightly, and when `zg/` or `spec/` change. It executes extension import-time code with a read-only token and no secrets.

## Locally (one extension)

```
python -m venv .venv && .venv/bin/pip install -r requirements-ci.txt
git clone --depth 1 https://github.com/rsxdalv/tts_webui_extension.kokoro ext/tts_webui_extension.kokoro
git clone --depth 1 --filter=blob:none --sparse https://github.com/rsxdalv/TTS-WebUI host && git -C host sparse-checkout set tts_webui
.venv/bin/python zg/run_one.py --package tts_webui_extension.kokoro --ext-dir ext/tts_webui_extension.kokoro --host-dir host --out out/kokoro
```

`zg/scan.py` and `zg/report_scan.py` are the whole-catalog static scan (`python -I zg/scan.py <dir of clones> scan.json`, then `python -I zg/report_scan.py scan.json`).
