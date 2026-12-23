"""Enforces the dependency rules from docs/ARCHITECTURE.md (section 2) and the no-network rule."""

import ast
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "src"
PACKAGE = "remindme"

# Which remindme layers each layer may import.
ALLOWED_INTERNAL = {
    "domain": {"domain"},
    "storage": {"domain", "storage"},
    "parsing": {"domain", "parsing"},
    "services": {"domain", "storage", "parsing", "services"},
    "platform_win": {"domain", "platform_win"},
    "ui": {"domain", "parsing", "services", "ui"},
}

# Which Qt modules each layer may import. Layers not listed (app, __main__) are unrestricted.
ALLOWED_QT = {
    "domain": set(),
    "storage": set(),
    "parsing": set(),
    "services": {"PySide6.QtCore"},
    "platform_win": {"PySide6.QtCore", "PySide6.QtNetwork"},
    "ui": {"PySide6.QtCore", "PySide6.QtGui", "PySide6.QtWidgets"},
}

# Only platform_win may call into the operating system directly.
WIN32_ONLY = {"ctypes", "winreg", "msvcrt"}

# The app is offline: nothing may import networking code.
NETWORK = {
    "socket",
    "ssl",
    "urllib",
    "http",
    "ftplib",
    "smtplib",
    "poplib",
    "imaplib",
    "telnetlib",
    "xmlrpc",
    "requests",
    "httpx",
    "aiohttp",
    "websockets",
}
# QtNetwork is allowed only for the local single-instance pipe, and only these names.
LOCAL_PIPE_FILE = "platform_win/single_instance.py"
LOCAL_PIPE_NAMES = {"QLocalServer", "QLocalSocket"}


def _imports(tree: ast.AST, module: str, is_package: bool):
    """Yield (absolute_module, imported_names) for every import in the tree."""
    parts = module.split(".")
    package = parts if is_package else parts[:-1]
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name, [alias.name.split(".")[-1]]
        elif isinstance(node, ast.ImportFrom):
            names = [a.name for a in node.names]
            if node.level:
                base = package[: len(package) - (node.level - 1)]
                target = ".".join(base + (node.module.split(".") if node.module else []))
            else:
                target = node.module or ""
            yield target, names


def check_source(source: str, module: str, rel_path: str, is_package: bool = False) -> list[str]:
    """Return a list of rule violations for one module's source code."""
    parts = module.split(".")
    layer = parts[1] if len(parts) > 1 and parts[1] in ALLOWED_INTERNAL else None
    problems: list[str] = []

    for target, names in _imports(ast.parse(source), module, is_package):
        top = target.split(".")[0]

        if top in NETWORK:
            problems.append(f"{module}: imports network module '{target}'")

        if top in WIN32_ONLY and layer != "platform_win":
            problems.append(f"{module}: '{target}' may only be imported in platform_win")

        if top in {"PySide6", "shiboken6"}:
            qt_modules = [target] if target != "PySide6" else [f"PySide6.{n}" for n in names]
            for qt in qt_modules:
                if qt == "PySide6.QtNetwork":
                    if rel_path != LOCAL_PIPE_FILE or not set(names) <= LOCAL_PIPE_NAMES:
                        problems.append(
                            f"{module}: QtNetwork is only allowed for QLocalServer/QLocalSocket "
                            f"in {LOCAL_PIPE_FILE}"
                        )
                elif layer in ALLOWED_QT and qt not in ALLOWED_QT[layer]:
                    problems.append(f"{module}: layer '{layer}' may not import '{qt}'")

        if top == PACKAGE and layer is not None:
            segments = target.split(".")
            # "from remindme import ui" names the layer in the imported names
            imported_layers = set(names) if len(segments) == 1 else {segments[1]}
            for other in imported_layers & set(ALLOWED_INTERNAL):
                if other not in ALLOWED_INTERNAL[layer]:
                    problems.append(f"{module}: layer '{layer}' may not import layer '{other}'")

    return problems


def test_source_tree_respects_architecture_rules():
    problems: list[str] = []
    for path in sorted((SRC / PACKAGE).rglob("*.py")):
        rel = path.relative_to(SRC / PACKAGE).as_posix()
        module_parts = [PACKAGE, *path.relative_to(SRC / PACKAGE).with_suffix("").parts]
        is_package = module_parts[-1] == "__init__"
        if is_package:
            module_parts.pop()
        problems += check_source(
            path.read_text(encoding="utf-8"), ".".join(module_parts), rel, is_package
        )
    assert not problems, "\n".join(problems)


@pytest.mark.parametrize(
    ("source", "module", "rel"),
    [
        ("from PySide6.QtCore import QObject", "remindme.storage.x", "storage/x.py"),
        ("import ctypes", "remindme.ui.tray", "ui/tray.py"),
        ("import socket", "remindme.app", "app.py"),
        ("from ..ui import tray", "remindme.services.scheduler", "services/scheduler.py"),
    ],
)
def test_checker_flags_a_violation(source, module, rel):
    """Without this, a broken checker would let the test above pass on anything."""
    assert check_source(source, module, rel)
