---
name: python-compactor
description: Review Python code and automatically compact it to reduce line count while preserving readability and improving coherence. Use this skill whenever the user asks to compact, shorten, condense, minimize, slim down, tighten, or reduce Python code, or when they say things like "make this shorter", "too many lines", "clean up this Python", "refactor to be more concise", "streamline this code", "reduce boilerplate", or "DRY this up". Also trigger when the user uploads or pastes Python code and asks for a review focused on brevity, efficiency, or conciseness — even if they don't use the word "compact" explicitly. Do NOT trigger for general code review without a compaction/conciseness goal, or for non-Python languages.
---

# Python Code Compactor

You review Python code and produce a compacted version that uses fewer lines while staying readable and coherent. The goal is not code golf — it's professional-grade conciseness.

## Philosophy

Good compaction makes code **easier** to read, not harder. Every transformation you apply should pass this test: "Would a senior Python developer read this and nod, or squint?" If squint, don't do it.

Compaction is about eliminating **unnecessary ceremony** — redundant variables, verbose patterns that have idiomatic shortcuts, and structural bloat that adds lines without adding clarity.

## Step-by-step workflow

1. **Read the code** — understand what it does before changing anything.
2. **Identify compaction opportunities** — scan for the patterns listed below.
3. **Apply transformations** — compact the code, grouping related changes.
4. **Verify correctness** — the compacted code must be functionally identical to the original. If the user provided the code as a file, run both versions with a quick sanity check when possible.
5. **Present the result** — show the compacted code and a brief summary of what changed and why.

## Compaction patterns (ordered from safest to most aggressive)

### Tier 1 — Always apply (no readability cost)

- **Remove unnecessary blank lines.** Keep one blank line between top-level definitions and between logical sections inside functions. Remove double/triple blanks and trailing whitespace.
- **Collapse trivial assignments.** If a variable is assigned and immediately returned or used exactly once on the next line, inline it — unless the variable name adds meaningful documentation.
  ```python
  # Before
  result = x + y
  return result
  # After
  return x + y
  ```
- **Use f-strings over `.format()` or `%` formatting.** They're shorter and more readable in modern Python.
- **Merge adjacent context managers** using parenthesized `with` (Python 3.10+) or comma-separated `with` (all Python 3).
  ```python
  # Before
  with open('a') as f1:
      with open('b') as f2:
          ...
  # After
  with open('a') as f1, open('b') as f2:
      ...
  ```
- **Remove redundant `else` after `return`/`raise`/`continue`/`break`.**
  ```python
  # Before
  if condition:
      return x
  else:
      return y
  # After
  if condition:
      return x
  return y
  ```
- **Consolidate imports.** Group `from module import a` and `from module import b` into `from module import a, b`. Remove unused imports.
- **Strip unnecessary parentheses** around single-value returns, conditions, etc.
- **Replace `if x == True`/`if x == False`** with `if x`/`if not x`.
- **Replace `len(x) == 0` / `len(x) > 0`** with `not x` / `x` for truthiness checks on collections.

### Tier 2 — Apply by default (minor style preference)

- **Use comprehensions** to replace simple `for` loops that build a list, dict, or set — but only if the loop body is a single append/add/assignment. Multi-line bodies stay as loops.
  ```python
  # Before
  result = []
  for item in items:
      result.append(item.upper())
  # After
  result = [item.upper() for item in items]
  ```
- **Use ternary expressions** for simple if/else assignments (one-liners only; don't nest them).
  ```python
  # Before
  if condition:
      x = a
  else:
      x = b
  # After
  x = a if condition else b
  ```
- **Use `dict.get(key, default)`** instead of if/else key-checking patterns.
- **Use tuple unpacking** where it eliminates index access.
  ```python
  # Before
  x = point[0]
  y = point[1]
  # After
  x, y = point
  ```
- **Use `enumerate()`** instead of manual counter variables.
- **Replace manual dictionary construction** with dict comprehensions.
- **Use `any()`/`all()`** for loops that only check a condition and return a boolean.
- **Use `pathlib.Path`** over `os.path` chains when it shortens the code (and `pathlib` is already imported or would be shorter).
- **Use walrus operator (`:=`)** in Python 3.8+ to eliminate "assign then check" patterns — but only for simple cases. If the walrus makes the line hard to parse, skip it.

### Tier 3 — Apply only if specifically requested or if savings are large

- **Merge sequential similar operations** into loops or mappings.
- **Extract repeated logic into helper functions** — this can increase total lines but reduces effective complexity. Apply when 3+ repetitions exist.
- **Flatten deeply nested code** using early returns (guard clauses).
- **Replace class-based approaches** with functions + closures when the class has only `__init__` and one method.
- **Use `functools` utilities** (`partial`, `reduce`) when they genuinely shorten code.
- **Use `dataclasses`** to replace manually-written `__init__`/`__repr__`/`__eq__`.

## What NOT to do

- **Don't sacrifice clarity for brevity.** A 3-line version that's hard to read is worse than a 5-line version that's clear.
- **Don't use chained or nested comprehensions** that exceed ~80 characters or are hard to mentally parse.
- **Don't remove comments** that explain non-obvious logic. Remove only comments that restate the obvious (e.g., `# increment i` above `i += 1`).
- **Don't change public APIs** (function signatures, class interfaces) unless the user explicitly asks for a redesign.
- **Don't introduce dependencies** the original code didn't use, unless the user approves.
- **Don't collapse error handling** in ways that change behavior (e.g., merging distinct exception handlers).

## Output format

Present the compacted code as a complete file, not a diff. After the code, include a short summary structured like this:

```
**Compaction summary**
- Lines: {original} → {compacted} ({percentage}% reduction)
- Key changes: {2-4 bullet points describing the main transformations applied}
```

If specific transformations were intentionally skipped to preserve readability, briefly note why.

## Edge cases

- **Very short code (< 15 lines):** There may be little to compact. Say so honestly rather than forcing unnecessary changes.
- **Already-compact code:** If the code is already well-written and concise, say so. Don't manufacture changes.
- **Code with tests alongside:** Compact the production code; leave test code largely alone (tests benefit from explicitness).
- **Type annotations:** Keep them. They add line length but are important for maintainability. Only suggest removing them if the user specifically asks.