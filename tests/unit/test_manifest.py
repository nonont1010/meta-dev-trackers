from datetime import datetime, timezone
from pathlib import Path

import pytest

from metatrack import model
from metatrack.errors import ValidationError

UTC = timezone.utc
NOW = datetime(2026, 12, 2, 0, 0, 0, tzinfo=UTC)

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "SWARM.md"


# --- TC-H07 --------------------------------------------------------------


def test_compile_manifest_fixture_produces_two_prompts():
    text = FIXTURE.read_text(encoding="utf-8")
    plan, prompts = model.compile_manifest(text, root="/work", prior=None, phase_overrides={}, now=NOW)
    assert len(prompts) == 2
    ids = {a["id"] for a in plan["agents"]}
    assert ids == {"api", "web"}
    assert plan["project"] == "Swarm Demo"
    assert plan["tagline"] == "Parallel work, one tracker"


def test_compile_manifest_prompt_paths():
    text = FIXTURE.read_text(encoding="utf-8")
    _, prompts = model.compile_manifest(text, root="/work", prior=None, phase_overrides={}, now=NOW)
    paths = {p for p, _ in prompts}
    assert paths == {"docs/swarm/prompts/api.md", "docs/swarm/prompts/web.md"}


def test_compile_manifest_placeholders_substituted():
    text = FIXTURE.read_text(encoding="utf-8")
    _, prompts = model.compile_manifest(text, root="/work", prior=None, phase_overrides={}, now=NOW)
    body_by_path = dict(prompts)
    api_body = body_by_path["docs/swarm/prompts/api.md"]
    assert "{{" not in api_body
    assert "/work" in api_body
    assert "`src/api`" in api_body


def test_compile_manifest_role_body_appended_to_matching_role_only():
    text = FIXTURE.read_text(encoding="utf-8")
    _, prompts = model.compile_manifest(text, root="/work", prior=None, phase_overrides={}, now=NOW)
    body_by_path = dict(prompts)
    api_body = body_by_path["docs/swarm/prompts/api.md"]
    web_body = body_by_path["docs/swarm/prompts/web.md"]
    assert "backend test suite" in api_body
    assert "backend test suite" not in web_body


def test_compile_manifest_phases_derived_when_no_prior():
    text = FIXTURE.read_text(encoding="utf-8")
    plan, _ = model.compile_manifest(text, root="/work", prior=None, phase_overrides={}, now=NOW)
    assert [p["id"] for p in plan["phases"]] == ["p1"]
    assert plan["phases"][0]["status"] == "pending"


def test_compile_manifest_phase_override():
    text = FIXTURE.read_text(encoding="utf-8")
    plan, _ = model.compile_manifest(text, root="/work", prior=None, phase_overrides={"p1": "active"}, now=NOW)
    assert plan["phases"][0]["status"] == "active"


def test_compile_manifest_prior_agent_kept_when_not_in_manifest():
    prior = {
        "project": "Old", "tagline": "", "startedAt": model.timestr(NOW), "appUrl": "", "appLabel": "",
        "targets": [], "phases": [{"id": "p0", "name": "Old phase", "status": "done", "startedAt": None, "endedAt": None}],
        "agents": [{"id": "legacy", "name": "Legacy", "role": "ops", "model": "", "phase": "p0", "wave": None, "kind": "agent", "owns": [], "desc": ""}],
    }
    text = FIXTURE.read_text(encoding="utf-8")
    plan, _ = model.compile_manifest(text, root="/work", prior=prior, phase_overrides={}, now=NOW)
    ids = {a["id"] for a in plan["agents"]}
    assert "legacy" in ids
    assert "api" in ids and "web" in ids
    # prior phases kept verbatim since phases were non-empty
    assert [p["id"] for p in plan["phases"]] == ["p0"]


# --- TC-N08: duplicate id -------------------------------------------------


def test_compile_manifest_duplicate_id_raises():
    text = (
        "## @preamble\nhello\n\n"
        "## a | sonnet | p1 | role | A\nowns: src/\ntask one\n\n"
        "## a | sonnet | p1 | role | A2\nowns: src/\ntask two\n"
    )
    with pytest.raises(ValidationError) as exc:
        model.compile_manifest(text, root="/work", prior=None, phase_overrides={}, now=NOW)
    assert exc.value.code == "duplicate_id"


# --- TC-N10: missing @preamble --------------------------------------------


def test_compile_manifest_missing_preamble_raises():
    text = "## a | sonnet | p1 | role | A\nowns: src/\ntask\n"
    with pytest.raises(ValidationError) as exc:
        model.compile_manifest(text, root="/work", prior=None, phase_overrides={}, now=NOW)
    assert exc.value.code == "bad_manifest"


def test_compile_manifest_missing_owns_line_raises():
    text = "## @preamble\nhi\n\n## a | sonnet | p1 | role | A\nno owns here\ntask\n"
    with pytest.raises(ValidationError) as exc:
        model.compile_manifest(text, root="/work", prior=None, phase_overrides={}, now=NOW)
    assert exc.value.code == "bad_manifest"


def test_compile_manifest_bad_agent_id_raises():
    text = "## @preamble\nhi\n\n## ../x | sonnet | p1 | role | A\nowns: src/\ntask\n"
    with pytest.raises(ValidationError) as exc:
        model.compile_manifest(text, root="/work", prior=None, phase_overrides={}, now=NOW)
    assert exc.value.code == "bad_id"
