"""Run the integrated project locally without an LLM or external database.

Usage: python scripts/demo_projectmind.py
Creates a temporary sample project and leaves existing project data untouched.
"""

import json
import os
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="projectmind-demo-") as directory:
        root = Path(directory)
        (root / "auth.py").write_text("def authenticate():\n    return True\n", encoding="utf-8")
        (root / "design.md").write_text("Store project memory locally using SQLite.\n", encoding="utf-8")
        (root / "constitution.json").write_text(json.dumps({
            "goal": "Provide reliable local project memory",
            "constraints": ["Keep project memory local"],
            "decisions": ["Use SQLite for persistence"],
        }), encoding="utf-8")
        env = dict(os.environ)
        env["PYTHONUTF8"] = "1"
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        # Keep the demonstration independent of an unrelated configured project.
        for key in list(env):
            if key.startswith("PROJECTMIND_"):
                del env[key]

        def run(*args: str) -> str:
            completed = subprocess.run(
                [sys.executable, "-m", "projectmind.platform.cli.main", *args],
                cwd=root, env=env, capture_output=True, text=True, encoding="utf-8",
                timeout=60, check=True,
            )
            return completed.stdout

        run("init", "--name", "ProjectMind demo")
        run("constitution", "--file", "constitution.json")
        run("index")
        decision = json.loads(run("remember", "--subject", "database", "--content", "Use SQLite",
                                  "--evidence-file", "design.md", "--rationale", "Local operation"))
        initial = json.loads(run("context", "authenticate", "--json-output"))
        (root / "auth.py").write_text("def authenticate():\n    return False\n", encoding="utf-8")
        (root / "changes.json").write_text(json.dumps([{
            "schema_version": 1, "commit": "demo-working-tree", "file": "auth.py",
            "change": "MODIFIED", "committed_at": datetime.now(UTC).isoformat(),
            "affected_symbols": [],
        }]), encoding="utf-8")
        impact = json.loads(run("impact", "--file", "changes.json", "--verify"))
        history = json.loads(run("history", "--memory-id", decision["memory_id"]))
        print(json.dumps({
            "initial_code_chunks": len(initial["code_chunks"]),
            "initial_knowledge_items": len(initial["knowledge_items"]),
            "decision_action": decision["action"],
            "affected_memories": sum(len(report["impacted"]) for report in impact["reports"]),
            "review_transitions": impact["transitions"],
            "persisted_audit_runs": len(history["audit_runs"]),
        }, indent=2))


if __name__ == "__main__":
    main()
