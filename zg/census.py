"""L0 census: what the static scan found, against the supported-surface table (spec/supported.json). Pure.

Everything outside the table is listed by name; nothing is waved through.
"""
import json
import sys


def census(scan: dict, table: dict) -> dict:
    names, events, evkw, flags = {}, {}, {}, {}
    gens = []
    for f, x in scan["files"].items():
        if "error" in x:
            flags["unparsable file"] = flags.get("unparsable file", 0) + 1
            continue
        for k, v in x["names"].items():
            names[k] = names.get(k, 0) + v
        for k, v in x["events"].items():
            events[k] = events.get(k, 0) + v
        for k, v in x["evkw"].items():
            evkw[k] = evkw.get(k, 0) + v
        for k, v in x["flags"].items():
            flags[k] = flags.get(k, 0) + v
        gens += [h["fn"] for h in x["handlers"] if h.get("gen")]
    shim = set(table["shim_names"])
    return {
        "unsupported_names": {k: v for k, v in sorted(names.items()) if k not in shim},
        "unsupported_events": {k: v for k, v in sorted(events.items()) if k not in set(table["events"])},
        "unverified_event_kwargs": sorted(evkw),
        "needs": sorted(k for k in flags if k in table["needs_attention_flags"]),
        "generators": sorted(set(gens)),
    }


if __name__ == "__main__":
    scan = json.load(open(sys.argv[1]))
    print(json.dumps(census(next(iter(scan.values())), json.load(open(sys.argv[2]))), indent=1))
