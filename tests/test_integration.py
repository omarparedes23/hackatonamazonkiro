"""Integration tests for the Architecture Intelligence Agent.

Tests the full pipeline end-to-end in JSON mode (no network required).
Tests marked @pytest.mark.integration require Bedrock access.
"""

import json
from pathlib import Path

import pytest

from src.adr_generator import generate_adr, render_adr, update_adr_status
from src.evaluator import evaluate
from src.extractor import (
    apply_overrides,
    detect_input_type,
    parse_json_input,
)
from src.handoff_generator import generate_handoff
from src.models import ContainerExperience, ProjectRequirements
from src.scorer import score

FIXTURES_DIR = Path(__file__).parent / "fixtures"


# --- Fixtures ---


@pytest.fixture
def sample_requirements() -> ProjectRequirements:
    return ProjectRequirements(
        original_input="necesito una API de pagos con alta disponibilidad, presupuesto ajustado",
        traffic_rps_month=1_000_000,
        availability_target=99.9,
        budget_monthly_usd=500.0,
        has_pii=True,
        team_size=3,
        container_experience=ContainerExperience.BASIC,
        inferred_fields=[],
    )


@pytest.fixture
def sample_json_input() -> str:
    path = FIXTURES_DIR / "sample_input.json"
    return path.read_text(encoding="utf-8")


# --- Input Detection ---


class TestInputDetection:
    def test_complete_json_detected(self, sample_json_input):
        assert detect_input_type(sample_json_input) == "complete_json"

    def test_natural_language_detected(self):
        assert detect_input_type("I need a payments API") == "natural_language"

    def test_partial_json_detected_as_nl(self):
        partial = '{"budget_monthly_usd": 300}'
        assert detect_input_type(partial) == "natural_language"

    def test_invalid_json_detected_as_nl(self):
        assert detect_input_type("not json at all {") == "natural_language"


# --- JSON Parsing ---


class TestJsonParsing:
    def test_parse_complete_json(self, sample_json_input):
        req = parse_json_input(sample_json_input)
        assert req.traffic_rps_month == 1_000_000
        assert req.availability_target == 99.9
        assert req.budget_monthly_usd == 500.0
        assert req.has_pii is True
        assert req.team_size == 3
        assert req.container_experience == ContainerExperience.BASIC
        assert req.inferred_fields == []

    def test_parse_invalid_json_raises(self):
        with pytest.raises(ValueError, match="Invalid JSON"):
            parse_json_input("not json")

    def test_parse_incomplete_json_raises(self):
        with pytest.raises(ValueError, match="missing required fields"):
            parse_json_input('{"budget_monthly_usd": 300}')


# --- Overrides ---


class TestOverrides:
    def test_override_replaces_value(self, sample_requirements):
        updated = apply_overrides(sample_requirements, {"budget_monthly_usd": 200})
        assert updated.budget_monthly_usd == 200.0
        assert updated.traffic_rps_month == 1_000_000  # unchanged

    def test_override_removes_from_inferred(self):
        req = ProjectRequirements(
            original_input="test",
            traffic_rps_month=100_000,
            availability_target=99.9,
            budget_monthly_usd=500.0,
            has_pii=True,
            team_size=3,
            container_experience=ContainerExperience.NONE,
            inferred_fields=["budget_monthly_usd", "team_size"],
        )
        updated = apply_overrides(req, {"budget_monthly_usd": 300})
        assert "budget_monthly_usd" not in updated.inferred_fields
        assert "team_size" in updated.inferred_fields


# --- Full Pipeline (JSON mode, no network) ---


