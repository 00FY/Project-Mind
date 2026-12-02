# ProjectMind Path Policy

## Purpose
Ensure consistent, portable file paths across operating systems and components.

## Rules

1. All stored and incoming project file paths must be relative to the project root.
2. Use forward slashes (`/`) as path separators, regardless of operating system.
3. Do not store paths with a leading `./`.
4. Absolute paths must be converted to project-root-relative paths at system boundaries.
5. Paths must not escape the project root. Reject paths that resolve outside it.
6. Demo evidence paths must be stored relative to the project root.

## Examples

| Input or stored path | Expected representation |
|---|---|
| `src\main.py` | `src/main.py` |
| `./src/main.py` | `src/main.py` |
| `/project/root/src/main.py` | `src/main.py` |
| `tests/test_memory.py` | `tests/test_memory.py` |

## Implementation

Path normalization must happen at the boundary where paths enter ProjectMind.
Internal storage and APIs should use the normalized representation.

The project root is the reference point for resolving and validating paths.
