"""L2 wire parity: the two sides of wire_run, compared. Pure.

    python wire_compare.py real.json shim.json [out.md]

A row is `same`, or `diff` (both answered, differently), or `real-only` / `shim-only` (one refused). Verdict: a case passes when every
input and output is `same`.
"""
import json
import sys


def compare(real: dict, shim: dict) -> dict:
    rows = []
    shim_by = {r["id"]: r for r in shim["results"]}
    for r in real["results"]:
        s = shim_by.get(r["id"])
        row = {"id": r["id"], "comp": r["comp"], "props": r["props"], "known": r.get("known"), "key": r.get("key"), "items": []}
        if s is None:
            row["status"] = "missing"
        elif "build_error" in r or "build_error" in s:
            row["status"] = "build"
            row["detail"] = {"real": r.get("build_error"), "shim": s.get("build_error")}
        else:
            for kind in ("in", "out"):
                for a, b in zip(r[kind], s[kind]):
                    key = "wire" if kind == "in" else "value"
                    if "ok" in a and "ok" in b:
                        st = "same" if a["ok"] == b["ok"] else "diff"
                    elif "error" in a and "error" in b:
                        st = "same"  # both refuse
                    else:
                        st = "real-only" if "ok" in a else "shim-only"
                    if st != "same":
                        row["items"].append({"dir": kind, "case": json.dumps(a[key])[:80], "status": st, "real": a.get("ok", a.get("error")), "shim": b.get("ok", b.get("error"))})
            row["status"] = "same" if not row["items"] else "known" if row["known"] else "diff"
        rows.append(row)
    return {
        "gradio": real.get("gradio"),
        "rows": rows,
        "same": sum(r["status"] == "same" for r in rows),
        "known": sum(r["status"] == "known" for r in rows),
        "total": len(rows),
    }


def markdown(res: dict) -> str:
    L = [f"# wire parity (L2), real Gradio {res['gradio']} against the shim: {res['same']} of {res['total']} cases the same, {res['known']} known differences", "", "| case | component | status | differences |", "|---|---|---|---|"]
    for r in res["rows"]:
        det = "; ".join(f"{i['dir']} {i['case']}: {i['status']}" for i in r["items"][:3]) or (json.dumps(r.get("detail")) if r.get("detail") else "")
        L.append(f"| {r['id']} | {r['comp']} | {r['status']} | {det.replace('|', '/')} |")
    for r in res["rows"]:
        if r["items"]:
            L += ["", f"### {r['id']} ({r['comp']}, {json.dumps(r['props'])})"] + ([f"Known, on purpose: {r['known']}"] if r["known"] else [])
            for i in r["items"]:
                L.append(f"- {i['dir']} `{i['case']}` **{i['status']}**\n  - real: `{json.dumps(i['real'])[:200]}`\n  - shim: `{json.dumps(i['shim'])[:200]}`")
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    res = compare(json.load(open(sys.argv[1])), json.load(open(sys.argv[2])))
    md = markdown(res)
    if len(sys.argv) > 3:
        open(sys.argv[3], "w").write(md)
        json.dump(res, open(sys.argv[3].rsplit(".", 1)[0] + ".json", "w"), indent=1)
    print(md if len(sys.argv) <= 3 else md.split("\n")[0])
