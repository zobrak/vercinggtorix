#!/usr/bin/env python3
"""Code checks run by the build: syntax, annotations and docstrings of the Python sources.

Rules (exit status 1 when one is broken):
  * every Python file compiles;
  * every function and method has annotated parameters and an annotated return type;
  * every class, module-level function and public method has a docstring
    (nested functions and ``__init__`` are exempt);
  * `ruff check` and `ruff format --check` pass when ruff is installed (reported as skipped otherwise).
"""

import ast
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PACKAGES = ("vercinggtorix_core", "vercinggtorix_platform", "vercinggtorix_cli")
STANDALONE = ("vercinggtorix", "check_code.py")


def sources() -> list[Path]:
    """The Python files checked: the interface, the helper scripts and the three packages."""
    files = [HERE / name for name in STANDALONE if (HERE / name).exists()]
    for package in PACKAGES:
        files += sorted((HERE / package).rglob("*.py"))
    return files


def problems(path: Path) -> list[str]:
    """Rule violations of one file, as `file:line: message`."""
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except SyntaxError as exc:
        return [f"{path.name}:{exc.lineno}: syntaxe : {exc.msg}"]
    found: list[str] = []

    def visit(node: ast.AST, parents: tuple[ast.AST, ...]) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                check(child, parents)
                visit(child, (*parents, child))
            else:
                visit(child, parents)

    def check(node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef, parents: tuple[ast.AST, ...]) -> None:
        where = f"{path.name}:{node.lineno}: {node.name}"
        nested = any(isinstance(p, (ast.FunctionDef, ast.AsyncFunctionDef)) for p in parents)
        if isinstance(node, ast.ClassDef):
            if not ast.get_docstring(node):
                found.append(where + " : docstring absente")
            return
        args = node.args
        params = args.posonlyargs + args.args + args.kwonlyargs + [a for a in (args.vararg, args.kwarg) if a]
        if any(a.annotation is None and a.arg not in ("self", "cls") for a in params) or node.returns is None:
            found.append(where + " : annotations incomplètes")
        exempt = nested or node.name == "__init__" or node.name.startswith("_")
        if not exempt and not ast.get_docstring(node):
            found.append(where + " : docstring absente")

    visit(tree, ())
    return found


def style_problems(files: list[Path]) -> list[str]:
    """Findings of ruff on the sources, or a notice when ruff is not installed."""
    ruff = shutil.which("ruff")
    config = str(HERE / "docs" / "ruff.toml")
    if ruff is None or not Path(config).exists():
        print("ruff ou docs/ruff.toml absent : contrôle de style non exécuté (annotations et docstrings contrôlées).")
        return []
    names = [str(f) for f in files]
    found = []
    for command in (["check", "--quiet"], ["format", "--check", "--quiet"]):
        result = subprocess.run([ruff, *command, "--config", config, *names], capture_output=True, text=True)
        if result.returncode:
            found.append(f"ruff {command[0]} : " + (result.stdout + result.stderr).strip().splitlines()[0])
    return found


def main() -> int:
    """Runs the checks; returns the exit status."""
    files = sources()
    found = [line for path in files for line in problems(path)]
    found += style_problems(files)
    for line in found:
        print(line, file=sys.stderr)
    if found:
        print(f"{len(found)} écart(s) de code.", file=sys.stderr)
        return 1
    print(f"OK: code conforme ({len(files)} fichiers).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
