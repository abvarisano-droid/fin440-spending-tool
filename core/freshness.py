"""Reload project modules whose source file changed after they were imported.

A hosted Streamlit process can keep an old copy of a core module in sys.modules after a deploy
while it re-executes new page files. Calling reload_stale_modules() at the top of the app fixes
that. It never raises: a module that fails to reload is skipped.
"""

from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
_SELF = __name__

# module name -> st_mtime_ns recorded when first seen or last reloaded
_mtimes: dict[str, int] = {}


def _inside(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root)
        return True
    except (ValueError, OSError):
        return False


def reload_stale_modules(
    root: Path | None = None, prefix: str = "core."
) -> list[str]:
    """Reload modules under `root` named `prefix*` whose file changed. Return names reloaded."""
    root = (Path(root) if root is not None else _PROJECT_ROOT).resolve()
    reloaded: list[str] = []
    for name, module in sorted(sys.modules.items()):
        if not name.startswith(prefix) or name == _SELF or module is None:
            continue
        file = getattr(module, "__file__", None)
        if not file:
            continue
        path = Path(file)
        if not _inside(path, root):
            continue
        try:
            mtime = os.stat(path).st_mtime_ns
        except OSError:
            continue
        if name not in _mtimes:
            _mtimes[name] = mtime
            continue
        if mtime == _mtimes[name]:
            continue
        _mtimes[name] = mtime
        try:
            importlib.reload(module)
        except Exception:
            continue
        reloaded.append(name)
    return reloaded
