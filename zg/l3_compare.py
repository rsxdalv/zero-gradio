"""L3 runtime parity: the two sides of l3_run, compared call by call. Pure.

    python l3_compare.py real.json shim.json [out.json]

Per call: what the handler was handed (`received`), the answer (`out`), how many partial answers a generator streamed (`ngen`), the notices
(`infos`), the progress steps and whether it failed. Verdict: pass | diff | real-error | shim-error | both-error | no-calls.
"""
import json
import sys

FIELDS = ("received", "out", "ngen", "infos", "progress")


def compare(real: dict, shim: dict) -> dict:
    r = {"verdict": "pass", "calls": 0, "diffs": [], "stubbed_handlers": [real.get("stubbed_handlers"), shim.get("stubbed_handlers")]}
    if not real.get("ok") and not shim.get("ok"):
        r["verdict"] = "both-error"
    elif not real.get("ok"):
        r["verdict"] = "real-error"
    elif not shim.get("ok"):
        r["verdict"] = "shim-error"
    r["real_error"], r["shim_error"] = real.get("error"), shim.get("error")
    if r["verdict"] != "pass":
        return r
    rc, sc = real["calls"], shim["calls"]
    r["calls"] = len(rc)
    if len(rc) != len(sc):
        r["diffs"].append(f"call count: real {len(rc)}, shim {len(sc)}")
    for a, b in zip(rc, sc):
        where = f"{a['api']} #{a['call']}"
        if (a["error"] is None) != (b["error"] is None):
            r["diffs"].append({"where": where, "field": "error", "real": a["error"], "shim": b["error"]})
            continue
        if a["error"] is not None:
            continue  # both failed: the same call has the same fault, the wording differs
        for f in FIELDS:
            if a[f] != b[f]:
                r["diffs"].append({"where": where, "field": f, "real": a[f], "shim": b[f]})
    if not rc:
        r["verdict"] = "no-calls"
    elif r["diffs"]:
        r["verdict"] = "diff"
    return r


if __name__ == "__main__":
    res = compare(json.load(open(sys.argv[1])), json.load(open(sys.argv[2])))
    print(json.dumps(res, indent=1, default=str)[:6000])
