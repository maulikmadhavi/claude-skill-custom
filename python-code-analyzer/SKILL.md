---
name: python-code-analyzer
description: Analyze Python code structure, execution flow, and quality — at either script level (single file) or project level (multi-file). Use this skill when the user asks to "trace", "analyze", "map", "visualize", or "review" a Python script's flow, call graph, or architecture. Also trigger when users ask about dead code detection, execution paths, bottleneck identification, dependency mapping between files, or "how does this code work" for Python files or projects. Trigger for phrases like "show me the flow", "what calls what", "find unused code", "trace the entry point", "map this project", "architecture diagram", "call graph", or "code structure". This skill is Python-only — do not trigger for other languages.
---

# Python Code Analyzer

Analyze Python code to produce visual execution flow diagrams (Mermaid), dead code reports, issue detection, and architecture maps. Two modes: **script** (single file) and **project** (multi-file).

## Decide the mode

| Signal | Mode |
|---|---|
| User provides/references a single `.py` file | **script** |
| User points to a directory or says "project", "codebase", "repo" | **project** |
| Multiple `.py` files mentioned but no directory | **project** — treat their common parent as root |
| Ambiguous | Ask: "Should I analyze just this file, or the full project directory?" |

## Step-by-step workflow

### 1. Run the static analysis script

The skill bundles `scripts/analyze.py` which extracts structure via Python's AST module. Run it first — its JSON output is the foundation for everything that follows.

```bash
# Script mode
python /path/to/skill/scripts/analyze.py script /path/to/file.py > /tmp/analysis.json

# Project mode
python /path/to/skill/scripts/analyze.py project /path/to/project/ > /tmp/analysis.json

# Project mode with explicit entry point
python /path/to/skill/scripts/analyze.py project /path/to/project/ --entry app.py > /tmp/analysis.json
```

Read the JSON output. It contains: functions, classes, imports, call relationships, dead code candidates, and detected issues.

### 2. Trace the execution flow

Starting from the entry point, walk the call graph depth-first:

**Script mode entry point priority:**
1. `if __name__ == "__main__":` block
2. A `main()` function
3. Top-level calls (module-level statements executed on import)
4. If none found, note "No clear entry point — this file is likely a library module"

**Project mode entry point priority:**
The analysis script auto-detects this, but verify it makes sense. Priority: `main.py` > `__main__.py` > `app.py` > `run.py` > `manage.py` > file with main guard > first file alphabetically.

### 3. Generate the Mermaid execution flow diagram

Build a Mermaid flowchart showing how execution flows from the entry point through functions and classes.

#### Script mode — single-file flowchart

```mermaid
flowchart TD
    START["🚀 Entry: __main__ guard"] --> main["main()"]
    main --> parse_args["parse_args()"]
    main --> build["build_detector(args)"]
    build --> TD["TritonDetector.__init__()"]
    TD --> resolve_io["_resolve_io_dtype()"]
    TD --> resolve_hw["_resolve_input_hw()"]
    resolve_hw -->|"fallback"| local_cfg["_resolve_input_hw_from_local_config()"]
    main --> run_cli["run_cli(args, det)"]
    run_cli --> infer["infer_image(img)"]
    infer --> preprocess["_preprocess()"]
    infer --> decode["_decode()"]
    infer --> postprocess["_postprocess()"]
    postprocess --> nms["nms()"]
    run_cli -->|"if args.save"| annotate["annotate()"]

    style START fill:#2d6a4f,color:#fff
```

Rules for the flowchart:
- Use `flowchart TD` (top-down) for files with < 20 nodes, `flowchart LR` (left-right) if wider than deep.
- Label entry node with 🚀 emoji and green fill.
- Show conditional branches with labels on edges: `-->|"if condition"|`.
- Group class methods visually using `subgraph ClassName`.
- Keep node labels short: `function_name()` — no args unless critical for understanding.
- Limit to ~30 nodes max. If larger, show top 2 levels of calls and note "deeper calls omitted for clarity."
- Color dead code nodes red: `style node_id fill:#d32f2f,color:#fff`

#### Project mode — cross-file architecture diagram

For project mode, generate TWO diagrams:

