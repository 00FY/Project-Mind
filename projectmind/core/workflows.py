"""Member 4 orchestration of real code, memory and verification services."""

from __future__ import annotations

import json
import logging
from collections import Counter
from dataclasses import asdict
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from typing import cast
from uuid import uuid4

from projectmind.code_intelligence.service import CodeIntelligenceService
from projectmind.core.interfaces import IndexResult, ProjectMindCore
from projectmind.graph.service import GraphifyService
from projectmind.memory.change_event import ChangeEvent
from projectmind.memory.code_snapshot import FileSystemCodeSnapshotProvider
from projectmind.memory.constitution import ProjectConstitution
from projectmind.memory.enums import MemoryOrigin, MemoryType
from projectmind.memory.evidence import Evidence, EvidenceKind, EvidenceStatus
from projectmind.memory.evidence_verification_service import EvidenceVerificationService
from projectmind.memory.evidence_verifier import EvidenceVerifier
from projectmind.memory.evolution import MemoryEvolutionService
from projectmind.memory.impact import ChangeImpactAnalyzer
from projectmind.memory.knowledge_extraction import KnowledgeExtractor, MemoryCandidate
from projectmind.memory.models import Memory
from projectmind.memory.project_memory import SQLiteProjectMemory

logger = logging.getLogger(__name__)


def memory_service(core: ProjectMindCore) -> SQLiteProjectMemory:
    service = core.project_memory
    if not isinstance(service, SQLiteProjectMemory):
        raise RuntimeError("This operation requires the SQLite project memory service.")
    return service


def index_and_learn(core: ProjectMindCore, root: str) -> IndexResult:
    """Index code and persist grounded facts without changing existing validity."""
    if (
        isinstance(core._project_memory, SQLiteProjectMemory)
        and Path(root).resolve() != core._project_memory.project_root
    ):
        raise ValueError("Index root must match the configured memory project root.")
    if core.graph_service is not None:
        if Path(root).resolve() != core.graph_service.root:
            raise ValueError("Index root must match the configured graph project root.")
    result = core.code_intelligence.index_project(root)
    if core.graph_service is not None:
        result.graph_result = core.graph_service.build()
    if not isinstance(core.code_intelligence, CodeIntelligenceService):
        return result  # Preserve the original contract for adapters and test doubles.
    if not isinstance(core._project_memory, SQLiteProjectMemory):
        return result
    service = core.code_intelligence
    memory = core._project_memory
    if Path(root).resolve() != memory.project_root:
        raise ValueError("Index root must match the configured memory project root.")
    candidates = KnowledgeExtractor().extract(
        entities=service.get_entities(),
        relationships=service.indexer.relationships,
    )
    verifier = EvidenceVerifier(FileSystemCodeSnapshotProvider(memory.project_root))
    evolution = MemoryEvolutionService(memory.repository)
    counts: Counter[str] = Counter()
    for candidate in candidates:
        # Only newly introduced evidence receives a baseline. Never reset a
        # stored baseline to the current file during reindexing.
        try:
            memory.repository.get_evidence(candidate.evidence.id)
        except KeyError:
            verification = verifier.verify(candidate.evidence)
            if verification.status != EvidenceStatus.VALID:
                continue
            candidate.evidence.content_hash = verification.content_hash
            candidate.evidence.status = verification.status
            candidate.evidence.last_checked_at = verification.last_checked_at
        outcome = evolution.evolve(candidate)
        counts[outcome.action.value] += 1
    logger.info(
        "Index/learn run_id=%s files=%d outcomes=%s",
        uuid4().hex,
        result.files_indexed,
        dict(counts),
    )
    return result


def graph_service(core: ProjectMindCore, enable: bool = False) -> GraphifyService:
    """Get the configured project's graph adapter; optionally enable session retrieval/indexing."""
    from projectmind.platform.config.settings import get_settings
    from projectmind.retrieval.service import RetrievalService

    settings = get_settings()
    service = core.graph_service or GraphifyService(
        settings.project.root, settings.project.memory_dir, settings.project.exclude_patterns
    )
    if enable:
        core.graph_service = service
        if isinstance(core._context_retriever, RetrievalService):
            core._context_retriever.graph_service = service
    return service


