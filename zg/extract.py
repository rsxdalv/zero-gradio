"""L1 extract: build an extension's tab under whichever `gradio` is first on the path and dump its /config.

    python extract.py <package> <out.json>

Runs the extension's own `extension__tts_generation_webui()` inside `gr.Blocks()`. No handler is called and no model is loaded.
Always writes <out.json> and exits 0: a build that fails is a result ({"ok": false, "error": ...}), not a crash.
"""
import importlib
import json
import os
import sys
import tempfile
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
# the one build-time call the host's helpers make to the Go core: hand its answer over instead (decorators: none)
os.environ.setdefault("TTS_WEBUI_DECORATORS", json.dumps({"outer": {"extensions": []}, "inner": {"extensions": []}}))
os.environ.pop("TTS_CORE_URL", None)


def prepare(pkg: str, res: dict | None = None):
    """Install the import stubs and build-time fakes, import the extension and build its tab. Returns (gradio, blocks).
    `res` (if given) gets the gradio version, the stub mode, and, as they fill in, what was stubbed and faked."""
    res = res if res is not None else {}
    os.chdir(tempfile.mkdtemp(prefix="zg-"))  # relative paths an extension writes or reads land in a scratch folder
    import gradio as gr  # first: Gradio's own optional imports must fail normally
    import stubs

    # what real Gradio imports eagerly, the shim does not: load the installed ones now, or a stub would answer when
    # tqdm (IPython), fastapi (email_validator) and friends look for their optional imports later
    for lib in ("tqdm", "tqdm.auto", "fastapi", "pydantic", "uvicorn", "requests", "httpx", "PIL", "numpy", "pandas", "huggingface_hub"):
        try:
            importlib.import_module(lib)
        except Exception:  # noqa: BLE001 - not installed is fine
            pass
    stubs.MODE = os.environ.get("ZG_STUB_MODE", "strict")
    res["stub_mode"] = stubs.MODE
    stubs.install()
    import env

    env.install()
    res["gradio"] = getattr(gr, "__version__", "?")
    mod = importlib.import_module(f"{pkg}.main")
    entry = getattr(mod, "extension__tts_generation_webui")
    with gr.Blocks() as blocks:
        entry()
    return gr, blocks


def main(pkg: str, out: str) -> None:
    t0 = time.time()
    res: dict = {"package": pkg, "ok": False}
    try:
        gr, blocks = prepare(pkg, res)
        cfg = blocks.get_config_file() if hasattr(blocks, "get_config_file") else blocks.config()
        res.update(ok=True, config=json.loads(json.dumps(cfg, default=str)))
        # real Gradio remembers which props the extension passed; the shim must keep every one of them (L1 compare)
        res["passed"] = {str(b._id): sorted(getattr(b, "constructor_args", None) or {}) for b in getattr(blocks, "blocks", {}).values() if getattr(b, "constructor_args", None)}
    except BaseException as e:  # noqa: BLE001 - SystemExit from a module counts as a failed build too
        tb = traceback.extract_tb(e.__traceback__)
        where = next((f"{f.filename.split('site-packages/')[-1]}:{f.lineno}" for f in reversed(tb)), "")
        res["error"] = {"type": type(e).__name__, "message": str(e)[:400], "where": where}
    try:
        import env
        import stubs

        res["stubbed"] = list(stubs.STUBBED)
        res["env_fakes"] = list(env.LOG)
    except Exception:  # noqa: BLE001
        res["stubbed"], res["env_fakes"] = [], []
    res["seconds"] = round(time.time() - t0, 2)
    with open(out, "w") as f:
        json.dump(res, f, indent=1)
    print(("ok " if res["ok"] else "FAIL ") + (res.get("error", {}).get("message", "") or f"{len(res['config']['components'])} components"))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
