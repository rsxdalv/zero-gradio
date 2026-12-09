"""Collect every extension's result.json into one matrix: matrix.json and matrix.md.

    python aggregate.py <dir with <package>/result.json ...> <out dir>
"""
import collections
import glob
import json
import os
import sys


def short(p):
    return p.replace("tts_webui_extension.", "")


def main(src, out, l4_path=None):
    rows = []
    for f in sorted(glob.glob(os.path.join(src, "**", "result.json"), recursive=True)):
        rows.append(json.load(open(f)))
    l4 = json.load(open(l4_path)) if l4_path and os.path.exists(l4_path) else {}
    for r in rows:
        r["l4"] = l4.get(r["package"])
    os.makedirs(out, exist_ok=True)
    json.dump(rows, open(os.path.join(out, "matrix.json"), "w"), indent=1)
    verdicts = collections.Counter(r["l1"]["verdict"] for r in rows)
    gaps = collections.Counter()
    for r in rows:
        for k in r["l0"]["unsupported_names"]:
            gaps[k] += 1
    l3v = collections.Counter((r.get("l3") or {}).get("verdict", "not run") for r in rows)
    L = [f"# zero-gradio matrix: {len(rows)} extensions", "", "## L1 build parity (real Gradio vs shim, no handler run)", ""]
    L += [f"- **{k}**: {v}" for k, v in sorted(verdicts.items(), key=lambda kv: (-kv[1], kv[0]))]
    L += ["", "## L3 runtime parity (stubbed handlers, two calls per event, real Gradio vs shim)", ""]
    L += [f"- **{k}**: {v}" for k, v in sorted(l3v.items(), key=lambda kv: (-kv[1], kv[0]))]
    L += [f"- calls compared: {sum((r.get('l3') or {}).get('calls', 0) for r in rows)}"]
    l4v = collections.Counter((r.get("l4") or {}).get("verdict", "not run") for r in rows)
    ev_total = sum((r.get("l4") or {}).get("events", {}).get("total", 0) for r in rows)
    ev_done = sum((r.get("l4") or {}).get("events", {}).get("ejected", 0) for r in rows)
    L += ["", "## L4 page parity (the tab converted to a Bundled page; its buttons pressed on the page and on the Mirror engine)", ""]
    L += [f"- **{k}**: {v}" for k, v in sorted(l4v.items(), key=lambda kv: (-kv[1], kv[0]))]
    L += [f"- events the converter turns into page functions: {ev_done} of {ev_total}; buttons compared: {sum(len((r.get('l4') or {}).get('buttons', [])) for r in rows)}"]
    L += ["", "## Per extension", "", "| extension | bundled | L1 | components real/shim | events real/shim | implicit load real/shim | L0: names the shim lacks | built with | L3 | L4 | first problem |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in sorted(rows, key=lambda r: (r["l1"]["verdict"], r["package"])):
        l1, c = r["l1"], r["l1"].get("counts") or {}
        prob = ""
        if l1["verdict"] in ("real-error", "both-error", "no-repo") and l1.get("real_error"):
            e = l1["real_error"]; prob = f"real: {e['type']}: {e['message'][:80]}"
        elif l1["verdict"] in ("shim-gap", "shim-error") and l1.get("shim_error"):
            e = l1["shim_error"]; prob = f"shim: {e['type']}: {e['message'][:80]}"
        elif l1["diffs"]:
            prob = l1["diffs"][0][:100]
        built = f"{l1.get('stub_mode') or '-'} stubs:{len(l1.get('stubbed') or [])} fakes:{len(l1.get('env_fakes') or [])}"
        l3 = r.get("l3") or {}
        l3cell = f"{l3['verdict']} ({l3['calls']} calls)" if l3 else "-"
        if l3 and l3["verdict"] == "diff" and not prob:
            d = l3["diffs"][0]
            prob = f"L3 {d['where']} {d['field']}" if isinstance(d, dict) else f"L3 {d}"
        l4r = r.get("l4") or {}
        l4cell = f"{l4r['verdict']} ({l4r['events']['ejected']}/{l4r['events']['total']} events)" if l4r.get("events") else (l4r.get("verdict") or "-")
        if l4r.get("verdict") == "diff" and not prob:
            bad = next((b for b in l4r["buttons"] if b["diffs"]), None)
            prob = f"L4 {bad['button']}: {bad['diffs'][0]}"[:140] if bad else ""
        pair = lambda k: "/".join(map(str, c[k])) if k in c else ""
        L.append("| {} | {} | {} | {} | {} | {} | {} | {} | {} | {} | {} |".format(
            short(r["package"]), "yes" if r.get("bundled_ui") else "", l1["verdict"], pair("components"), pair("dependencies"),
            pair("implicit_load"), ", ".join(r["l0"]["unsupported_names"]) or "-", built, l3cell, l4cell, prob.replace("|", "\\|")))
    L += ["", "## Names the shim lacks, by number of extensions that use them", ""]
    L += [f"- `{k}`: {v}" for k, v in sorted(gaps.items(), key=lambda kv: (-kv[1], kv[0]))] or ["- none"]
    d = collections.Counter()
    for r in rows:
        for k, v in (r["l1"].get("missing_defaults") or {}).items():
            d[k] += 1
    L += ["", "## Props real Gradio sends that the shim does not (extensions affected)", ""]
    L += [f"- `{k}`: {v}" for k, v in sorted(d.items(), key=lambda kv: (-kv[1], kv[0]))[:30]] or ["- none"]
    open(os.path.join(out, "matrix.md"), "w").write("\n".join(L) + "\n")
    print("\n".join(L[:12]))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None)
