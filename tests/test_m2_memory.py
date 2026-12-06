"""M2 contracts: memory store, project scoping, influence records and memory API.

Every store lives under a pytest or temporary directory; the real memory
database is never opened.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from hypothesis import HealthCheck, assume, given, settings
from hypothesis import strategies as st

from app.memory.influence import load_influence, retrieve_for_run
from app.memory.models import CATEGORIES, VERIFICATION_STATUSES, MemoryEntry
from app.memory.projects import NO_PROJECT_NOTICE, ProjectRegistry, identify_active_project
from app.memory.secrets import secret_kinds
from app.memory.store import MemoryStore, open_or_none
from app.models.errors import MemoryWriteRejected

PBT = settings(
    max_examples=25,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)

PROJECTS = ["proj-a", "proj-b", "proj-c"]

# No '-', '@', '.', '/', '\\' or '_' so generated text cannot form a secret by accident;
# the remaining rare shapes (40-hex runs, AKIA keys) are filtered with ``assume``.
_CLEAN = st.text(alphabet="abcdefghijklmnopqrstuvwxyz ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789", min_size=1, max_size=80)
_ALNUM = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
_SECRETS = st.one_of(
    st.text(alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789", min_size=16, max_size=16).map(lambda s: f"AKIA{s}"),
    st.text(alphabet=_ALNUM, min_size=12, max_size=30).map(lambda s: f"sk-{s}"),
    st.text(alphabet=_ALNUM, min_size=20, max_size=30).map(lambda s: f"ghp_{s}"),
    st.text(alphabet=_ALNUM, min_size=20, max_size=30).map(lambda s: f"hf_{s}"),
    st.text(alphabet=_ALNUM, min_size=16, max_size=30).map(lambda s: f"Bearer {s}"),
    st.text(alphabet="abcdefghij", min_size=6, max_size=16).map(lambda s: f"password={s}"),
    st.text(alphabet=_ALNUM, min_size=8, max_size=24).map(lambda s: f"OPENAI_API_KEY={s}x"),
)
_CONDITIONS = st.dictionaries(
    st.sampled_from(["gpu", "driver", "batch", "precision"]),
    st.one_of(st.integers(-1000, 1000), st.sampled_from(["fp16", "bf16", "a100", "t4"])),
    max_size=3,
)


def _entry(category: str = "user", content: str = "note", project_id: str | None = None, **extra) -> MemoryEntry:
    return MemoryEntry(
        category=category,
        content=content,
        verification_status=extra.pop("verification_status", "observed"),
        project_id=project_id,
        **extra,
    )


@pytest.fixture()
def store(tmp_path: Path):
    opened = MemoryStore(tmp_path / "memory" / "memory.sqlite3", default_limit=20)
    yield opened
    opened.close()


# ---------------------------------------------------------------------------
# Property 7
# ---------------------------------------------------------------------------


@PBT
@given(
    category=st.sampled_from(CATEGORIES),
    status=st.sampled_from(VERIFICATION_STATUSES),
    project=st.sampled_from(PROJECTS),
    content=_CLEAN,
    conditions=_CONDITIONS,
    secret=st.one_of(st.none(), _SECRETS),
)
def test_property_7_memory_write_validation_and_round_trip(
    store: MemoryStore, category, status, project, content, conditions, secret
) -> None:
    """Feature: adaptive-intelligence, Property 7: Memory write validation and round trip

    **Validates: Requirements 4.2, 4.3, 4.4, 4.8**
    """
    assume(content.strip())
    assume(not secret_kinds(content))
    text = content if secret is None else f"{content} {secret} {content}"
    entry = MemoryEntry(
        category=category,
        content=text,
        verification_status=status,
        project_id=project,
        conditions=conditions,
    )
    before = store.count()
    if secret is not None:
        with pytest.raises(MemoryWriteRejected) as rejected:
            store.write(entry, origin="user")
        assert rejected.value.reason == "secret"
        assert secret not in str(rejected.value)
        assert store.count() == before
        return

    written = store.write(entry, origin="orchestrator")
    read = store.get(written.id)
    assert read is not None
    assert read.category == category
    assert read.verification_status == status
    assert read.project_id == project
    assert read.conditions == conditions
    assert read.content == text
    assert read.created_at and read.updated_at
    assert store.count() == before + 1


# ---------------------------------------------------------------------------
# Property 8
# ---------------------------------------------------------------------------


@PBT
@given(
    specs=st.lists(
        st.tuples(st.sampled_from(CATEGORIES), st.sampled_from([*PROJECTS, None])),
        min_size=0,
        max_size=12,
    ),
    target=st.sampled_from([*PROJECTS, None]),
)
def test_property_8_project_scoped_retrieval(specs, target) -> None:
    """Feature: adaptive-intelligence, Property 8: Project-scoped retrieval

    **Validates: Requirements 5.4, 5.5**
    """
    with tempfile.TemporaryDirectory() as tmp:
        scoped_store = MemoryStore(Path(tmp) / "m.sqlite3", default_limit=500)
        try:
            written: list[MemoryEntry] = []
            for index, (category, project) in enumerate(specs):
                if category != "user" and project is None:
                    project = PROJECTS[index % len(PROJECTS)]
                written.append(
                    scoped_store.write(
                        _entry(category, f"shared cuda finding {index}", project), origin="orchestrator"
                    )
                )
            expected = {
                e.id for e in written if e.category == "user" or (target is not None and e.project_id == target)
            }
            for query in ("", "shared cuda"):
                hits = scoped_store.search(query, project_id=target, scoped=True)
                got = {hit.entry.id for hit in hits}
                assert got == expected
                for hit in hits:
                    assert hit.entry.category == "user" or hit.entry.project_id == target
        finally:
            scoped_store.close()


# ---------------------------------------------------------------------------
# Store examples
# ---------------------------------------------------------------------------


def test_crud_keeps_fts_index_in_sync(store: MemoryStore) -> None:
    entry = store.write(_entry("engineering", "cuda graph capture stalls", "proj-a"), origin="user")
    assert [h.entry.id for h in store.search("capture", project_id="proj-a")] == [entry.id]

    updated = store.update(entry.id, {"content": "nccl timeout on allreduce"})
    assert updated.updated_at > entry.updated_at
    assert updated.content == "nccl timeout on allreduce"
    assert store.search("capture", project_id="proj-a") == []
    assert store.fts_count("capture") == 0
    assert [h.entry.id for h in store.search("allreduce", project_id="proj-a")] == [entry.id]

    assert store.delete(entry.id) is True
    assert store.get(entry.id) is None
    assert store.fts_count("allreduce") == 0
    assert store.delete(entry.id) is False


def test_search_is_relevance_ordered_and_capped(tmp_path: Path) -> None:
    capped = MemoryStore(tmp_path / "capped.sqlite3", default_limit=3)
    try:
        best = capped.write(_entry(content="kernel launch kernel timeout kernel"), origin="user")
        for text in ("kernel launch delay with padding", "kernel one", "kernel two", "kernel three"):
            capped.write(_entry(content=text), origin="user")
        capped.write(_entry(content="unrelated dataloader note"), origin="user")
        hits = capped.search("kernel")
        assert len(hits) == 3
        assert hits[0].entry.id == best.id
        scores = [hit.score for hit in hits]
        assert scores == sorted(scores)
        assert all("kernel" in hit.entry.content for hit in hits)
        assert len(capped.search("kernel", limit=2)) == 2
    finally:
        capped.close()


def test_last_used_at_updates_on_retrieval(store: MemoryStore) -> None:
    entry = store.write(_entry(content="prefer bf16 on this cluster"), origin="user")
    assert entry.last_used_at is None
    store.search("bf16", touch=False)
    assert store.get(entry.id).last_used_at is None
    hits = store.search("bf16")
    assert hits[0].entry.last_used_at is not None
    assert store.get(entry.id).last_used_at == hits[0].entry.last_used_at


def test_provenance_round_trip(store: MemoryStore) -> None:
    provenance = {"run_ids": ["WT-001"], "source": "verification", "evidence_refs": ["ev-1", "ev-2"]}
    entry = store.write(
        _entry("investigation_history", "seed variance hid regression", "proj-a", provenance=provenance),
        origin="orchestrator",
    )
    read = store.get(entry.id)
    assert {k: read.provenance[k] for k in provenance} == provenance
    assert read.provenance["origin"] == "orchestrator"


def test_non_orchestrator_non_user_origin_rejected(store: MemoryStore) -> None:
    with pytest.raises(MemoryWriteRejected) as rejected:
        store.write(_entry(content="sub agent finding"), origin="sub_agent")
    assert rejected.value.reason == "origin"
    assert store.count() == 0


def test_commit_sha_and_repo_path_are_accepted(store: MemoryStore) -> None:
    content = (
        "regression introduced in commit 3f2a9c1e5b7d4f6a8c0e2b4d6f8a1c3e5b7d9f0a "
        r"in C:\Users\alice\repo\app\nodes\intake.py and /home/alice/repo/train.py; "
        "contact alice@example.com, host 10.0.0.12, max_tokens=4096"
    )
    assert secret_kinds(content) == []
    stored = store.write(_entry(content=content), origin="user")
    assert store.get(stored.id).content == content


def test_secret_rejected_on_update_leaves_entry_unchanged(store: MemoryStore) -> None:
    entry = store.write(_entry(content="clean note"), origin="user")
    with pytest.raises(MemoryWriteRejected) as rejected:
        store.update(entry.id, {"content": "token ghp_abcdefghijklmnopqrstuvwxyz"})
    assert rejected.value.reason == "secret"
    assert store.get(entry.id).content == "clean note"


def test_open_or_none_returns_none_on_unopenable_path(tmp_path: Path) -> None:
    directory = tmp_path / "is_a_directory"
    directory.mkdir()
    warnings: list[str] = []
    assert open_or_none(directory, warn=warnings.append) is None
    assert warnings and "memory store unavailable" in warnings[0]


def test_no_project_identified_falls_back_to_user_memory(store: MemoryStore) -> None:
    active = identify_active_project(store, repo_root=None)
    assert active.project_id is None
    assert active.notice == NO_PROJECT_NOTICE
    user = store.write(_entry("user", "user prefers short reports"), origin="user")
    store.write(_entry("project", "project fact", "proj-a"), origin="user")
    assert [h.entry.id for h in store.search("", project_id=active.project_id)] == [user.id]


# ---------------------------------------------------------------------------
# Run wiring examples
# ---------------------------------------------------------------------------


def _build_ctx(settings_factory, tmp_path: Path, run_id: str, **overrides):
    from app.runtime import RunRequest, build_context
    from tests.helpers import FIXTURES

    repo = tmp_path / "workspace"
    repo.mkdir(exist_ok=True)
    cfg = settings_factory(
        repository_root=repo,
        artifact_root=tmp_path / "artifacts",
        fixture_root=FIXTURES,
        warptrace_tools="fixture",
        approval_required=False,
        **overrides.pop("settings", {}),
    )
    request = RunRequest(run_id=run_id, incident_text="throughput dropped", repo_root=repo, **overrides)
    return cfg, build_context(cfg, request)


def test_project_switch_applies_to_next_run(settings_factory, tmp_path: Path) -> None:
    cfg, first = _build_ctx(settings_factory, tmp_path, "RUN-1")
    try:
        assert first.memory is not None
        assert first.active_project.source == "workspace"
        assert first.active_project.project_id.startswith("workspace-")
        assert Path(cfg.memory_db).is_relative_to(tmp_path)
        ProjectRegistry(first.memory).select("alpha")
    finally:
        first.close()

    _, second = _build_ctx(settings_factory, tmp_path, "RUN-2")
    try:
        assert second.active_project.project_id == "alpha"
        assert second.active_project.source == "selected"
    finally:
        second.close()

    _, third = _build_ctx(settings_factory, tmp_path, "RUN-3", project_id="beta")
    try:
        assert third.active_project.project_id == "beta"
        assert third.active_project.source == "explicit"
    finally:
        third.close()


def test_run_continues_without_memory_when_store_cannot_open(settings_factory, tmp_path: Path) -> None:
    blocked = tmp_path / "blocked"
    blocked.mkdir()
    _, ctx = _build_ctx(settings_factory, tmp_path, "RUN-NOMEM", settings={"memory_db_path": blocked})
    try:
        assert ctx.memory is None
        warnings = [e for e in ctx.emitted_events if e.get("node") == "memory" and e.get("level") == "warning"]
        assert warnings and "continuing without memory" in warnings[0]["message"]
        assert ctx.memory_snapshot()["memory_available"] is False
        assert retrieve_for_run(ctx.memory, ctx.memory_influence, "anything") == []
    finally:
        ctx.close()


def test_influence_record_is_emitted_and_persisted_with_retrieved_ids(settings_factory, tmp_path: Path) -> None:
    _, ctx = _build_ctx(settings_factory, tmp_path, "RUN-INF")
    try:
        project = ctx.active_project.project_id
        mine = ctx.memory.write(_entry("project", "dataloader workers starve gpu", project), origin="orchestrator")
        user = ctx.memory.write(_entry("user", "gpu runs need three seeds"), origin="user")
        ctx.memory.write(_entry("project", "gpu note from another repo", "other-project"), origin="user")

        hits = retrieve_for_run(ctx.memory, ctx.memory_influence, "gpu")
        assert {h.entry.id for h in hits} == {mine.id, user.id}
        ctx.memory_influence.set_influence(mine.id, "plan", "step-2")
        with pytest.raises(ValueError):
            ctx.memory_influence.set_influence(user.id, "avoided_experiment", None)

        events = [e for e in ctx.emitted_events if e.get("kind") == "memory_influence"]
        assert events
        last = {row["memory_id"]: row for row in events[-1]["memory_influence"]["entries"]}
        assert last[mine.id] == {"memory_id": mine.id, "influence": "plan", "target": "step-2"}

        ctx.persist_memory_influence()
        rows = {row["memory_id"]: row for row in load_influence(ctx.memory, "RUN-INF")}
        assert set(rows) == {mine.id, user.id}
        assert rows[mine.id]["influence"] == "plan" and rows[mine.id]["target"] == "step-2"
        assert rows[user.id]["influence"] == "none"
        assert set(ctx.memory_snapshot()["memory_retrieved_ids"]) == {mine.id, user.id}
    finally:
        ctx.close()


# ---------------------------------------------------------------------------
# API examples
# ---------------------------------------------------------------------------


def test_memory_api_crud_projects_and_secret_rejection(settings_factory, tmp_path: Path) -> None:
    from app.api.main import create_app
    from tests.helpers import FIXTURES

    repo = tmp_path / "repo"
    repo.mkdir()
    cfg = settings_factory(
        repository_root=repo,
        artifact_root=tmp_path / "artifacts",
        fixture_root=FIXTURES,
        db_path=tmp_path / "artifacts" / "api.sqlite3",
    )
    with TestClient(create_app(cfg)) as client:
        created = client.post(
            "/api/memory",
            json={"category": "project", "content": "fused adam regresses on t4", "project_id": "proj-a"},
        )
        assert created.status_code == 201, created.text
        entry_id = created.json()["id"]
        assert created.json()["verification_status"] == "user_approved"

        secret = client.post("/api/memory", json={"category": "user", "content": "key sk-abcdefghijklmnop123"})
        assert secret.status_code == 422
        assert secret.json()["reason"] == "secret"
        assert "sk-abcdefghijklmnop123" not in secret.text

        missing_project = client.post("/api/memory", json={"category": "engineering", "content": "x"})
        assert missing_project.status_code == 422

        found = client.get("/api/memory", params={"q": "adam"}).json()
        assert [e["id"] for e in found["entries"]] == [entry_id]

        patched = client.patch(f"/api/memory/{entry_id}", json={"verification_status": "verified"})
        assert patched.status_code == 200 and patched.json()["verification_status"] == "verified"

        selected = client.post("/api/memory/projects/select", json={"project_id": "proj-a"})
        assert selected.json() == {"active_project": "proj-a"}
        projects = client.get("/api/memory/projects").json()
        assert projects["active_project"] == "proj-a"
        assert "proj-a" in {p["id"] for p in projects["projects"]}

        assert client.delete(f"/api/memory/{entry_id}").json() == {"id": entry_id, "deleted": True}
        assert client.delete(f"/api/memory/{entry_id}").status_code == 404
        assert client.get("/api/memory", params={"q": "adam"}).json()["entries"] == []

        assert client.get("/api/runs/NOPE-404/memory").status_code == 404
    assert cfg.memory_db.is_file() and cfg.memory_db.is_relative_to(tmp_path)
