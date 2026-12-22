"""Honest capability inventory: evidence vs executable capability.

The runtime's ingestion registers one Capability per assimilated document, so
its headline capability count is corpus size. This inventory counts what the
system can actually execute and what is qualified:

  executable module : a module under Core/ or Faculties/ with >=1 public callable
  tested module     : some test module imports or names that module
  consumed module   : some other live module imports it
  entrypoint        : module has an ``if __name__`` block

Static analysis only (ast); nothing is imported or executed.
"""
from __future__ import annotations

import ast
import os
from pathlib import Path
from typing import Optional

SOURCE_DIRS = ("Core", "Faculties")
TEST_DIRS = ("Tests", "Core/tests", "Faculties/tests")


def _module_name(rel: str) -> str:
    return rel[:-3].replace("/", ".").replace("\\", ".")


def _parse(path: Path) -> Optional[ast.AST]:
    try:
        return ast.parse(path.read_text(encoding="utf-8", errors="ignore"))
    except (SyntaxError, OSError, ValueError):
        return None


def _public_callables(tree: ast.AST) -> int:
    n = 0
    for node in getattr(tree, "body", []):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if not node.name.startswith("_"):
                n += 1
            if isinstance(node, ast.ClassDef):
                n += sum(1 for c in node.body
                         if isinstance(c, (ast.FunctionDef, ast.AsyncFunctionDef))
                         and not c.name.startswith("_"))
    return n


def _has_entrypoint(tree: ast.AST) -> bool:
    for node in getattr(tree, "body", []):
        if isinstance(node, ast.If):
            test = node.test
            if (isinstance(test, ast.Compare)
                    and isinstance(test.left, ast.Name)
                    and test.left.id == "__name__"):
                return True
    return False


def _imports(tree: ast.AST) -> set[str]:
    out: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                out.add(a.name)
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            if mod:
                out.add(mod)
                for a in node.names:
                    out.add(f"{mod}.{a.name}")
    return out


def inventory(repo_root: str | Path) -> dict:
    root = Path(repo_root)
    modules: dict[str, dict] = {}
    trees: dict[str, ast.AST] = {}
    for sd in SOURCE_DIRS:
        base = root / sd
        if not base.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = sorted(d for d in dirnames
                                 if d not in ("__pycache__", "tests", ".git"))
            for name in sorted(filenames):
                if not name.endswith(".py"):
                    continue
                p = Path(dirpath) / name
                rel = p.relative_to(root).as_posix()
                tree = _parse(p)
                if tree is None:
                    continue
                mod = _module_name(rel)
                trees[mod] = tree
                try:
                    with p.open("r", encoding="utf-8", errors="ignore") as fh:
                        lines = sum(1 for _ in fh)
                except OSError:
                    lines = 0
                modules[mod] = {
                    "module": mod, "path": rel, "lines": lines,
                    "public_callables": _public_callables(tree),
                    "entrypoint": _has_entrypoint(tree),
                    "imports": sorted(_imports(tree)),
                    "tested": False, "consumed_by": [],
                }

    # consumer graph: who imports whom among live modules
    for mod, rec in modules.items():
        for target in modules:
            if target == mod:
                continue
            if target in rec["imports"] or any(t.startswith(target + ".") for t in rec["imports"]):
                modules[target]["consumed_by"].append(mod)

    # tests: any test module that imports or names a module stem
    test_blobs: list[str] = []
    test_files = 0
    for td in TEST_DIRS:
        base = root / td
        if not base.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = sorted(d for d in dirnames if d not in ("__pycache__",))
            for name in sorted(filenames):
                if not (name.startswith("test_") and name.endswith(".py")):
                    continue
                test_files += 1
                try:
                    test_blobs.append((Path(dirpath) / name).read_text(
                        encoding="utf-8", errors="ignore"))
                except OSError:
                    continue
    joined = "\n".join(test_blobs)
    for mod, rec in modules.items():
        stem = mod.rsplit(".", 1)[-1]
        if mod in joined or f"import {stem}" in joined or f".{stem} " in joined \
                or f".{stem}." in joined:
            rec["tested"] = True

    recs = list(modules.values())
    executable = [r for r in recs if r["public_callables"] > 0]
    return {
        "modules_total": len(recs),
        "public_callables_total": sum(r["public_callables"] for r in recs),
        "modules": recs,
        "tiers": {
            "executable_module": len(executable),
            "tested_module": sum(1 for r in recs if r["tested"]),
            "consumed_module": sum(1 for r in recs if r["consumed_by"]),
            "entrypoint": sum(1 for r in recs if r["entrypoint"]),
        },
        "test_files": test_files,
    }


def summary(inv: dict) -> dict:
    return {
        "modules_total": inv["modules_total"],
        "public_callables_total": inv["public_callables_total"],
        "tiers": inv["tiers"],
        "test_files": inv["test_files"],
    }
