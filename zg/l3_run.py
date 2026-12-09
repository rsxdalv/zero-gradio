"""L3 runtime parity, one side: build an extension's tab, replace every handler with a seeded stub, serve it and drive each event twice.

    python l3_run.py <real|shim> <package> <out.json>

The stub has the handler's place and none of its body: it records what it was handed (the Python values after preprocessing, which
is what the wire format is for), emits one Info and one progress step, and returns a value of the right kind for each output
component (a generator handler yields twice). Nothing of the extension's own handler code runs, so no model is loaded.

Real Gradio is driven the way the browser does (POST /gradio_api/queue/join, then the event stream of the session); the shim
by its own call API (POST /gradio_api/call/<api>, then the event stream). Both answers are reduced to the same plain form
(wire_cases.norm) and written out; l3_compare.py sets them side by side.
"""
import inspect
import json
import os
import socket
import sys
import tempfile
import threading
import time
import traceback
import uuid

os.environ.setdefault("GRADIO_ANALYTICS_ENABLED", "False")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wire_cases as wc  # noqa: E402

side, pkg, out_path = sys.argv[1], sys.argv[2], sys.argv[3]
ROOT = tempfile.mkdtemp(prefix="zg-l3-")
RECEIVED: list[dict] = []  # what each stub was handed, in call order
COUNT: dict[str, int] = {}


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# ---------------------------------------------------------------------------- stub values, by component type


def sample_file(kind: str) -> str:
    path = os.path.join(ROOT, f"sample.{kind}")
    if not os.path.exists(path):
        wc.make_file(kind, ROOT)
    return path


def output_value(c: dict, n: int, stage: int, received):
    """A value a handler could return for output component `c` (a /config entry). `n` is the call number, `stage` the yield."""
    import numpy as np

    t, p = c["type"], c.get("props", {})
    choices = [x[1] if isinstance(x, (list, tuple)) else x for x in (p.get("choices") or [])]
    if t in ("textbox", "markdown", "html", "code"):
        return json.dumps(received, sort_keys=True, default=str)[:1500] + f" #{n}.{stage}"
    if t == "json":
        return {"received": received, "call": n, "stage": stage}
    if t == "number":
        return float(n * 10 + stage)
    if t == "slider":
        return p.get("minimum", 0)
    if t == "checkbox":
        return stage == 0
    if t in ("dropdown", "radio"):
        return choices[(n + stage) % len(choices)] if choices else None
    if t == "checkboxgroup":
        return choices[:1]
    if t == "colorpicker":
        return "#00ff00"
    if t == "label":
        return {"alpha": 0.75, "beta": 0.25}
    if t == "button":
        return f"stub {n}"
    if t == "audio":
        return 8000, (np.arange(80) % 7 * 100 + n).astype("<i2")
    if t == "image":
        return (np.arange(48).reshape(4, 4, 3) * 5 + n).astype("uint8")
    if t == "gallery":
        return [sample_file("png")]
    if t in ("file", "downloadbutton"):
        return sample_file("txt")
    if t == "video":
        return None  # a clip needs ffmpeg on the real side
    if t == "dataframe":
        return [[n, stage], [3, 4]]
    if t == "state":
        return n * 100 + stage  # carried to the next call, which shows it in `received`
    if t in ("row", "column", "group", "accordion", "tabs", "tabitem", "form"):
        return {"__type__": "update", "visible": True}  # a layout block can only be updated, not given a value
    return None


def input_value(c: dict, k: int, upload):
    """A wire value a page could send for input component `c` (a /config entry), the k-th time."""
    t, p = c["type"], c.get("props", {})
    choices = [x[1] if isinstance(x, (list, tuple)) else x for x in (p.get("choices") or [])]
    if t in ("textbox", "code", "markdown"):
        return f"stub text {k}"
    if t == "number":
        lo, hi = p.get("minimum"), p.get("maximum")
        v = k + 1 if lo is None else lo + k
        return min(v, hi) if hi is not None else v
    if t == "slider":
        lo, hi = p.get("minimum", 0), p.get("maximum", 100)
        return lo if k == 0 else hi
    if t == "checkbox":
        return k == 0
    if t in ("dropdown", "radio"):
        return choices[k % len(choices)] if choices else None
    if t == "checkboxgroup":
        return choices[: k + 1]
    if t == "colorpicker":
        return "#0000ff"
    if t == "audio":
        return upload("wav")
    if t == "image":
        return upload("png")
    if t == "file":
        f = upload(file_kind(p.get("file_types")))
        return [f] if p.get("file_count") == "multiple" else f
    if t == "dataframe":
        return {"headers": ["a", "b"], "data": [[1, 2], [3 + k, 4]], "metadata": None}  # what the browser sends
    if t == "dataset":
        return 0
    return None  # state (a placeholder), video (needs ffmpeg), buttons, anything not an input


