#!/usr/bin/env python3
"""
Python static analyzer — AST-based call graph, dead code, and structure extraction.
Outputs JSON consumed by the skill to build Mermaid diagrams and Markdown reports.

Usage:
  python analyze.py script path/to/file.py
  python analyze.py project path/to/project/ [--entry main.py]
"""

import ast
import json
import os
import sys
import re
from pathlib import Path


# ── AST helpers ────────────────────────────────────────────────────────────────


def _resolve_call_name(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        parts = []
        cur = node
        while isinstance(cur, ast.Attribute):
            parts.append(cur.attr)
            cur = cur.value
        if isinstance(cur, ast.Name):
            parts.append(cur.id)
            return ".".join(reversed(parts))
    return None


def _collect_calls(node):
    calls = []
    for child in ast.walk(node):
        if isinstance(child, ast.Call):
            name = _resolve_call_name(child.func)
            if name:
                calls.append({"name": name, "line": child.lineno})
    return calls


def _decorator_names(node):
    names = []
    for d in node.decorator_list:
        if isinstance(d, ast.Name):
            names.append(d.id)
        elif isinstance(d, ast.Call):
            n = _resolve_call_name(d.func)
            if n:
                names.append(n)
        else:
            names.append(ast.dump(d))
    return names


# ── Single-file analyzer ──────────────────────────────────────────────────────


def analyze_file(filepath):
    filepath = Path(filepath)
    try:
        source = filepath.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        return {"filepath": str(filepath), "error": str(e)}
    try:
        tree = ast.parse(source, filename=str(filepath))
    except SyntaxError as e:
        return {"filepath": str(filepath), "error": f"SyntaxError: {e}"}

    functions, classes, imports = {}, {}, []
    global_calls, global_assigns = [], []
    has_main_guard = False
    main_guard_calls = []
    class_stack = []
    total_lines = len(source.splitlines())

    for node in ast.walk(tree):
        # imports
        if isinstance(node, ast.Import):
            for a in node.names:
                imports.append(
                    {"module": a.name, "alias": a.asname, "names": [], "line": node.lineno, "is_from": False}
                )
        elif isinstance(node, ast.ImportFrom):
            imports.append(
                {
                    "module": node.module or "",
                    "alias": None,
                    "names": [{"name": a.name, "alias": a.asname} for a in node.names],
                    "line": node.lineno,
                    "is_from": True,
                }
            )

    # two-pass: first classes, then functions (need class context)
    for node in ast.iter_child_nodes(tree):
        if isinstance(node, ast.ClassDef):
            bases = []
            for b in node.bases:
                if isinstance(b, ast.Name):
                    bases.append(b.id)
                elif isinstance(b, ast.Attribute):
                    n = _resolve_call_name(b)
                    bases.append(n or ast.dump(b))
            methods = []
            for item in ast.iter_child_nodes(node):
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    end = getattr(item, "end_lineno", item.lineno)
                    qualified = f"{node.name}.{item.name}"
                    functions[qualified] = {
                        "line": item.lineno,
                        "end_line": end,
                        "line_count": end - item.lineno + 1,
                        "calls": _collect_calls(item),
                        "decorators": _decorator_names(item),
                        "args": [a.arg for a in item.args.args],
                        "is_async": isinstance(item, ast.AsyncFunctionDef),
                        "is_method": True,
                        "class": node.name,
                    }
                    methods.append(item.name)
            classes[node.name] = {
                "line": node.lineno,
                "end_line": getattr(node, "end_lineno", node.lineno),
                "methods": methods,
                "bases": bases,
            }

    for node in ast.iter_child_nodes(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            end = getattr(node, "end_lineno", node.lineno)
            functions[node.name] = {
                "line": node.lineno,
                "end_line": end,
                "line_count": end - node.lineno + 1,
                "calls": _collect_calls(node),
                "decorators": _decorator_names(node),
                "args": [a.arg for a in node.args.args],
                "is_async": isinstance(node, ast.AsyncFunctionDef),
                "is_method": False,
                "class": None,
            }

    # module-level statements
    for node in ast.iter_child_nodes(tree):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
            n = _resolve_call_name(node.value.func)
            if n:
                global_calls.append({"name": n, "line": node.lineno})
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = []
            if isinstance(node, ast.Assign):
                for t in node.targets:
                    if isinstance(t, ast.Name):
                        targets.append(t.id)
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                targets.append(node.target.id)
            if targets:
                global_assigns.append({"names": targets, "line": node.lineno})

        # detect if __name__ == "__main__"
        if isinstance(node, ast.If):
            if _is_main_guard(node):
                has_main_guard = True
                main_guard_calls = _collect_calls(node)

    # detect dead code: functions/methods defined but never called anywhere in the file
    # collect all call names AND their last segment (handles self.method, obj.method, module.func)
    all_call_names = set()
    for fn in functions.values():
        for c in fn["calls"]:
            all_call_names.add(c["name"])
            if "." in c["name"]:
                all_call_names.add(c["name"].rsplit(".", 1)[-1])
    for c in global_calls:
        all_call_names.add(c["name"])
        if "." in c["name"]:
            all_call_names.add(c["name"].rsplit(".", 1)[-1])
    for c in main_guard_calls:
        all_call_names.add(c["name"])
        if "." in c["name"]:
            all_call_names.add(c["name"].rsplit(".", 1)[-1])

    dead_code = []
    for name, info in functions.items():
        short = name.split(".")[-1] if "." in name else name
        # skip dunder methods — they're called implicitly
        if short.startswith("__") and short.endswith("__"):
            continue
        is_called = name in all_call_names or short in all_call_names
        if is_called:
            continue
        if short.startswith("_"):
            dead_code.append(
                {"name": name, "line": info["line"], "reason": "private function never called in this file"}
            )
        elif not info.get("decorators"):
            dead_code.append(
                {
                    "name": name,
                    "line": info["line"],
                    "reason": "defined but never called in this file (may be used externally)",
                }
            )

    # detect potential issues
    issues = _detect_issues(tree, source, functions)

    return {
        "filepath": str(filepath),
        "total_lines": total_lines,
        "functions": functions,
        "classes": classes,
        "imports": imports,
        "global_calls": global_calls,
        "global_assigns": global_assigns,
        "has_main_guard": has_main_guard,
        "main_guard_calls": main_guard_calls,
        "dead_code": dead_code,
        "issues": issues,
    }


def _is_main_guard(node):
    """Check if an If node is `if __name__ == '__main__'`."""
    test = node.test
    if isinstance(test, ast.Compare) and len(test.ops) == 1 and isinstance(test.ops[0], ast.Eq):
        left, right = test.left, test.comparators[0]
        vals = set()
        for n in (left, right):
            if isinstance(n, ast.Name):
                vals.add(n.id)
            elif isinstance(n, ast.Constant) and isinstance(n.value, str):
                vals.add(n.value)
        return "__name__" in vals and "__main__" in vals
    return False


def _detect_issues(tree, source, functions):
    issues = []
    lines = source.splitlines()

    for node in ast.walk(tree):
        # bare except
        if isinstance(node, ast.ExceptHandler) and node.type is None:
            issues.append(
                {
                    "type": "bare_except",
                    "line": node.lineno,
                    "message": "Bare `except:` catches all exceptions including KeyboardInterrupt and SystemExit",
                }
            )
        # mutable default argument
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for default in node.args.defaults + node.args.kw_defaults:
                if default and isinstance(default, (ast.List, ast.Dict, ast.Set)):
                    issues.append(
                        {
                            "type": "mutable_default",
                            "line": node.lineno,
                            "message": f"Mutable default argument in `{node.name}()` — shared across calls",
                        }
                    )
        # large function (>80 lines)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            end = getattr(node, "end_lineno", node.lineno)
            if end - node.lineno > 80:
                issues.append(
                    {
                        "type": "large_function",
                        "line": node.lineno,
                        "message": f"`{node.name}()` is {end - node.lineno} lines — consider splitting",
                    }
                )
        # global statement
        if isinstance(node, ast.Global):
            issues.append(
                {
                    "type": "global_var",
                    "line": node.lineno,
                    "message": f"`global {', '.join(node.names)}` — global mutable state can cause bugs",
                }
            )
        # nested function that captures mutable outer variable (potential closure issue)
        # open() without context manager
        if isinstance(node, ast.Assign):
            if isinstance(node.value, ast.Call):
                n = _resolve_call_name(node.value.func)
                if n == "open":
                    issues.append(
                        {
                            "type": "open_no_with",
                            "line": node.lineno,
                            "message": "`open()` assigned to variable — use `with` statement to avoid resource leak",
                        }
                    )

    # check for unused imports (simple heuristic: name not found in source after import line)
    for imp in _collect_imports_flat(tree):
        name = imp["used_as"]
        # search for the name in source after the import line
        after_import = "\n".join(lines[imp["line"] :])
        # use word boundary match
        if not re.search(r"\b" + re.escape(name) + r"\b", after_import):
            issues.append({"type": "unused_import", "line": imp["line"], "message": f"Import `{name}` appears unused"})

    return issues


def _collect_imports_flat(tree):
    result = []
    for node in ast.iter_child_nodes(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                result.append({"used_as": a.asname or a.name.split(".")[0], "line": node.lineno})
        elif isinstance(node, ast.ImportFrom):
            for a in node.names:
                if a.name == "*":
                    continue
                result.append({"used_as": a.asname or a.name, "line": node.lineno})
    return result


# ── Project-level analyzer ────────────────────────────────────────────────────


def find_python_files(root):
    root = Path(root)
    skip = {".git", "__pycache__", ".venv", "venv", "env", "node_modules", ".tox", ".eggs", "build", "dist"}
    files = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in skip]
        for f in filenames:
            if f.endswith(".py"):
                files.append(Path(dirpath) / f)
    return sorted(files)


def detect_entry_point(root, file_analyses, hint=None):
    """Detect the project entry point. Priority: --entry hint > main.py > __main__.py > setup.py > file with main guard."""
    root = Path(root)
    if hint:
        hp = root / hint
        if hp.exists():
            return str(hp)

    priority_names = ["main.py", "__main__.py", "app.py", "run.py", "manage.py", "setup.py"]
    for name in priority_names:
        p = root / name
        if p.exists():
            return str(p)

    # find files with if __name__ == "__main__"
    candidates = [fp for fp, data in file_analyses.items() if data.get("has_main_guard")]
    if len(candidates) == 1:
        return candidates[0]
    # prefer shortest path (top-level)
    if candidates:
        return min(candidates, key=lambda x: len(Path(x).parts))
    # fallback: first file
    return next(iter(file_analyses), None)


def build_cross_file_graph(file_analyses):
    """Build import edges between project files and detect cross-file call targets."""
    # map module names to filepaths
    module_to_file = {}
    for fp in file_analyses:
        p = Path(fp)
        mod = p.stem
        module_to_file[mod] = fp
        # also try dotted path relative to common root
        parts = list(p.parts)
        for i in range(len(parts)):
            dotted = ".".join(parts[i:]).replace(".py", "")
            module_to_file[dotted] = fp

    import_edges = []  # [{from_file, to_file, names, line}]
    for fp, data in file_analyses.items():
        for imp in data.get("imports", []):
            mod = imp["module"]
            target = module_to_file.get(mod) or module_to_file.get(mod.split(".")[0])
            if target and target != fp:
                names = [n["name"] for n in imp.get("names", [])] if imp["is_from"] else [mod]
                import_edges.append({"from_file": fp, "to_file": target, "names": names, "line": imp["line"]})

    return import_edges, module_to_file


def analyze_project(root, entry_hint=None):
    root = Path(root).resolve()
    py_files = find_python_files(root)
    if not py_files:
        return {"error": f"No Python files found in {root}"}

    file_analyses = {}
    for f in py_files:
        file_analyses[str(f)] = analyze_file(f)

    entry = detect_entry_point(root, file_analyses, entry_hint)
    import_edges, module_map = build_cross_file_graph(file_analyses)

    # cross-file dead code: functions not called from any file
    all_calls = set()
    for data in file_analyses.values():
        for fn in data.get("functions", {}).values():
            for c in fn["calls"]:
                all_calls.add(c["name"])
                if "." in c["name"]:
                    all_calls.add(c["name"].rsplit(".", 1)[-1])
        for c in data.get("global_calls", []):
            all_calls.add(c["name"])
        for c in data.get("main_guard_calls", []):
            all_calls.add(c["name"])

    project_dead = []
    for fp, data in file_analyses.items():
        for name, info in data.get("functions", {}).items():
            short = name.split(".")[-1] if "." in name else name
            if short.startswith("__") and short.endswith("__"):
                continue
            if name not in all_calls and short not in all_calls and not info.get("decorators"):
                project_dead.append({"name": name, "file": fp, "line": info["line"]})

    # make paths relative for readability
    def rel(p):
        try:
            return str(Path(p).relative_to(root))
        except ValueError:
            return p

    for edge in import_edges:
        edge["from_file"] = rel(edge["from_file"])
        edge["to_file"] = rel(edge["to_file"])
    for item in project_dead:
        item["file"] = rel(item["file"])

    rel_analyses = {rel(k): v for k, v in file_analyses.items()}

    return {
        "root": str(root),
        "entry_point": rel(entry) if entry else None,
        "file_count": len(py_files),
        "files": rel_analyses,
        "import_edges": import_edges,
        "project_dead_code": project_dead,
    }


# ── CLI ───────────────────────────────────────────────────────────────────────


def main():
    if len(sys.argv) < 3:
        print("Usage: python analyze.py script <file.py>")
        print("       python analyze.py project <dir/> [--entry main.py]")
        sys.exit(1)

    mode, target = sys.argv[1], sys.argv[2]
    if mode == "script":
        result = analyze_file(target)
    elif mode == "project":
        entry = None
        if "--entry" in sys.argv:
            idx = sys.argv.index("--entry")
            if idx + 1 < len(sys.argv):
                entry = sys.argv[idx + 1]
        result = analyze_project(target, entry)
    else:
        print(f"Unknown mode: {mode}. Use 'script' or 'project'.")
        sys.exit(1)

    print(json.dumps(result, indent=2, default=str))


if __name__ == "__main__":
    main()
