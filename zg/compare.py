"""L1 compare: the config real Gradio builds against the config the shim builds, for one extension. Pure: two dicts in, a verdict out.

Identity is position, not id: components in layout (DFS) order with Gradio's `form` wrappers skipped; a dependency is its
position in the list. Props are compared only where both sides have them (the shim sends what the extension passed; Gradio
adds its constructor defaults), and the defaults only Gradio has are counted by name so the gap is visible.

Verdicts: pass | diff | implicit-load | shim-gap | shim-error | real-error | both-error
"""
import collections
import json
import re
import sys

TRANSPARENT = {"form"}


def flat(cfg: dict):
    """-> (ordered component list without wrappers, id -> index)."""
    comps = {c["id"]: c for c in cfg["components"]}
    order: list[dict] = []

    def walk(n):
        c = comps.get(n["id"])
        if c is not None and c["type"] not in TRANSPARENT:
            order.append(c)
        for k in n.get("children", []):
            walk(k)

    for k in cfg.get("layout", {}).get("children", []):
        walk(k)
    # components that never made it into the layout (a gr.State, a handler-only block) still count, at the end
    seen = {c["id"] for c in order}
    for c in cfg["components"]:
        if c["id"] not in seen and c["type"] not in TRANSPARENT:
            order.append(c)
    return order, {c["id"]: i for i, c in enumerate(order)}


def deps_of(cfg: dict, idx: dict):
    out, implicit = [], []
    ids = {}
    for d in cfg["dependencies"]:
        if [t[1] for t in d["targets"]] == ["load"] and not d.get("inputs"):
            implicit.append(d)
            continue
        ids[d["id"]] = len(out)
        out.append(d)
    rows = []
    for d in out:
        rows.append(
            {
                "api_name": d.get("api_name"),
                "targets": [[idx.get(t[0]) if t[0] is not None else None, t[1]] for t in d["targets"]],
                "inputs": [idx.get(i, -1) for i in d["inputs"]],
                "outputs": [idx.get(i, -1) for i in d["outputs"]],
                "after": ids.get(d.get("trigger_after")),
                "success_only": bool(d.get("trigger_only_on_success")),
            }
        )
    return rows, implicit


def norm(v):
    return json.loads(json.dumps(v, default=str, sort_keys=True))


def compare(real: dict, shim: dict) -> dict:
    r = {"verdict": "pass", "diffs": [], "missing_defaults": {}, "counts": {}}
    if not real["ok"] and not shim["ok"]:
        r["verdict"] = "both-error"
    elif not real["ok"]:
        r["verdict"] = "real-error"
    elif not shim["ok"]:
        m = re.search(r"gradio shim has no '([^']+)'|cannot import name '([^']+)' from 'gradio'", shim["error"]["message"])
        r["verdict"] = "shim-gap" if m else "shim-error"
        r["gap"] = (m.group(1) or m.group(2)) if m else None
    r["real_error"] = real.get("error")
    r["shim_error"] = shim.get("error")
    r["stubbed"] = sorted({s.split(".")[0] for s in real.get("stubbed", [])})
    if r["verdict"] != "pass":
        return r

    rc, ri = flat(real["config"])
    sc, si = flat(shim["config"])
    r["counts"] = {"components": [len(rc), len(sc)], "dependencies": [len(real["config"]["dependencies"]), len(shim["config"]["dependencies"])]}
    n = min(len(rc), len(sc))
    if len(rc) != len(sc):
        r["diffs"].append(f"component count: real {len(rc)}, shim {len(sc)}")
    defaults = collections.Counter()
    passed = real.get("passed", {})
    not_props = {"render", "key", "every", "inputs", "elem_id", "elem_classes", "interactive"}  # not in /config, or in it as Gradio's own
    for i in range(n):
        a, b = rc[i], sc[i]
        for p in passed.get(str(a["id"]), []):  # the extension passed it, Gradio's config has it, the shim lost it
            if p not in not_props and a["props"].get(p) is not None and p not in b["props"]:
                r["diffs"].append(f"component {i} {a['type']}.{p}: passed by the extension, dropped by the shim")
        if a["type"] != b["type"]:
            r["diffs"].append(f"component {i}: real {a['type']}, shim {b['type']}; later components not compared")
            break
        for p in sorted(set(a["props"]) | set(b["props"])):
            if p in a["props"] and p in b["props"]:
                if norm(a["props"][p]) != norm(b["props"][p]):
                    r["diffs"].append(f"component {i} {a['type']}.{p}: real {json.dumps(norm(a['props'][p]))[:60]}, shim {json.dumps(norm(b['props'][p]))[:60]}")
            elif p in a["props"]:
                defaults[p] += 1
            else:
                r["diffs"].append(f"component {i} {a['type']}.{p}: only in shim")
    r["missing_defaults"] = dict(sorted(defaults.items(), key=lambda kv: (-kv[1], kv[0])))

    rd, rimp = deps_of(real["config"], ri)
    sd, simp = deps_of(shim["config"], si)
    r["counts"]["implicit_load"] = [len(rimp), len(simp)]
    if len(rd) != len(sd):
        r["diffs"].append(f"event count: real {len(rd)}, shim {len(sd)}")
    for i in range(min(len(rd), len(sd))):
        if rd[i] != sd[i]:
            keys = [k for k in rd[i] if rd[i][k] != sd[i][k]]
            r["diffs"].append(f"event {i} ({rd[i]['api_name']}): differs in {', '.join(keys)}")
    if r["diffs"]:
        r["verdict"] = "diff"
    elif len(rimp) != len(simp):
        # Gradio registered page-load events the shim does not model (a callable value=, demo.load): not a structural diff, a gap
        r["verdict"] = "implicit-load"
        r["implicit_load_outputs"] = [[ri.get(o) for o in d["outputs"]] for d in rimp]
    return r


if __name__ == "__main__":
    real, shim = (json.load(open(p)) for p in sys.argv[1:3])
    print(json.dumps(compare(real, shim), indent=1))
