"""L2 wire parity: the cases, and how a value is made comparable. Imported by wire_run.py under real Gradio and under the shim.

A case is one component (type + the props that change its wire format) with
  "in":  wire values a page may send  -> what the function receives  (Gradio: preprocess; shim: _from_wire)
  "out": Python values a function may return -> what goes on the wire (Gradio: postprocess; shim: _to_wire)

Wire values may hold {"$file": kind} (replaced by the FileData of a small real file) and Python values {"$py": kind}
(replaced by an array, an image, a frame, a path to a file). Nothing here loads a model.
"""
import hashlib
import io
import math
import os
import struct
import tempfile
import wave

CASES: list[dict] = []


def case(id, comp, props=None, ins=(), outs=(), known=None):
    """`known`: a difference we accept on purpose, with the reason; the report shows it as `known`, never as a pass."""
    CASES.append({"id": id, "comp": comp, "props": props or {}, "in": list(ins), "out": list(outs), "known": known})


F = lambda kind: {"$file": kind}  # noqa: E731
P = lambda kind: {"$py": kind}  # noqa: E731

# ---- plain values
case("textbox", "Textbox", {}, ["hi", "", None, "multi\nline"], ["x", "", None, 3, 2.5, True])
case("textbox-password", "Textbox", {"type": "password"}, ["secret"], ["x"])
case("number", "Number", {}, [3, 3.5, 0, None], [3, 3.5, 3.0, None, True])
case("number-precision", "Number", {"precision": 0}, [3, 3.5], [3.7, 2.5, 3])
case("slider", "Slider", {"minimum": 0, "maximum": 10, "step": 1}, [3, 3.5, 0], [3, 3.5, None])
case("slider-min", "Slider", {"minimum": 2, "maximum": 10, "precision": 0}, [3], [None, 3.6])
case("checkbox", "Checkbox", {}, [True, False, None], [True, False, None, 1])
case("dropdown", "Dropdown", {"choices": [("A", "a"), ("B", "b")]}, ["a", "b", None], ["a", "b", None])
case("dropdown-custom", "Dropdown", {"choices": ["a", "b"], "allow_custom_value": True}, ["a", "typed by hand"], ["a", "typed by hand"])
case("dropdown-index", "Dropdown", {"choices": [("A", "a"), ("B", "b")], "type": "index"}, ["a", "b"], ["a"])
case("radio-index", "Radio", {"choices": ["x", "y"], "type": "index"}, ["x", "y"], ["x"])
case("dropdown-multi-index", "Dropdown", {"choices": ["a", "b", "c"], "multiselect": True, "type": "index"}, [["a", "c"]], [["a"]])
case(
    "dropdown-not-in-choices",
    "Dropdown",
    {"choices": ["a", "b"]},
    ["zzz"],
    [],
    known="Gradio refuses a value outside the choices; the shim has no per-session state for choices a handler changed with gr.update, so refusing would reject valid values after a 'refresh models' click",
)
case(
    "radio-not-in-choices",
    "Radio",
    {"choices": ["a", "b"]},
    ["zzz"],
    [],
    known="same as dropdown-not-in-choices",
)
case("dropdown-multi", "Dropdown", {"choices": ["a", "b", "c"], "multiselect": True}, [["a"], ["a", "b"], []], [["a"], ["a", "b"], None])
case("radio", "Radio", {"choices": ["x", "y"]}, ["x", "y", None], ["x", None])
case("checkboxgroup", "CheckboxGroup", {"choices": ["a", "b", "c"]}, [["a"], ["a", "c"], []], [["a"], ["b", "c"], None])
case("colorpicker", "ColorPicker", {}, ["#ff0000", ""], ["#00ff00", None])
case("code", "Code", {"language": "python"}, ["print(1)", ""], ["x = 1", None])
case("markdown", "Markdown", {}, [], ["# title", "", None])
case("html", "HTML", {}, [], ["<b>x</b>", ""])
case("json", "JSON", {}, [], [{"a": 1}, [1, 2], '{"a": 2}', "[1]", None])
case("json-invalid", "JSON", {}, [], ["not json"])
case("button", "Button", {}, [], ["label", None])
case("label-dict", "Label", {}, [], [{"cat": 0.25, "dog": 0.75}, {"only": 1.0}])
case("label-str", "Label", {}, [], ["hello", None])
case("dataframe-array", "Dataframe", {"type": "array"}, [{"headers": ["a", "b"], "data": [[1, 2], [3, 4]]}], [[[1, 2], [3, 4]], [], None])
case("dataframe-headers", "Dataframe", {"type": "array", "headers": ["n", "s"]}, [], [[[1, "x"]], []])
case("dataframe-trim", "Dataframe", {"type": "array", "headers": ["a", "b", "c", "d", "e"]}, [], [[[1, 2], [3, 4]]])
case("dataframe-numpy", "Dataframe", {"type": "numpy"}, [{"headers": ["a", "b"], "data": [[1, 2], [3, 4]]}], [P("np2d")])
case("dataframe-pandas", "Dataframe", {"type": "pandas"}, [{"headers": ["a", "b"], "data": [[1, 2], [3, 4]]}], [P("frame")])

