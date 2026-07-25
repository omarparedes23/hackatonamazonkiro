"""Unit tests for rules_engine.py.

These tests are written against the specification tables in requirements.md
(AC-4.4 operational complexity, AC-4.6 team fit matrix, AC-4.7 compliance fit
rules) -- NOT against the current implementation. The goal is to catch
deviations from spec, not to lock in whatever the code currently returns.
"""

import pytest

from src.models import Complexity, ContainerExperience, TeamFit
from src.rules_engine import (
    get_compliance_fit,
    get_operational_complexity,
    get_team_fit,
)


# --- AC-4.4: Operational Complexity Table ---


class TestOperationalComplexity:
    """Spec (AC-4.4): A=Low, B=Medium, C=High. Fixed per architecture."""

    @pytest.mark.parametrize(
        "architecture_id,expected",
        [
            ("A", Complexity.LOW),
            ("B", Complexity.MEDIUM),
            ("C", Complexity.HIGH),
        ],
    )
    def test_complexity_matches_spec(self, architecture_id, expected):
        complexity, justification = get_operational_complexity(architecture_id)
        assert complexity == expected
        assert isinstance(justification, str)
        assert len(justification) > 0


# --- AC-4.6: Team Fit Matrix ---
#
# | experience   | size | A    | B          | C          |
# |--------------|------|------|------------|------------|
# | none         | any  | Good | Poor       | Poor       |
# | basic        | <=3  | Good | Acceptable | Poor       |
# | basic        | >3   | Good | Good       | Poor       |
# | intermediate | <=3  | Good | Good       | Acceptable |
# | intermediate | >3   | Good | Good       | Good       |
# | advanced     | any  | Good | Good       | Good       |


