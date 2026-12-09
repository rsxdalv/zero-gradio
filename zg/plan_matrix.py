"""Turn the live extension catalog into a CI matrix: one entry per extension with a public GitHub repository.

    python plan_matrix.py <catalog repo checkout>   # prints {"include": [{"package", "repo", "ref"}]}
"""
import json
import re
import sys

lib = sys.argv[1].rstrip("/") + "/lib/"
seen = {}
for name in ("extensions.json", "extensions.external.json"):
    d = json.load(open(lib + name))
    groups = list(d.get("tabsInGroups", {}).values()) + [d.get("decorators", [])]
    for lst in groups:
        for e in lst:
            if e.get("extension_type") == "decorator":
                continue  # no tab to build
            m = re.match(r"git\+https://github\.com/([^/@#\s]+/[^/@#\s]+?)(?:\.git)?(?:@(\S+))?$", e.get("requirements", ""))
            if m and e["package_name"] not in seen:
                base = m.group(1).split("/")[1]
                # the Python package is the repo's name when it follows the convention (built-ins are listed as extensions.builtin.*)
                pkg = base if base.startswith("tts_webui_extension.") else e["package_name"]
                seen[e["package_name"]] = {"package": pkg, "catalog_name": e["package_name"], "repo": m.group(1), "ref": m.group(2) or ""}
print(json.dumps({"include": list(seen.values())}))