# ---- files
case("file-single", "File", {}, [F("txt"), None], [P("path:txt"), None])
case("file-multiple", "File", {"file_count": "multiple"}, [[F("txt"), F("txt")], []], [[P("path:txt"), P("path:txt")]])
case("file-wrong-type", "File", {"file_types": [".npz"]}, [F("txt")], [])
case("file-right-type", "File", {"file_types": [".txt"]}, [F("txt")], [])
case("file-kind-type", "File", {"file_types": ["audio"]}, [F("txt"), F("wav")], [])
case("number-range", "Number", {"minimum": 5, "maximum": 10}, [1, 7, 11], [])
case("files", "Files", {}, [[F("txt")]], [[P("path:txt")]])
case("downloadbutton", "DownloadButton", {}, [], [P("path:zip"), None])
case("audio-numpy", "Audio", {"type": "numpy"}, [F("wav"), None], [P("audio_np"), P("audio_np_f"), P("path:wav"), None])
case("audio-filepath", "Audio", {"type": "filepath"}, [F("wav")], [P("path:wav")])
case("image-numpy", "Image", {"type": "numpy"}, [F("png"), None], [P("img_np"), P("path:png"), None])
case("image-pil", "Image", {"type": "pil"}, [F("png")], [P("pil")])
case("image-filepath", "Image", {"type": "filepath"}, [F("png")], [P("pil"), P("path:png")])
case("video", "Video", {}, [], [P("path:mp4")])
case("gallery", "Gallery", {}, [], [[P("path:png"), (P("path:png"), "cap")], [P("pil")], []])


# props that change what goes over the wire (the rest is looks); a component is covered when a case has its type and these values
WIRE_PROPS = ("type", "format", "file_count", "precision", "multiselect", "allow_custom_value")
NO_WIRE = {"row", "column", "group", "form", "accordion", "tabs", "tabitem", "timer", "state", "dataset", "markdown", "html", "button", "iconbutton", "json", "label", "code"}  # layout, or output-only text


def config_key(block_type: str, props: dict) -> str:
    """The wire-relevant identity of a component: its type and the values of WIRE_PROPS."""
    return block_type + "".join(f" {p}={props[p]!r}" for p in WIRE_PROPS if p in props and props[p] is not None)


# ---- the values

def _wav_bytes() -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(b"".join(struct.pack("<h", int(8000 * math.sin(i / 8))) for i in range(800)))
    return buf.getvalue()


def _png_bytes() -> bytes:
    from PIL import Image

    img = Image.new("RGB", (4, 3))
    img.putdata([(x * 20, y * 40, 7) for y in range(3) for x in range(4)])
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def make_file(kind: str, root: str) -> str:
    data = {"wav": _wav_bytes, "png": _png_bytes, "txt": lambda: b"hello\n", "zip": lambda: b"PK\x05\x06" + b"\0" * 18, "mp4": lambda: b"\0\0\0\x18ftypmp42" + b"\0" * 32}[kind]()
    path = os.path.join(root, f"sample.{kind}")
    with open(path, "wb") as f:
        f.write(data)
    return path


