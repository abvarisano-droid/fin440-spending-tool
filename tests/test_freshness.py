import importlib
import os
import sys

from core.freshness import _mtimes, reload_stale_modules


def _setup(tmp_path, monkeypatch, pkg):
    (tmp_path / pkg).mkdir()
    (tmp_path / pkg / "__init__.py").write_text("")
    mod = tmp_path / pkg / "mod.py"
    mod.write_text("def f():\n    return 1\n")
    monkeypatch.syspath_prepend(str(tmp_path))
    importlib.invalidate_caches()
    return mod


def _cleanup(pkg):
    for name in [n for n in sys.modules if n == pkg or n.startswith(pkg + ".")]:
        del sys.modules[name]
        _mtimes.pop(name, None)


def _bump(path):
    st = os.stat(path)
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))


def test_reloads_changed_module_in_place(tmp_path, monkeypatch):
    mod_file = _setup(tmp_path, monkeypatch, "pkgx")
    try:
        import pkgx.mod as m

        assert reload_stale_modules(root=tmp_path, prefix="pkgx.") == []
        mod_file.write_text("def f():\n    return 1\n\ndef g():\n    return 2\n")
        _bump(mod_file)
        assert reload_stale_modules(root=tmp_path, prefix="pkgx.") == ["pkgx.mod"]
        assert sys.modules["pkgx.mod"] is m
        assert m.g() == 2
        assert reload_stale_modules(root=tmp_path, prefix="pkgx.") == []
    finally:
        _cleanup("pkgx")


def test_broken_reload_is_skipped(tmp_path, monkeypatch):
    mod_file = _setup(tmp_path, monkeypatch, "pkgy")
    try:
        import pkgy.mod as m

        reload_stale_modules(root=tmp_path, prefix="pkgy.")
        mod_file.write_text("def f(:\n")
        _bump(mod_file)
        assert reload_stale_modules(root=tmp_path, prefix="pkgy.") == []
        assert m.f() == 1
    finally:
        _cleanup("pkgy")