class TestFullPipelineJson:
    def test_end_to_end_produces_adr_and_handoff(self, sample_json_input):
        """Full pipeline: JSON input -> ADR + handoff."""
        # Extract
        req = parse_json_input(sample_json_input)

        # Evaluate
        instantiated = evaluate(req)
        assert len(instantiated) == 3

        # Score
        scored_options, recommendation = score(instantiated, req)
        assert len(scored_options) == 3
        assert recommendation.recommended_id in ("A", "B", "C")

        # Generate ADR
        adr = generate_adr(req, scored_options, recommendation)
        adr_md = render_adr(adr)

        # Verify ADR structure
        assert adr.status == "Proposed"
        assert "## Status" in adr_md
        assert "## Context" in adr_md
        assert "## Decision" in adr_md
        assert "## Consequences" in adr_md
        assert "Option A" in adr_md
        assert "Option B" in adr_md
        assert "Option C" in adr_md

        # Generate handoff
        confirmed = next(o for o in scored_options if o.id == recommendation.recommended_id)
        handoff_md = generate_handoff(confirmed, req)

        # Verify handoff structure
        assert "THE SYSTEM SHALL" in handoff_md
        assert "us-east-1" in handoff_md
        assert handoff_md.count("THE SYSTEM SHALL") >= 10

    def test_deterministic_same_input_same_output(self, sample_json_input):
        """Same JSON input produces identical output across runs."""
        req1 = parse_json_input(sample_json_input)
        req2 = parse_json_input(sample_json_input)

        inst1 = evaluate(req1)
        inst2 = evaluate(req2)

        scored1, rec1 = score(inst1, req1)
        scored2, rec2 = score(inst2, req2)

        assert rec1.recommended_id == rec2.recommended_id
        assert rec1.justification == rec2.justification
        for s1, s2 in zip(scored1, scored2):
            assert s1.cost.total_monthly_usd == s2.cost.total_monthly_usd
            assert s1.availability_pct == s2.availability_pct

    def test_high_traffic_recommends_containers(self):
        """With very high traffic, containers become cheaper than serverless."""
        high_traffic_json = json.dumps({
            "traffic_rps_month": 500_000_000,
            "availability_target": 99.9,
            "budget_monthly_usd": 5000,
            "has_pii": False,
            "team_size": 8,
            "container_experience": "intermediate",
        })
        req = parse_json_input(high_traffic_json)
        instantiated = evaluate(req)
        scored, rec = score(instantiated, req)

        # At 500M requests/month, Lambda costs explode - containers should win
        lambda_cost = next(s for s in scored if s.id == "A").cost.total_monthly_usd
        fargate_cost = next(s for s in scored if s.id == "B").cost.total_monthly_usd
        assert fargate_cost < lambda_cost, "Fargate should be cheaper at high traffic"


# --- Abort Flow ---


class TestAbortFlow:
    def test_abort_saves_rejected_adr(self, sample_json_input):
        """When user aborts, ADR is saved with Rejected status."""
        req = parse_json_input(sample_json_input)
        instantiated = evaluate(req)
        scored, rec = score(instantiated, req)
        adr = generate_adr(req, scored, rec)

        # Simulate abort
        adr_rejected = update_adr_status(adr, "Rejected")
        adr_md = render_adr(adr_rejected)

        assert "Rejected" in adr_md
        assert "## Decision" in adr_md  # Decision section still present


# --- User Override Flow ---


class TestOverrideFlow:
    def test_user_selects_different_option(self, sample_json_input):
        """When user picks a different option, ADR reflects the override."""
        req = parse_json_input(sample_json_input)
        instantiated = evaluate(req)
        scored, rec = score(instantiated, req)
        adr = generate_adr(req, scored, rec)

        # User selects B instead of recommended A
        adr_overridden = update_adr_status(
            adr, "Accepted",
            user_override_note="User selected Option B instead of recommended Option A."
        )
        adr_md = render_adr(adr_overridden)

        assert "Accepted" in adr_md
        assert "User override" in adr_md

        # Handoff should work for any valid option
        option_b = next(o for o in scored if o.id == "B")
        handoff_md = generate_handoff(option_b, req)
        assert "ECS Fargate" in handoff_md or "Fargate" in handoff_md
        assert "THE SYSTEM SHALL" in handoff_md
