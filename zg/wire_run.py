"""L2 wire parity, one side: run every case under whichever `gradio` is first on the path and print what came out.

    python wire_run.py <real|shim> <out.json>

Real Gradio: component.preprocess(data_model(**wire)) and component.postprocess(value). Shim: gr._from_wire and gr._to_wire.
No handler and no model; the only files are the small ones wire_cases makes.
"""
import json
import os
import shutil
import sys
import tempfile
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
side = sys.argv[1]
root = tempfile.mkdtemp(prefix="zg-wire-")
# real Gradio copies an uploaded file into its own temp folder, which has to exist (a fresh machine has none)
os.environ["GRADIO_TEMP_DIR"] = os.path.join(root, "gradio-tmp")
os.makedirs(os.environ["GRADIO_TEMP_DIR"], exist_ok=True)
import gradio as gr  # noqa: E402
import wire_cases as wc  # noqa: E402
captured: list[dict] = []

if side == "shim":
    gr.upload_check = lambda p: True  # the cases name files of their own

    def sink(data, name, mime):
        path = os.path.join(root, f"out-{len(captured)}-{name}")
        with open(path, "wb") as f:
            f.write(data)
        captured.append(path)
        return {"path": path, "orig_name": name, "mime_type": mime}

    gr.file_sink = sink


def real_in(comp, wire):
    dm = getattr(comp, "data_model", None)
    if dm is not None and wire is not None:
        wire = dm(**wire) if isinstance(wire, dict) else dm(root=wire)
    return comp.preprocess(wire)


def run_in(comp, wire):
    if side == "real":
        return real_in(comp, wire)
    return gr._from_wire(comp, wire)


def run_out(comp, value):
    if side == "real":
        return comp.postprocess(value)
    return gr._to_wire(comp, value)


def attempt(fn):
    try:
        return {"ok": wc.norm_path_value(fn()) if False else fn()}
    except BaseException as e:  # noqa: BLE001
        return {"error": f"{type(e).__name__}: {str(e)[:160]}"}


results = []
for c in wc.CASES:
    row = {"id": c["id"], "comp": c["comp"], "props": c["props"], "known": c.get("known"), "in": [], "out": []}
    try:
        make = getattr(gr, c["comp"])
        comp = make(**c["props"])
    except BaseException as e:  # noqa: BLE001
        row["build_error"] = f"{type(e).__name__}: {str(e)[:160]}"
        results.append(row)
        continue
    if side == "real":
        row["key"] = wc.config_key(comp.get_block_name(), comp.get_config())
    for w in c["in"]:
        r = attempt(lambda w=w: run_in(comp, wc.resolve_in(w, root)))
        if "ok" in r:
            r = {"ok": wc.norm_path_value(r["ok"])}
        row["in"].append({"wire": w, **r})
    for v in c["out"]:
        r = attempt(lambda v=v: run_out(comp, wc.resolve_out(v, root)))
        if "ok" in r:
            r = {"ok": wc.norm(r["ok"])}
        row["out"].append({"value": v, **r})
    results.append(row)

json.dump({"side": side, "gradio": getattr(gr, "__version__", "?"), "results": results}, open(sys.argv[2], "w"), indent=1, default=str)
shutil.rmtree(root, ignore_errors=True)
print(side, len(results), "cases")
