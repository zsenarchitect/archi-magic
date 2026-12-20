#!/usr/bin/env python3
"""Check that Revit API names in skill scripts exist, without Revit (TODO-9993).

A generated line once set `opts.SolidMode` on a DWGExportOptions. That member does
not exist (the real one is `ExportOfSolids`), and only a human review caught it:
the scripts run inside Revit, so CI could not. This checker parses every skill
script with the CPython AST and verifies, against scripts/revit_api_members.json:

  * every `DB.<Name>` is a real type or sub-namespace of Autodesk.Revit.DB;
  * the first member after a type (`DB.BuiltInCategory.OST_Walls`,
    `DB.Wall.Create`) exists on that type, inherited members included;
  * an attribute read or written on a variable assigned `DB.<Type>(...)` in the
    same scope (`opts = DB.DWGExportOptions(); opts.ExportOfSolids = ...`)
    exists on that type. This is the SolidMode case;
  * `from Autodesk.Revit.DB[.Sub] import Name` names a real type, and the same
    member checks apply through the imported name.

The data file holds Autodesk API names only (types for the whole DB namespace,
members for the types the scripts use), generated from the Revit 2024 and 2026
RevitAPI.dll metadata by scripts/generate-revit-api-members.cs. A name must exist
in at least one of those years: this catches made-up names, not version removal
(am-revit-api-docs owns per-year questions). Access inside a `try` that catches
AttributeError is skipped: that is the deliberate old-Revit fallback shape.

Not checked, by design: attributes on values whose type is not known here
(parameters, collector results, `doc.`), members past the first after a type
(`DB.Element.Name.SetValue`), and names built at runtime (getattr strings).

Run: python3 scripts/check_revit_api_members.py   (exit 1 lists every problem)
The test in scripts/tests/test_revit_api_members.py runs the same check in CI.
"""
from __future__ import annotations

import ast
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_PATH = Path(__file__).resolve().parent / "revit_api_members.json"
# Members every .NET object answers to, plus the IronPython property descriptors.
UNIVERSAL = {"Dispose", "ToString", "Equals", "GetHashCode", "GetType",
             "GetValue", "SetValue"}


def load_data(path: Path = DATA_PATH) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def script_paths(root: Path = ROOT) -> list[Path]:
    return sorted(root.glob("plugins/*/skills/*/scripts/*.py"))


