"""Build-time effects, answered by fakes: the `Env` of the plan.

An extension's tab builder reads its own package metadata, lists folders that only exist on an installed machine, opens config
files and asks the Hub for them. None of that is the UI. `install()` answers each of those with an empty, plausible value and
logs it in `LOG`, so a result that leaned on a fake says so (like `stubs.STUBBED`). Run in a scratch working directory.
"""
import builtins
import importlib.metadata as md
import io
import os
import sys
import tempfile

LOG: list[str] = []


def _note(s: str) -> None:
    if s not in LOG:
        LOG.append(s)


class _Doc(dict):
    """What a missing JSON file reads as: empty, and any key is another empty document (so `cfg["model"]["x"]` builds)."""

    def __missing__(self, key):
        return _Doc()


class _FakeFile(io.StringIO):
    _zg_fake = True


class _Dist:
    version = "0.0.0"
    metadata = {"Name": "fake", "Version": "0.0.0"}
    requires: list = []
    files = None

    def __init__(self, name):
        self.name = name


def install() -> None:
    real_version, real_dist = md.version, md.distribution

    def version(name):
        try:
            return real_version(name)
        except md.PackageNotFoundError:
            _note(f"metadata.version({name})")
            return "0.0.0"

    def distribution(name):
        try:
            return real_dist(name)
        except md.PackageNotFoundError:
            _note(f"metadata.distribution({name})")
            return _Dist(name)

    md.version, md.distribution = version, distribution

    real_listdir, real_scandir = os.listdir, os.scandir

    def listdir(path="."):
        try:
            return real_listdir(path)
        except FileNotFoundError:
            if str(path) not in sys.path:  # the import system probing path entries is not the extension
                _note(f"listdir({path})")
            return []

    class _EmptyScan(list):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def scandir(path="."):
        try:
            return real_scandir(path)
        except FileNotFoundError:
            _note(f"scandir({path})")
            return _EmptyScan()

    os.listdir, os.scandir = listdir, scandir

    real_open = builtins.open

    def open_(file, mode="r", *a, **k):
        try:
            return real_open(file, mode, *a, **k)
        except FileNotFoundError:
            if isinstance(file, (str, bytes, os.PathLike)) and not any(c in mode for c in "wax+"):
                _note(f"open({os.fspath(file)})")
                return io.BytesIO(b"") if "b" in mode else _FakeFile("{}")
            raise

    builtins.open = open_

    import json

    real_load = json.load
    json.load = lambda fp, *a, **k: _Doc() if getattr(fp, "_zg_fake", False) else real_load(fp, *a, **k)

    try:
        import huggingface_hub as hh

        def hf_hub_download(*a, **k):
            _note(f"hf_hub_download({k.get('repo_id') or (a[0] if a else '?')}, {k.get('filename') or (a[1] if len(a) > 1 else '?')})")
            fd, path = tempfile.mkstemp(suffix=".json")
            os.write(fd, b"{}")
            os.close(fd)
            return path

        def snapshot_download(*a, **k):
            _note(f"snapshot_download({k.get('repo_id') or (a[0] if a else '?')})")
            return tempfile.mkdtemp()

        for mod in (hh, getattr(hh, "file_download", None), getattr(hh, "_snapshot_download", None)):
            if mod is not None:
                if hasattr(mod, "hf_hub_download"):
                    mod.hf_hub_download = hf_hub_download
                if hasattr(mod, "snapshot_download"):
                    mod.snapshot_download = snapshot_download
    except Exception:  # noqa: BLE001 - no huggingface_hub: nothing to fake
        pass