**Diagram 1: File dependency graph**
```mermaid
flowchart LR
    subgraph entrypoint
        main_py["main.py"]
    end
    main_py --> detector["detector.py"]
    main_py --> utils["utils.py"]
    detector --> preprocessing["preprocessing.py"]
    detector --> postprocessing["postprocessing.py"]
    utils --> config["config.py"]

    style main_py fill:#2d6a4f,color:#fff
```

**Diagram 2: Execution flow across files** — same structure as script mode but with `subgraph filename.py` grouping functions by file.

### 4. Generate the analysis report

After the diagrams, produce a structured Markdown report.

#### Report structure

```markdown
## 📊 Analysis Summary

| Metric | Value |
|---|---|
| Mode | Script / Project |
| Files analyzed | N |
| Total lines | N |
| Functions / Methods | N |
| Classes | N |
| Entry point | `filename.py` → `main()` |

## 🔀 Execution Flow

[Mermaid diagram(s) here]

Brief prose explanation of the main execution path — 3-5 sentences
describing what happens from entry to exit.

## 🔴 Dead Code

List functions/methods that are defined but never called. For each:
- **`function_name()`** (line N) — reason it appears unused

If no dead code found, say: "No dead code detected — all defined functions are reachable."

## ⚠️ Potential Issues

Group by severity. For each issue:
- **[type]** `description` (line N)
- **Suggestion:** how to fix it

Issue types to check (the script detects these, but also add your own analysis):
- 🔴 **Critical:** bare except, open() without with, mutable default args
- 🟡 **Warning:** unused imports, global mutable state, very large functions (>80 lines)
- 🔵 **Info:** possible bottlenecks (nested loops over large data, repeated I/O in loops)

## 💡 Suggestions

Offer 2-5 concrete improvement suggestions. Focus on:
- **Memory:** large data structures held unnecessarily, missing generators for large sequences
- **Performance:** O(n²) patterns, redundant recomputation, I/O in hot loops
- **Readability:** functions doing too many things, unclear naming, missing type hints
- **Architecture** (project mode): circular imports, god modules, missing separation of concerns

## 📁 File Map (project mode only)

Table of all files with line count, function count, and role:

| File | Lines | Functions | Role |
|---|---|---|---|
| main.py | 45 | 3 | Entry point, CLI |
| detector.py | 180 | 12 | Core detection logic |
```

### 5. Present the output

Create the report as a `.md` file and save to `/mnt/user-data/outputs/`. For the Mermaid diagrams, also render them inline using the Mermaid artifact format (`.mermaid` file) so the user can see them visually.

If the codebase is very large (>30 files or >5000 lines), note which areas were prioritized and offer to deep-dive into specific modules.

## Interpreting the analysis script output

The `scripts/analyze.py` JSON output has this structure:

**Script mode keys:** `filepath`, `total_lines`, `functions`, `classes`, `imports`, `global_calls`, `global_assigns`, `has_main_guard`, `main_guard_calls`, `dead_code`, `issues`

**Project mode keys:** `root`, `entry_point`, `file_count`, `files` (dict of filepath → script-mode data), `import_edges` (cross-file imports), `project_dead_code`

Each function entry contains: `line`, `end_line`, `line_count`, `calls` (list of `{name, line}`), `decorators`, `args`, `is_async`, `is_method`, `class`.

Each issue contains: `type`, `line`, `message`. Types: `bare_except`, `mutable_default`, `large_function`, `global_var`, `open_no_with`, `unused_import`.

## Important guidelines

- **Python only.** This skill does not analyze other languages. If the user provides non-Python code, say so and decline.
- **AST analysis is conservative.** It traces static call relationships — it cannot follow dynamic dispatch (e.g., `getattr` calls, plugin systems). Note this limitation when relevant.
- **Don't fabricate issues.** If the analysis finds nothing, say the code looks clean. Don't invent problems to fill the report.
- **Keep diagrams readable.** A 100-node Mermaid chart is useless. Collapse low-level helper calls and focus on the architectural story.
- **Large project cutoff.** For projects with >50 Python files, analyze the entry point file and its direct dependencies first. Offer to expand to other modules on request.