def file_data(path: str) -> dict:
    return {"path": path, "orig_name": os.path.basename(path), "meta": {"_type": "gradio.FileData"}}


def resolve_in(v, root: str):
    if isinstance(v, dict) and "$file" in v:
        return file_data(make_file(v["$file"], root))
    if isinstance(v, list):
        return [resolve_in(x, root) for x in v]
    return v


def resolve_out(v, root: str):
    if isinstance(v, dict) and "$py" in v:
        kind = v["$py"]
        import numpy as np

        if kind.startswith("path:"):
            return make_file(kind[5:], root)
        if kind == "audio_np":
            return 8000, (np.sin(np.arange(800) / 8) * 8000).astype("<i2")
        if kind == "audio_np_f":
            return 8000, np.sin(np.arange(800) / 8).astype("float32")
        if kind == "img_np":
            return (np.arange(36).reshape(3, 4, 3) * 5).astype("uint8")
        if kind == "pil":
            from PIL import Image

            return Image.open(io.BytesIO(_png_bytes())).convert("RGB")
        if kind == "np2d":
            return np.array([[1, 2], [3, 4]])
        if kind == "frame":
            import pandas as pd

            return pd.DataFrame([[1, 2], [3, 4]], columns=["a", "b"])
    if isinstance(v, (list, tuple)):
        return type(v)(resolve_out(x, root) for x in v) if isinstance(v, tuple) else [resolve_out(x, root) for x in v]
    return v


# ---- comparable forms

def _sha(path: str) -> str:
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()[:12]


def norm(v):
    """A value as plain JSON that two implementations can be compared on: arrays by dtype, shape and content, images by mode,
    size and pixels, files by name, type and content (not by where they are stored)."""
    try:
        import numpy as np
    except ImportError:  # pragma: no cover
        np = None
    if v is None or isinstance(v, (bool, int, str)):
        return v
    if isinstance(v, float):
        return None if math.isnan(v) else round(v, 9)
    if np is not None and isinstance(v, np.generic):
        return norm(v.item())
    if np is not None and isinstance(v, np.ndarray):
        return {"ndarray": str(v.dtype), "shape": list(v.shape), "sha": hashlib.sha256(v.tobytes()).hexdigest()[:12]}
    if hasattr(v, "model_dump"):
        return norm(v.model_dump())
    if type(v).__name__ == "DataFrame" and hasattr(v, "columns"):
        return {"DataFrame": [str(c) for c in v.columns], "values": norm(v.values.tolist())}
    if hasattr(v, "size") and hasattr(v, "mode") and hasattr(v, "tobytes"):  # a PIL image
        return {"PIL": v.mode, "size": list(v.size), "sha": hashlib.sha256(v.tobytes()).hexdigest()[:12]}
    if isinstance(v, dict):
        if isinstance(v.get("path"), str) and os.path.isfile(v["path"]):  # FileData: by what it is, not where it is
            # the type is not compared: Gradio fills mime_type in when it serves the file, not in postprocess
            return {"file": {"name": v.get("orig_name") or os.path.basename(v["path"]), "sha": _sha(v["path"])}}
        volatile = ("url", "size", "meta", "is_stream", "path")  # where a file was put, how big it says it is
        return {str(k): norm(x) for k, x in v.items() if k not in volatile}
    if isinstance(v, (list, tuple)):
        return [norm(x) for x in v]
    if isinstance(v, (str, os.PathLike)) or isinstance(v, bytes):
        return str(v)
    return repr(type(v).__name__)


def norm_path_value(v):
    """A function receives a path (type="filepath"): the same file, wherever it was put."""
    if isinstance(v, str) and os.path.isfile(v):
        return {"file": {"name": os.path.basename(v), "sha": _sha(v)}}
    if isinstance(v, list):
        return [norm_path_value(x) for x in v]
    return norm(v)