def effective(comp: dict, v):
    """What an answer does to its component: Gradio sends a full update (every prop, and the value), the shim the bare value or a
    partial update. Reduce both to the value plus the props that differ from what the component already has."""
    props = comp.get("props", {})
    if comp.get("type") == "audio" and props.get("streaming"):
        # Gradio delivers a streaming audio output as a live stream of chunks (HLS); the shim hands over the finished file.
        # A known difference (listed in the report), not compared.
        return {"known": "streaming audio output"}
    if isinstance(v, dict) and v.get("__type__") == "update":
        # Gradio's /config holds the defaults the extension did not pass (visible is True); the shim's does not
        defaults = {"visible": True}
        eff = {k: x for k, x in v.items() if k != "__type__" and (k == "value" or wc.norm(x) != wc.norm(props.get(k, defaults.get(k))))}
        return wc.norm(eff)
    return wc.norm({"value": v})


def file_kind(types) -> str:
    """What to upload for a File that accepts `types` (extensions like ".npz", or kinds like "audio"): a file that is allowed."""
    for t in types or []:
        t = str(t)
        if t.startswith("."):
            return t
        if t in ("audio", "image", "video", "text"):
            return {"audio": "wav", "image": "png", "video": "mp4", "text": "txt"}[t]
    return "txt"


def comparable(args):
    out = []
    for a in args:
        if isinstance(a, dict) and any(not isinstance(k, str) for k in a):  # a handler that takes its inputs as a set
            a = {str(getattr(k, "_id", k)): v for k, v in a.items()}
        out.append(wc.norm_path_value(a))
    return out


# ---------------------------------------------------------------------------- stubbing the handlers


def stub_for(gr, dep: dict, comps: dict, orig, as_dict: bool):
    api = dep["api_name"]
    outs = [comps[i] for i in dep["outputs"]]
    is_gen = inspect.isgeneratorfunction(orig) or inspect.isasyncgenfunction(orig)
    n_in = 1 if as_dict else len(dep["inputs"])

    def values(received, n, stage):
        v = [output_value(c, n, stage, received) for c in outs]
        return v[0] if len(v) == 1 else tuple(v) if v else None

    def start(args):
        """Gradio hands a Progress to a positional parameter that has one as its default, and only there."""
        COUNT[api] = n = COUNT.get(api, 0) + 1
        received = comparable(args[:n_in])
        RECEIVED.append({"api": api, "call": n, "args": received})
        (args[n_in] if len(args) > n_in else gr.Progress())(0.5, desc="stub half")
        gr.Info("stub info")
        time.sleep(0.35)  # real Gradio polls for progress; a handler that returns at once never shows any
        return received, n

    if is_gen:

        def stub(*args):
            received, n = start(args)
            yield values(received, n, 0)
            yield values(received, n, 1)

    else:

        def stub(*args):
            received, n = start(args)
            return values(received, n, 0)

    params = [inspect.Parameter(f"a{i}", inspect.Parameter.POSITIONAL_ONLY) for i in range(n_in)]
    params.append(inspect.Parameter("progress", inspect.Parameter.POSITIONAL_OR_KEYWORD, default=gr.Progress()))
    stub.__signature__ = inspect.Signature(params)
    return stub


def install_stubs(gr, blocks, cfg):
    comps = {c["id"]: c for c in cfg["components"]}
    stubbed = []
    for dep in cfg["dependencies"]:
        if not dep.get("api_name") or not dep.get("backend_fn"):
            continue
        # Examples' own load_example is Gradio's code, not the extension's: let it run, it is part of what is compared
        if any(comps.get(t[0], {}).get("type") == "dataset" for t in dep["targets"] if t[0] is not None):
            continue
        if side == "real":
            bf = blocks.fns[dep["id"]]
            bf.fn = stub_for(gr, dep, comps, bf.fn, bool(getattr(bf, "inputs_as_dict", False)))
            bf.tracks_progress = True  # Gradio decides this when the handler is registered, from its signature; the stub has a Progress
        else:
            blocks.fns[dep["id"]] = stub_for(gr, dep, comps, blocks.fns.get(dep["id"]), bool(blocks.dict_inputs.get(dep["id"])))
        stubbed.append(dep["id"])
    if side == "real":
        blocks.progress_tracking = True
    return comps, stubbed


# ---------------------------------------------------------------------------- the two ways of driving a call


def sse(resp):
    """Server-sent events as (event, data) pairs, `data` still text."""
    ev = None
    for line in resp.iter_lines():
        if line.startswith("event:"):
            ev = line[6:].strip()
        elif line.startswith("data:"):
            yield ev, line[5:].strip()
            ev = None


