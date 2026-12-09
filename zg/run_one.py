"""One extension, every level that exists so far (L0 census, L1 build parity). Writes <out>/result.json.

    python run_one.py --package tts_webui_extension.kokoro --ext-dir <clone> --host-dir <TTS-WebUI checkout> --out <dir>

Run it with the Python that has `gradio>=5,<6` installed. The extension's code is imported (its tab builder runs); no handler is called.
"""
import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import census  # noqa: E402
import compare  # noqa: E402
import l3_compare  # noqa: E402


def build(pkg, pythonpath, out, timeout, mode="strict"):
    env = {**os.environ, "ZG_STUB_MODE": mode, "PYTHONPATH": os.pathsep.join(pythonpath), "PYTHONDONTWRITEBYTECODE": "1", "HF_HUB_OFFLINE": "1"}
    env.pop("TTS_CORE_URL", None)
    try:
        subprocess.run([sys.executable, os.path.join(HERE, "extract.py"), pkg, out], env=env, capture_output=True, text=True, timeout=timeout)
        return json.load(open(out))
    except subprocess.TimeoutExpired:
        return {"package": pkg, "ok": False, "error": {"type": "Timeout", "message": f"build over {timeout}s", "where": ""}}
    except (OSError, ValueError) as e:
        return {"package": pkg, "ok": False, "error": {"type": type(e).__name__, "message": f"extract produced no result: {e}", "where": ""}}


def run_l3(pkg, pythonpath_real, pythonpath_shim, out_dir, mode, timeout):
    """L3: the same stubbed handlers and the same calls on real Gradio and on the shim, answers compared (l3_run.py, l3_compare.py)."""
    sides = {}
    for side, pp in (("real", pythonpath_real), ("shim", pythonpath_shim)):
        out = os.path.join(out_dir, f"l3-{side}.json")
        env = {**os.environ, "ZG_STUB_MODE": mode, "PYTHONPATH": os.pathsep.join(pp), "PYTHONDONTWRITEBYTECODE": "1", "HF_HUB_OFFLINE": "1"}
        env.pop("TTS_CORE_URL", None)
        try:
            subprocess.run([sys.executable, os.path.join(HERE, "l3_run.py"), side, pkg, out], env=env, capture_output=True, text=True, timeout=timeout)
            sides[side] = json.load(open(out))
        except subprocess.TimeoutExpired:
            sides[side] = {"ok": False, "error": {"type": "Timeout", "message": f"over {timeout}s", "where": ""}}
        except (OSError, ValueError) as e:
            sides[side] = {"ok": False, "error": {"type": type(e).__name__, "message": f"l3_run produced no result: {e}", "where": ""}}
    res = l3_compare.compare(sides["real"], sides["shim"])
    res["diffs"] = res["diffs"][:30]
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--package", required=True)
    ap.add_argument("--ext-dir", required=True)
    ap.add_argument("--host-dir", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--timeout", type=int, default=180)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    shim_dir = os.path.join(a.host_dir, "tts_webui", "zero_gradio", "shim")
    if not os.path.isdir(a.ext_dir):  # the clone failed: a result, so the matrix has the row
        result = {"package": a.package, "gradio": None, "bundled_ui": False, "seconds": {},
                  "l0": {"unsupported_names": {}, "unsupported_events": {}, "unverified_event_kwargs": [], "needs": [], "generators": []},
                  "l1": {"verdict": "no-repo", "diffs": [], "missing_defaults": {}, "counts": {}, "stubbed": [],
                         "real_error": {"type": "NoRepo", "message": "the repository could not be cloned", "where": ""}, "shim_error": None}}
        json.dump(result, open(os.path.join(a.out, "result.json"), "w"), indent=1)
        print(a.package, "no repo")
        return

    # L0: static, nothing executed
    scan_root = os.path.dirname(os.path.abspath(a.ext_dir))
    scan_json = os.path.join(a.out, "scan.json")
    subprocess.run([sys.executable, "-I", os.path.join(HERE, "scan.py"), scan_root, scan_json, os.path.basename(os.path.abspath(a.ext_dir))], check=True, capture_output=True)
    scan = json.load(open(scan_json))[os.path.basename(os.path.abspath(a.ext_dir))]
    table = json.load(open(os.path.join(HERE, "..", "spec", "supported.json")))
    c0 = census.census(scan, table)

    # L1: build under real Gradio, then under the shim
    # absolute paths: the build runs in a scratch working directory
    a.ext_dir, a.host_dir, a.out = (os.path.abspath(p) for p in (a.ext_dir, a.host_dir, a.out))
    shim_dir = os.path.join(a.host_dir, "tts_webui", "zero_gradio", "shim")
    both = lambda mode: (
        build(a.package, [a.host_dir, a.ext_dir], os.path.join(a.out, "real.json"), a.timeout, mode),
        build(a.package, [shim_dir, a.host_dir, a.ext_dir], os.path.join(a.out, "shim.json"), a.timeout, mode),
    )
    real, shim = both("strict")
    # a strict stub value is not callable and has no arithmetic: a build that tripped on one is retried, on both sides, with permissive ones
    if any("StubValue" in (x.get("error") or {}).get("message", "") or "StubValue" in (x.get("error") or {}).get("type", "") for x in (real, shim)):
        real, shim = both("permissive")
    l1 = compare.compare(real, shim)
    l1["stub_mode"] = real.get("stub_mode")
    l1["env_fakes"] = sorted(set(real.get("env_fakes", [])) | set(shim.get("env_fakes", [])))
    l3 = None
    if l1["verdict"] == "pass":  # runtime parity needs a tab that builds the same on both sides
        l3 = run_l3(a.package, [a.host_dir, a.ext_dir], [shim_dir, a.host_dir, a.ext_dir], a.out, l1.get("stub_mode") or "strict", 400)
    result = {
        "package": a.package,
        "l3": l3,
        "gradio": real.get("gradio"),
        "bundled_ui": scan.get("bundled_ui", False),
        "l0": c0,
        "l1": l1,
        "seconds": {"real": real.get("seconds"), "shim": shim.get("seconds")},
    }
    json.dump(result, open(os.path.join(a.out, "result.json"), "w"), indent=1)
    print(a.package, "L0 unsupported:", list(c0["unsupported_names"]) or "-", "| L1:", l1["verdict"], "| L3:", l3["verdict"] if l3 else "-")


if __name__ == "__main__":
    main()
