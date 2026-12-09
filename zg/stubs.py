"""A catch-all for modules that are not installed, so an extension's tab builder can import without its model stack.

Install it AFTER `import gradio` (gradio's own optional imports must fail the normal way). It sits last on
`sys.meta_path`, so anything that really is installed wins. `STUBBED` lists what it had to invent: a result that
leaned on a stub says so, because a stub is callable and Gradio treats a callable `value=` as a page-load event.
"""
import importlib.abc
import importlib.machinery
import sys
import types

STUBBED: list[str] = []


class StubValue:
    """What calling a stub returns: not callable (Gradio would read a callable `value=` as a page-load event), falsy, attribute-tolerant."""

    def __getattr__(self, name):
        if name.startswith("__") and name.endswith("__"):
            raise AttributeError(name)
        return StubValue()

    def __bool__(self):
        return False

    def __iter__(self):
        return iter(())

    def __getitem__(self, k):
        return StubValue()

    def __repr__(self):
        return "<stub value>"

    def __str__(self):
        return ""


class Permissive(StubValue):
    """The fallback when a build trips over a strict StubValue (calling it, adding to it): callable, arithmetic-tolerant.
    A callable `value=` makes Gradio register a page-load event, so a result built this way may show an `implicit-load` that is the stub's."""

    def __call__(self, *a, **k):
        return Permissive()

    def __getattr__(self, name):
        if name.startswith("__") and name.endswith("__"):
            raise AttributeError(name)
        return Permissive()

    def __getitem__(self, k):
        return Permissive()

    def __len__(self):
        return 0

    def __contains__(self, x):
        return False

    def __int__(self):
        return 0

    def __float__(self):
        return 0.0

    def __index__(self):
        return 0

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def _op(self, other):
        return Permissive()

    __add__ = __radd__ = __sub__ = __rsub__ = __mul__ = __rmul__ = __truediv__ = __rtruediv__ = __mod__ = __rmod__ = __floordiv__ = _op
    __lt__ = __le__ = __gt__ = __ge__ = lambda self, o: False


MODE = "strict"


class Stub(types.ModuleType):
    __path__: list = []

    def __getattr__(self, name):
        if name == "__version__":
            return "0.0.0"
        if name.startswith("__") and name.endswith("__"):
            raise AttributeError(name)
        v = Stub(f"{self.__name__}.{name}")
        setattr(self, name, v)
        return v

    def __call__(self, *a, **k):
        return Permissive() if MODE == "permissive" else StubValue()

    def __mro_entries__(self, bases):
        return (object,)

    def __iter__(self):
        return iter(())

    def __bool__(self):
        return False

    def __getitem__(self, k):
        return self

    def __or__(self, o):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


# Optional dependencies that libraries probe for ("is polars installed?") and then use as real types: never invent these.
# and the platform-specific standard library, which a library checks for by catching ImportError (dateutil asks for winreg).
NEVER = {"polars", "pyarrow", "dask", "modin", "cudf", "winreg", "_winreg", "msvcrt", "nt", "_winapi", "winsound", "_overlapped", "_wmi", "posix", "pwd", "grp", "fcntl", "termios", "resource", "readline"}


class Finder(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    def find_spec(self, name, path, target=None):
        if name.split(".")[0] in NEVER:
            return None
        if name not in STUBBED:
            STUBBED.append(name)
        return importlib.machinery.ModuleSpec(name, self, is_package=True)

    def create_module(self, spec):
        return Stub(spec.name)

    def exec_module(self, module):
        pass


_FINDER = Finder()


def install():
    sys.meta_path.append(_FINDER)


def uninstall():
    """The tab is built: from here on nothing may be invented (a server starting up probes for winreg, polars, ...)."""
    if _FINDER in sys.meta_path:
        sys.meta_path.remove(_FINDER)
