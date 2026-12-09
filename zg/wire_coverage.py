"""L2 coverage: which wire-relevant component configurations the catalog uses, and which of them a wire case covers. Pure.

    python wire_coverage.py <dir with <package>/real.json ...> <wire.json from wire_compare> [out.md]

A component is `type + the values of WIRE_PROPS` (wire_cases.config_key). Output-only text and layout types need no case (NO_WIRE).
"""
import collections
import glob
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import wire_cases as wc  # noqa: E402


def used(results_dir: str) -> dict[str, set[str]]:
    keys: dict[str, set[str]] = collections.defaultdict(set)
    for f in sorted(glob.glob(os.path.join(results_dir, "**", "real.json"), recursive=True)):
        d = json.load(open(f))
        if not d.get("ok"):
            continue
        pkg = d["package"].replace("tts_webui_extension.", "")
        for c in d["config"]["components"]:
            if c["type"] not in wc.NO_WIRE:
                keys[wc.config_key(c["type"], c["props"])].add(pkg)
    return keys


def coverage(results_dir: str, wire: dict) -> dict:
    covered = {r["key"] for r in wire["rows"] if r.get("key")}
    clean = {r["key"] for r in wire["rows"] if r.get("key") and r["status"] in ("same", "known")}
    keys = used(results_dir)
    rows = [{"key": k, "extensions": sorted(v), "covered": k in covered, "passes": k in clean} for k, v in sorted(keys.items())]
    return {"rows": rows, "covered": sum(r["covered"] for r in rows), "total": len(rows)}


def markdown(cov: dict) -> str:
    L = [f"# wire coverage: {cov['covered']} of {cov['total']} wire-relevant component configurations in the catalog have a case", "", "| configuration | used by | case |", "|---|---|---|"]
    for r in sorted(cov["rows"], key=lambda r: (r["covered"], r["key"])):
        L.append(f"| `{r['key']}` | {len(r['extensions'])}: {', '.join(r['extensions'][:6])}{'…' if len(r['extensions']) > 6 else ''} | {'passes' if r['passes'] else 'covered, differs' if r['covered'] else '**none**'} |")
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    import wire_compare

    cov = coverage(sys.argv[1], json.load(open(sys.argv[2])) if sys.argv[2].endswith("wire.json") else wire_compare.compare(*[json.load(open(p)) for p in sys.argv[2].split(",")]))
    md = markdown(cov)
    if len(sys.argv) > 3:
        open(sys.argv[3], "w").write(md)
    print(md.split("\n")[0])