class TestTeamFitMatrix:
    """Spec (AC-4.6): exhaustive verification of all 18 (experience, size, architecture) cells."""

    # --- experience = none, any team size ---

    @pytest.mark.parametrize("team_size", [1, 10])
    def test_none_experience_any_size_option_a(self, team_size):
        fit, _ = get_team_fit("A", ContainerExperience.NONE, team_size)
        assert fit == TeamFit.GOOD

    @pytest.mark.parametrize("team_size", [1, 10])
    def test_none_experience_any_size_option_b(self, team_size):
        fit, _ = get_team_fit("B", ContainerExperience.NONE, team_size)
        assert fit == TeamFit.POOR

    @pytest.mark.parametrize("team_size", [1, 10])
    def test_none_experience_any_size_option_c(self, team_size):
        fit, _ = get_team_fit("C", ContainerExperience.NONE, team_size)
        assert fit == TeamFit.POOR

    # --- experience = basic, size <= 3 ---

    def test_basic_experience_small_team_option_a(self):
        fit, _ = get_team_fit("A", ContainerExperience.BASIC, 3)
        assert fit == TeamFit.GOOD

    def test_basic_experience_small_team_option_b(self):
        fit, _ = get_team_fit("B", ContainerExperience.BASIC, 3)
        assert fit == TeamFit.ACCEPTABLE

    def test_basic_experience_small_team_option_c(self):
        fit, _ = get_team_fit("C", ContainerExperience.BASIC, 3)
        assert fit == TeamFit.POOR

    # --- experience = basic, size > 3 ---

    def test_basic_experience_large_team_option_a(self):
        fit, _ = get_team_fit("A", ContainerExperience.BASIC, 4)
        assert fit == TeamFit.GOOD

    def test_basic_experience_large_team_option_b(self):
        fit, _ = get_team_fit("B", ContainerExperience.BASIC, 4)
        assert fit == TeamFit.GOOD

    def test_basic_experience_large_team_option_c(self):
        fit, _ = get_team_fit("C", ContainerExperience.BASIC, 4)
        assert fit == TeamFit.POOR

    # --- experience = intermediate, size <= 3 ---

    def test_intermediate_experience_small_team_option_a(self):
        fit, _ = get_team_fit("A", ContainerExperience.INTERMEDIATE, 3)
        assert fit == TeamFit.GOOD

    def test_intermediate_experience_small_team_option_b(self):
        fit, _ = get_team_fit("B", ContainerExperience.INTERMEDIATE, 3)
        assert fit == TeamFit.GOOD

    def test_intermediate_experience_small_team_option_c(self):
        fit, _ = get_team_fit("C", ContainerExperience.INTERMEDIATE, 3)
        assert fit == TeamFit.ACCEPTABLE

    # --- experience = intermediate, size > 3 ---

    def test_intermediate_experience_large_team_option_a(self):
        fit, _ = get_team_fit("A", ContainerExperience.INTERMEDIATE, 4)
        assert fit == TeamFit.GOOD

    def test_intermediate_experience_large_team_option_b(self):
        fit, _ = get_team_fit("B", ContainerExperience.INTERMEDIATE, 4)
        assert fit == TeamFit.GOOD

    def test_intermediate_experience_large_team_option_c(self):
        fit, _ = get_team_fit("C", ContainerExperience.INTERMEDIATE, 4)
        assert fit == TeamFit.GOOD

    # --- experience = advanced, any team size ---

    @pytest.mark.parametrize("team_size", [1, 10])
    def test_advanced_experience_any_size_option_a(self, team_size):
        fit, _ = get_team_fit("A", ContainerExperience.ADVANCED, team_size)
        assert fit == TeamFit.GOOD

    @pytest.mark.parametrize("team_size", [1, 10])
    def test_advanced_experience_any_size_option_b(self, team_size):
        fit, _ = get_team_fit("B", ContainerExperience.ADVANCED, team_size)
        assert fit == TeamFit.GOOD

    @pytest.mark.parametrize("team_size", [1, 10])
    def test_advanced_experience_any_size_option_c(self, team_size):
        fit, _ = get_team_fit("C", ContainerExperience.ADVANCED, team_size)
        assert fit == TeamFit.GOOD

    def test_justification_is_nonempty_string_for_every_cell(self):
        """Sanity check across the full matrix: every cell must produce a justification."""
        experiences = [
            ContainerExperience.NONE,
            ContainerExperience.BASIC,
            ContainerExperience.INTERMEDIATE,
            ContainerExperience.ADVANCED,
        ]
        for experience in experiences:
            for team_size in (3, 4):
                for architecture_id in ("A", "B", "C"):
                    _, justification = get_team_fit(architecture_id, experience, team_size)
                    assert isinstance(justification, str)
                    assert len(justification) > 0


# --- AC-4.7: Compliance Fit Rules ---
#
# (A, True)  = Acceptable
# (A, False) = Good
# (B, True)  = Good
# (B, False) = Good
# (C, True)  = Good
# (C, False) = Good


class TestComplianceFit:
    """Spec (AC-4.7): exhaustive verification of all 6 (architecture, has_pii) cells."""

    @pytest.mark.parametrize(
        "architecture_id,has_pii,expected",
        [
            ("A", True, TeamFit.ACCEPTABLE),
            ("A", False, TeamFit.GOOD),
            ("B", True, TeamFit.GOOD),
            ("B", False, TeamFit.GOOD),
            ("C", True, TeamFit.GOOD),
            ("C", False, TeamFit.GOOD),
        ],
    )
    def test_compliance_fit_matches_spec(self, architecture_id, has_pii, expected):
        fit, justification = get_compliance_fit(architecture_id, has_pii)
        assert fit == expected
        assert isinstance(justification, str)
        assert len(justification) > 0


# --- Error handling ---


class TestUnknownArchitectureRaises:
    def test_unknown_architecture_complexity_raises_keyerror(self):
        with pytest.raises(KeyError):
            get_operational_complexity("X")

    def test_unknown_architecture_compliance_raises_keyerror(self):
        with pytest.raises(KeyError):
            get_compliance_fit("X", True)