def main() -> None:
    import extract

    res: dict = {"side": side, "package": pkg, "calls": [], "ok": False}
    try:
        gr, blocks = extract.prepare(pkg, res)
        import stubs

        stubs.uninstall()
        import httpx

        cfg = blocks.get_config_file() if side == "real" else blocks.config()
        cfg = json.loads(json.dumps(cfg, default=str))
        comps, stubbed = install_stubs(gr, blocks, cfg)
        res["stubbed_handlers"] = len(stubbed)

        if side == "real":
            port = free_port()
            blocks.launch(prevent_thread_lock=True, quiet=True, server_name="127.0.0.1", server_port=port, show_error=True, show_api=True)
            base = f"http://127.0.0.1:{port}"
        else:
            import uvicorn
            from tts_webui.zero_gradio import shim_harness

            gr.file_sink = shim_harness._file_sink
            gr.audio_sink = shim_harness._audio_sink
            gr.upload_check = shim_harness._is_upload
            port = free_port()
            app = shim_harness.make_app(blocks)
            server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
            threading.Thread(target=server.run, daemon=True).start()
            base = f"http://127.0.0.1:{port}"
        client = httpx.Client(base_url=base, timeout=60)
        for _ in range(100):  # wait for the server
            try:
                if client.get("/config").status_code == 200:
                    break
            except httpx.HTTPError:
                time.sleep(0.1)

        def upload(kind: str) -> dict:
            if kind.startswith("."):  # a file with that extension, whatever is in it
                path = os.path.join(ROOT, f"sample{kind}")
                with open(path, "wb") as f:
                    f.write(b"stub\n")
            else:
                path = wc.make_file(kind, ROOT) if not os.path.exists(os.path.join(ROOT, f"sample.{kind}")) else os.path.join(ROOT, f"sample.{kind}")
            with open(path, "rb") as f:
                r = client.post("/gradio_api/upload", files={"files": (os.path.basename(path), f.read())})
            r.raise_for_status()
            return {"path": r.json()[0], "orig_name": os.path.basename(path), "meta": {"_type": "gradio.FileData"}}

        session = uuid.uuid4().hex

        def call(dep: dict, data: list) -> dict:
            rec = {"infos": [], "progress": [], "ngen": 0, "out": None, "error": None}
            if side == "real":
                eid = client.post("/gradio_api/queue/join", json={"data": data, "fn_index": dep["id"], "session_hash": session}).json()["event_id"]
                with client.stream("GET", "/gradio_api/queue/data", params={"session_hash": session}) as r:
                    for _, raw in sse(r):
                        msg = json.loads(raw)
                        if msg.get("event_id") not in (None, eid):
                            continue
                        kind = msg.get("msg")
                        if kind == "log":
                            rec["infos"].append([msg.get("level"), msg.get("log")])
                        elif kind == "progress":
                            for pd in msg.get("progress_data") or []:
                                if pd.get("desc"):
                                    rec["progress"].append([pd["desc"], round(pd.get("progress") or 0, 3)])
                        elif kind == "process_generating":
                            rec["ngen"] += 1
                        elif kind == "process_completed":
                            o = msg.get("output") or {}
                            if msg.get("success") is False or o.get("error"):
                                rec["error"] = str(o.get("error") or "error")[:200]
                            else:
                                rec["out"] = [effective(comps[i], v) for i, v in zip(dep["outputs"], o.get("data") or [])]
                            break
            else:
                eid = client.post(f"/gradio_api/call/{dep['api_name']}", json={"data": data}).json()["event_id"]
                with client.stream("GET", f"/gradio_api/call/{dep['api_name']}/{eid}") as r:
                    for ev, raw in sse(r):
                        payload = json.loads(raw) if raw != "null" else None
                        if ev == "info":
                            rec["infos"].append([payload.get("level"), payload.get("message")])
                        elif ev == "progress":
                            if payload.get("desc"):
                                rec["progress"].append([payload["desc"], round(payload.get("fraction") or 0, 3)])
                        elif ev == "generating":
                            rec["ngen"] += 1
                        elif ev == "complete":
                            rec["out"] = [effective(comps[i], v) for i, v in zip(dep["outputs"], payload or [])]
                            break
                        elif ev == "error":
                            rec["error"] = str(payload)[:200]
                            break
            rec["progress"] = sorted({tuple(x) for x in rec["progress"]})
            rec["progress"] = [list(x) for x in rec["progress"]]
            return rec

        for dep in cfg["dependencies"]:
            if dep["id"] not in stubbed and not (dep.get("api_name") and dep.get("backend_fn")):
                continue
            for k in range(2):
                data = [input_value(comps[i], k, upload) for i in dep["inputs"]]
                before = len(RECEIVED)
                try:
                    rec = call(dep, data)
                except Exception as e:  # noqa: BLE001
                    rec = {"infos": [], "progress": [], "ngen": 0, "out": None, "error": f"{type(e).__name__}: {str(e)[:160]}"}
                rec.update(api=dep["api_name"], call=k, received=[r["args"] for r in RECEIVED[before:]])
                res["calls"].append(rec)
        res["ok"] = True
    except BaseException as e:  # noqa: BLE001
        tb = traceback.extract_tb(e.__traceback__)
        res["error"] = {"type": type(e).__name__, "message": str(e)[:300], "where": f"{tb[-1].filename.split('site-packages/')[-1]}:{tb[-1].lineno}" if tb else ""}
    json.dump(res, open(out_path, "w"), indent=1, default=str)
    print(side, pkg, "ok" if res["ok"] else "FAIL", len(res["calls"]), "calls")
    os._exit(0)  # the servers run in threads; do not wait for them


if __name__ == "__main__":
    main()