def analyze_changes(core: ProjectMindCore, events: list[dict], verify: bool = False) -> dict:
    """Map validated change events to affected memories; verification is explicit."""
    memory = memory_service(core)
    parsed = [ChangeEvent.from_dict(event, str(memory.project_root)) for event in events]
    graph = core.code_insights.get_dependency_graph()
    analyzer = ChangeImpactAnalyzer(memory.repository, graph)
    reports = [analyzer.analyze(event) for event in parsed]
    verifications = {}
    transitions = {}
    if verify:
        ids = sorted({item.memory_id for report in reports for item in report.impacted})
        verifier = EvidenceVerificationService(
            memory.repository, EvidenceVerifier(FileSystemCodeSnapshotProvider(memory.project_root))
        )
        verifications = verifier.verify_memories(ids)
        transitions = verifier.apply_memory_review_findings(verifications)
    result = {
        "run_id": uuid4().hex,
        "timestamp": datetime.now(UTC).isoformat(),
        "reports": [report.model_dump(mode="json") for report in reports],
        "verification": {key: asdict(value) for key, value in verifications.items()},
        "transitions": transitions,
    }
    # Store JSON-safe history without source snippets or conversation contents.
    result = json.loads(json.dumps(result, default=str))
    memory.repository.save_audit_run(result["run_id"], result)
    logger.info(
        "Impact run_id=%s events=%d verified=%d", result["run_id"], len(parsed), len(verifications)
    )
    return cast(dict, result)


def set_constitution(core: ProjectMindCore, data: dict) -> dict:
    """Validate and append an immutable version of the user's project rules."""
    constitution = ProjectConstitution.model_validate(data)
    memory = memory_service(core)
    version = memory.repository.save_constitution(constitution)
    logger.info("Constitution saved version=%d", version)
    return {"version": version, "constitution": constitution.model_dump(mode="json")}


def remember_decision(
    core: ProjectMindCore,
    subject: str,
    content: str,
    evidence_file: str,
    rationale: str = "",
    replace: bool = False,
) -> dict:
    """Persist an explicitly supplied decision with existing local file evidence."""
    if not subject.strip() or not content.strip():
        raise ValueError("subject and content cannot be blank.")
    memory = memory_service(core)
    snapshot = FileSystemCodeSnapshotProvider(memory.project_root).get_snapshot(evidence_file)
    if snapshot is None:
        raise ValueError("evidence_file must name an existing file inside the project.")
    now = datetime.now(UTC)
    text = content.strip() + (f"\nRationale: {rationale.strip()}" if rationale.strip() else "")
    digest = sha256(f"{subject}|{text}|{snapshot.file_path}".encode()).hexdigest()[:24]
    evidence = Evidence(
        id=f"decision_evidence_{digest}",
        kind=EvidenceKind.DOCUMENT,
        file_path=snapshot.file_path,
        description="User supplied decision evidence.",
    )
    verification = EvidenceVerifier(FileSystemCodeSnapshotProvider(memory.project_root)).verify(
        evidence
    )
    evidence.content_hash = verification.content_hash
    evidence.status = verification.status
    evidence.last_checked_at = verification.last_checked_at
    candidate = MemoryCandidate(
        memory=Memory(
            id=f"decision_{digest}",
            type=MemoryType.DECISION,
            content=text,
            subject=subject.strip(),
            value=content.strip(),
            origin=MemoryOrigin.DETERMINISTIC,
            importance=0.8,
            confidence=1.0,
            created_at=now,
            updated_at=now,
            evidence=[evidence.id],
        ),
        evidence=evidence,
    )
    return asdict(
        MemoryEvolutionService(memory.repository).evolve(candidate, confirm_replacement=replace)
    )