class Checker:
    def __init__(self, data: dict, rel: str):
        self.types = set(data["types"])
        self.namespaces = set(data["namespaces"])
        self.members = {k: set(v) for k, v in data["members"].items()}
        self.rel = rel
        self.problems: list[str] = []
        self.db_names = {"DB"}  # aliases added from imports, per file
        self.imported: dict[str, str] = {}  # local name -> DB-relative type

    def problem(self, node: ast.AST, message: str) -> None:
        self.problems.append("%s:%d: %s" % (self.rel, getattr(node, "lineno", 0), message))

    # ---------------------------------------------------------- name resolution

    def resolve_chain(self, parts: list[str]) -> tuple[str | None, list[str]]:
        """Longest DB-relative type prefix of `parts`, plus the member tail."""
        for cut in range(len(parts), 0, -1):
            candidate = ".".join(parts[:cut])
            if candidate in self.types:
                return candidate, parts[cut:]
        return None, parts

    def check_member(self, node: ast.AST, type_name: str, member: str, shown: str) -> None:
        if member.startswith("__") or member in UNIVERSAL:
            return
        known = self.members.get(type_name)
        if known is None:
            self.problem(node, "%s: no member data for DB.%s; regenerate "
                               "scripts/revit_api_members.json "
                               "(scripts/generate-revit-api-members.cs)"
                               % (shown, type_name))
            return
        if member in known:
            return
        if member[:4] in ("get_", "set_") and member[4:] in known:
            return  # IronPython indexer/property accessor spelling
        self.problem(node, "%s: DB.%s has no member %r in Revit 2024 or 2026"
                           % (shown, type_name, member))

    def check_db_chain(self, node: ast.AST, parts: list[str]) -> str | None:
        """Verify DB.<parts...>; return the type when the chain is exactly a type."""
        if not parts:
            return None
        if ".".join(parts) in self.namespaces:
            return None
        type_name, tail = self.resolve_chain(parts)
        if type_name is None:
            self.problem(node, "DB.%s: no such type or namespace in Autodesk.Revit.DB "
                               "(Revit 2024 or 2026)" % ".".join(parts))
            return None
        if tail:
            self.check_member(node, type_name, tail[0], "DB." + ".".join(parts))
            return None
        return type_name

    # ---------------------------------------------------------- AST walking
    # env maps a local variable name to the DB-relative type it was assigned
    # from a DB.<Type>(...) call in this scope. Reassignment to anything else
    # drops the entry, so a reused name is never checked against a stale type.

    def visit_body(self, stmts: list[ast.stmt], env: dict[str, str]) -> None:
        for stmt in stmts:
            self.visit_stmt(stmt, env)

    def visit_stmt(self, node: ast.stmt, env: dict[str, str]) -> None:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for dec in node.decorator_list:
                self.visit_expr(dec, env)
            inner = dict(env)
            args = node.args
            for arg in list(args.posonlyargs) + list(args.args) + list(args.kwonlyargs):
                inner.pop(arg.arg, None)
            if args.vararg:
                inner.pop(args.vararg.arg, None)
            if args.kwarg:
                inner.pop(args.kwarg.arg, None)
            self.visit_body(node.body, inner)
        elif isinstance(node, ast.ClassDef):
            for dec in node.decorator_list:
                self.visit_expr(dec, env)
            self.visit_body(node.body, dict(env))
        elif isinstance(node, ast.Try):
            guarded = any(
                handler.type is not None and self._catches_attribute_error(handler.type)
                for handler in node.handlers)
            if not guarded:
                self.visit_body(node.body, env)
            # A guarded body is a version fallback: a missing name there is the
            # expected old/new-Revit branch, not a made-up member.
            for handler in node.handlers:
                self.visit_body(handler.body, env)
            self.visit_body(node.orelse, env)
            self.visit_body(node.finalbody, env)
        elif isinstance(node, ast.Assign):
            type_name = self.visit_expr(node.value, env)
            for target in node.targets:
                self.visit_target(target, env)
                self._bind(target, type_name, env)
        elif isinstance(node, ast.AnnAssign):
            type_name = self.visit_expr(node.value, env) if node.value else None
            self.visit_target(node.target, env)
            self._bind(node.target, type_name, env)
        elif isinstance(node, (ast.For, ast.AsyncFor)):
            self.visit_expr(node.iter, env)
            self._bind(node.target, None, env)
            self.visit_body(node.body, env)
            self.visit_body(node.orelse, env)
        elif isinstance(node, (ast.With, ast.AsyncWith)):
            for item in node.items:
                type_name = self.visit_expr(item.context_expr, env)
                if item.optional_vars is not None:
                    self.visit_target(item.optional_vars, env)
                    self._bind(item.optional_vars, type_name, env)
            self.visit_body(node.body, env)
        elif isinstance(node, ast.ImportFrom):
            self.visit_import_from(node, env)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                env.pop(alias.asname or alias.name.split(".")[0], None)
        else:
            for child in ast.iter_child_nodes(node):
                if isinstance(child, ast.stmt):
                    self.visit_stmt(child, env)
                elif isinstance(child, ast.expr):
                    self.visit_expr(child, env)

    def _catches_attribute_error(self, node: ast.expr) -> bool:
        if isinstance(node, ast.Name):
            return node.id == "AttributeError"
        if isinstance(node, ast.Tuple):
            return any(self._catches_attribute_error(elt) for elt in node.elts)
        return False

    def _bind(self, target: ast.expr, type_name: str | None, env: dict[str, str]) -> None:
        if isinstance(target, ast.Name):
            if type_name:
                env[target.id] = type_name
            else:
                env.pop(target.id, None)
        elif isinstance(target, (ast.Tuple, ast.List)):
            for elt in target.elts:
                self._bind(elt, None, env)

    def visit_target(self, target: ast.expr, env: dict[str, str]) -> None:
        # Attribute targets are writes on a tracked variable: check them.
        if isinstance(target, ast.Attribute):
            self.visit_expr(target, env)
        elif isinstance(target, (ast.Tuple, ast.List)):
            for elt in target.elts:
                self.visit_target(elt, env)
        elif isinstance(target, ast.Subscript):
            self.visit_expr(target, env)

    def visit_import_from(self, node: ast.ImportFrom, env: dict[str, str]) -> None:
        module = node.module or ""
        for alias in node.names:
            local = alias.asname or alias.name
            env.pop(local, None)
            if module == "pyrevit.api" and alias.name == "DB":
                self.db_names.add(local)
            elif module == "Autodesk.Revit.DB" or module.startswith("Autodesk.Revit.DB."):
                sub = module[len("Autodesk.Revit.DB"):].lstrip(".")
                full = (sub + "." if sub else "") + alias.name
                if full in self.types:
                    self.imported[local] = full
                elif full not in self.namespaces:
                    self.problem(node, "from %s import %s: no such type in "
                                       "Autodesk.Revit.DB (Revit 2024 or 2026)"
                                       % (module, alias.name))

    def _chain_parts(self, node: ast.expr) -> list[str] | None:
        """['Wall', 'Create'] for DB.Wall.Create; None when not a DB chain."""
        parts = []
        while isinstance(node, ast.Attribute):
            parts.append(node.attr)
            node = node.value
        if isinstance(node, ast.Name) and node.id in self.db_names:
            return list(reversed(parts))
        return None

    def visit_expr(self, node: ast.expr | None, env: dict[str, str]) -> str | None:
        """Walk an expression; return the DB type when it is DB.<Type>(...)."""
        if node is None:
            return None
        if isinstance(node, ast.Call):
            parts = self._chain_parts(node.func)
            result = None
            if parts is not None:
                result = self.check_db_chain(node.func, parts)
            elif isinstance(node.func, ast.Name) and node.func.id in self.imported:
                result = self.imported[node.func.id]
            else:
                self.visit_expr(node.func, env)
            for arg in node.args:
                self.visit_expr(arg, env)
            for kw in node.keywords:
                self.visit_expr(kw.value, env)
            return result
        if isinstance(node, ast.Attribute):
            parts = self._chain_parts(node)
            if parts is not None:
                self.check_db_chain(node, parts)
                return None
            if isinstance(node.value, ast.Name):
                base = node.value.id
                if base in env:
                    self.check_member(node, env[base], node.attr,
                                      "%s.%s" % (base, node.attr))
                    return None
                if base in self.imported:
                    self.check_member(node, self.imported[base], node.attr,
                                      "%s.%s" % (base, node.attr))
                    return None
            self.visit_expr(node.value, env)
            return None
        if isinstance(node, ast.Lambda):
            inner = dict(env)
            for arg in list(node.args.posonlyargs) + list(node.args.args) \
                    + list(node.args.kwonlyargs):
                inner.pop(arg.arg, None)
            self.visit_expr(node.body, inner)
            return None
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.expr):
                self.visit_expr(child, env)
            elif isinstance(child, ast.comprehension):
                self._bind(child.target, None, env)
                self.visit_expr(child.iter, env)
                for cond in child.ifs:
                    self.visit_expr(cond, env)
            elif isinstance(child, ast.keyword):
                self.visit_expr(child.value, env)
        return None


def check_source(source: str, data: dict, rel: str = "<source>") -> list[str]:
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        return ["%s:%s: does not parse under CPython: %s" % (rel, exc.lineno, exc.msg)]
    checker = Checker(data, rel)
    checker.visit_body(tree.body, {})
    return checker.problems


def check_tree(root: Path = ROOT, data: dict | None = None) -> list[str]:
    data = load_data() if data is None else data
    problems: list[str] = []
    paths = script_paths(root)
    if not paths:
        return ["no skill scripts found under %s" % root]
    for path in paths:
        rel = path.relative_to(root).as_posix()
        problems += check_source(path.read_text(encoding="utf-8"), data, rel)
    return problems


def main() -> int:
    problems = check_tree()
    for problem in problems:
        print(problem)
    if problems:
        print("FAIL: %d Revit API name problem(s). A name that exists in a newer "
              "Revit year than the data covers means regenerating "
              "scripts/revit_api_members.json; anything else is a made-up member."
              % len(problems))
        return 1
    print("PASS: Revit API names in %d skill scripts exist (Revit 2024/2026 data)."
          % len(script_paths()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
