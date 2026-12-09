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


class Stub(types.ModuleType):
    __path__: list = []

    def __getattr__(self, name):
        if name.startswith("__") and name.endswith("__"):
            raise AttributeError(name)
        v = Stub(f"{self.__name__}.{name}")
        setattr(self, name, v)
        return v

    def __call__(self, *a, **k):
        return StubValue()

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


class Finder(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    def find_spec(self, name, path, target=None):
        if name not in STUBBED:
            STUBBED.append(name)
        return importlib.machinery.ModuleSpec(name, self, is_package=True)

    def create_module(self, spec):
        return Stub(spec.name)

    def exec_module(self, module):
        pass


def install():
    sys.meta_path.append(Finder())
