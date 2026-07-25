"""Unit tests for recommendation_engine.py.

Covers the 4 real return paths of recommend():
1. Normal path -- filters pass, select by lowest complexity (with cost tie-break)
2. Availability gap -- no option meets availability target, select highest availability within budget
3. Budget overflow -- no option meets budget, select cheapest among team-viable options
4. Universal team-fit failure -- all options Poor, select lowest complexity overall

Plus: empty input raises ValueError, and `eliminated` list correctness in each case.
"""

import pytest

from src.models import Complexity, CostBreakdown, ResourceSizing, ScoredArchitecture, TeamFit
from src.recommendation_engine import recommend


def make_option(
    id: str,
    name: str,
    cost: float,
    complexity: Complexity,
    availability_pct: float,
    team_fit: TeamFit,
    team_fit_justification: str = "dummy team fit justification",
) -> ScoredArchitecture:
    """Build a ScoredArchitecture fixture with dummy values for fields irrelevant to recommend()."""
    return ScoredArchitecture(
        id=id,
        name=name,
        description="dummy description",
        services=["dummy-service"],
        sizing=ResourceSizing(services={}),
        cost=CostBreakdown(items={}, total_monthly_usd=cost, model_notes=[]),
        complexity=complexity,
        complexity_justification="dummy complexity justification",
        availability_pct=availability_pct,
        team_fit=team_fit,
        team_fit_justification=team_fit_justification,
        compliance_fit=TeamFit.GOOD,
        compliance_fit_justification="dummy compliance justification",
    )


# --- Path 1: Normal path (filters pass, select by complexity, tie-break by cost) ---


class TestNormalPath:
    def test_lowest_complexity_wins_among_qualifying_options(self):
        """A (Low) and B (Medium) both pass all filters; A should win on complexity."""
        options = [
            make_option("A", "Serverless", cost=50, complexity=Complexity.LOW,
                        availability_pct=99.9, team_fit=TeamFit.GOOD),
            make_option("B", "Containers", cost=200, complexity=Complexity.MEDIUM,
                        availability_pct=99.95, team_fit=TeamFit.GOOD),
            make_option("C", "Kubernetes", cost=600, complexity=Complexity.HIGH,
                        availability_pct=99.92, team_fit=TeamFit.GOOD),
        ]
        rec = recommend(options, budget_monthly_usd=1000, availability_target=99.9)

        assert rec.recommended_id == "A"
        assert "lowest operational complexity" in rec.justification
        assert rec.eliminated == []  # nothing eliminated: all pass all filters

    def test_tie_break_by_lowest_cost_when_complexity_equal(self):
        """A and B both Low complexity, both pass filters; cheaper one (A) should win."""
        options = [
            make_option("A", "Serverless", cost=50, complexity=Complexity.LOW,
                        availability_pct=99.9, team_fit=TeamFit.GOOD),
            make_option("B", "Containers", cost=100, complexity=Complexity.LOW,
                        availability_pct=99.9, team_fit=TeamFit.GOOD),
            make_option("C", "Kubernetes", cost=600, complexity=Complexity.HIGH,
                        availability_pct=99.9, team_fit=TeamFit.GOOD),
        ]
        rec = recommend(options, budget_monthly_usd=1000, availability_target=99.9)

        assert rec.recommended_id == "A"
        assert "lowest cost among options with same complexity" in rec.justification

    def test_option_failing_team_fit_is_eliminated_with_reason(self):
        """C has Poor team fit; it must appear in eliminated with a reason referencing team fit."""
        options = [
            make_option("A", "Serverless", cost=50, complexity=Complexity.LOW,
                        availability_pct=99.9, team_fit=TeamFit.GOOD),
            make_option("B", "Containers", cost=200, complexity=Complexity.MEDIUM,
                        availability_pct=99.9, team_fit=TeamFit.GOOD),
            make_option("C", "Kubernetes", cost=600, complexity=Complexity.HIGH,
                        availability_pct=99.9, team_fit=TeamFit.POOR,
                        team_fit_justification="lacks Kubernetes expertise"),
        ]
        rec = recommend(options, budget_monthly_usd=1000, availability_target=99.9)

        assert rec.recommended_id == "A"
        assert len(rec.eliminated) == 1
        eliminated_id, reason = rec.eliminated[0]
        assert eliminated_id == "C"
        assert "Team fit is Poor" in reason
        assert "lacks Kubernetes expertise" in reason

    def test_option_exceeding_budget_is_eliminated_with_reason(self):
        """C exceeds budget; it must appear in eliminated with a reason referencing budget."""
        options = [
            make_option("A", "Serverless", cost=50, complexity=Complexity.LOW,
                        availability_pct=99.9, team_fit=TeamFit.GOOD),
            make_option("B", "Containers", cost=200, complexity=Complexity.MEDIUM,
                        availability_pct=99.9, team_fit=TeamFit.GOOD),
            make_option("C", "Kubernetes", cost=600, complexity=Complexity.HIGH,
                        availability_pct=99.9, team_fit=TeamFit.GOOD),
        ]
        rec = recommend(options, budget_monthly_usd=300, availability_target=99.9)

        assert rec.recommended_id == "A"
        assert len(rec.eliminated) == 1
        eliminated_id, reason = rec.eliminated[0]
        assert eliminated_id == "C"
        assert "Exceeds budget" in reason
        assert "$600" in reason
        assert "$300" in reason


# --- Path 2: Availability gap (no option meets target, but some meet budget) ---


class TestAvailabilityGapPath:
    def test_highest_availability_wins_among_budget_compliant_options(self):
        """All 3 pass team fit and budget, but none meets the 99.999% target.
        B has highest availability among budget-compliant options -> B should win.
        """
        options = [
            make_option("A", "Serverless", cost=50, complexity=Complexity.LOW,
                        availability_pct=99.9, team_fit=TeamFit.GOOD),
            make_option("B", "Containers", cost=200, complexity=Complexity.MEDIUM,
                        availability_pct=99.97, team_fit=TeamFit.GOOD),
            make_option("C", "Kubernetes", cost=600, complexity=Complexity.HIGH,
                        availability_pct=99.92, team_fit=TeamFit.GOOD),
        ]
        rec = recommend(options, budget_monthly_usd=1000, availability_target=99.999)

        assert rec.recommended_id == "B"

    def test_justification_mentions_availability_gap_in_percentage_points(self):
        options = [
            make_option("A", "Serverless", cost=50, complexity=Complexity.LOW,
                        availability_pct=99.9, team_fit=TeamFit.GOOD),
            make_option("B", "Containers", cost=200, complexity=Complexity.MEDIUM,
                        availability_pct=99.97, team_fit=TeamFit.GOOD),
        ]
        rec = recommend(options, budget_monthly_usd=1000, availability_target=99.999)

        assert "availability target" in rec.justification
        assert "Gap:" in rec.justification
        assert "percentage points" in rec.justification
        # Gap should be the numeric difference: 99.999 - 99.97 = 0.03 (rounded)
        assert "0.03" in rec.justification

    def test_option_out_of_budget_still_eliminated_even_in_availability_gap_path(self):
        """C is out of budget; even though the availability-gap path is triggered by A/B,
        C must still show up in eliminated for exceeding budget.
        """
        options = [
            make_option("A", "Serverless", cost=50, complexity=Complexity.LOW,
                        availability_pct=99.9, team_fit=TeamFit.GOOD),
            make_option("B", "Containers", cost=200, complexity=Complexity.MEDIUM,
                        availability_pct=99.97, team_fit=TeamFit.GOOD),
            make_option("C", "Kubernetes", cost=600, complexity=Complexity.HIGH,
                        availability_pct=99.92, team_fit=TeamFit.GOOD),
        ]
        rec = recommend(options, budget_monthly_usd=300, availability_target=99.999)

        eliminated_ids = [eid for eid, _ in rec.eliminated]
        assert "C" in eliminated_ids


# --- Path 3: Budget overflow (no option meets budget) ---


class TestBudgetOverflowPath:
    def test_cheapest_among_team_viable_options_wins(self):
        """All 3 exceed budget; A (cheapest) should win among team-viable options."""
        options = [
            make_option("A", "Serverless", cost=800, complexity=Complexity.LOW,
                        availability_pct=99.9, team_fit=TeamFit.GOOD),
            make_option("B", "Containers", cost=900, complexity=Complexity.MEDIUM,
                        availability_pct=99.9, team_fit=TeamFit.GOOD),
            make_option("C", "Kubernetes", cost=1000, complexity=Complexity.HIGH,
                        availability_pct=99.9, team_fit=TeamFit.GOOD),
        ]
        rec = recommend(options, budget_monthly_usd=100, availability_target=99.9)

        assert rec.recommended_id == "A"

    def test_justification_mentions_budget_increase_amount(self):
        options = [
            make_option("A", "Serverless", cost=800, complexity=Complexity.LOW,
                        availability_pct=99.9, team_fit=TeamFit.GOOD),
            make_option("B", "Containers", cost=900, complexity=Complexity.MEDIUM,
                        availability_pct=99.9, team_fit=TeamFit.GOOD),
        ]
        rec = recommend(options, budget_monthly_usd=100, availability_target=99.9)

        assert "budget" in rec.justification.lower()
        assert "increase by" in rec.justification
        # 800 - 100 = 700
        assert "$700" in rec.justification

    def test_team_fit_poor_option_excluded_from_budget_overflow_selection(self):
        """C is cheapest overall but has Poor team fit -- must not be selected,
        and must appear in eliminated for team fit, not considered in the cheapest-among-viable pool.
        """
        options = [
            make_option("A", "Serverless", cost=800, complexity=Complexity.LOW,
                        availability_pct=99.9, team_fit=TeamFit.GOOD),
            make_option("B", "Containers", cost=900, complexity=Complexity.MEDIUM,
                        availability_pct=99.9, team_fit=TeamFit.GOOD),
            make_option("C", "Kubernetes", cost=50, complexity=Complexity.HIGH,
                        availability_pct=99.9, team_fit=TeamFit.POOR),
        ]
        rec = recommend(options, budget_monthly_usd=100, availability_target=99.9)

        # Even though C is cheapest overall, it's Poor team fit -> excluded before budget filtering
        assert rec.recommended_id == "A"
        eliminated_ids = [eid for eid, _ in rec.eliminated]
        assert "C" in eliminated_ids


# --- Path 4: Universal team-fit failure (all options Poor) ---


class TestUniversalTeamFitFailurePath:
    def test_lowest_complexity_wins_among_all_original_options(self):
        """All 3 have Poor team fit; A (Low complexity) should win among ALL original options,
        regardless of budget/availability.
        """
        options = [
            make_option("A", "Serverless", cost=50, complexity=Complexity.LOW,
                        availability_pct=99.9, team_fit=TeamFit.POOR),
            make_option("B", "Containers", cost=200, complexity=Complexity.MEDIUM,
                        availability_pct=99.9, team_fit=TeamFit.POOR),
            make_option("C", "Kubernetes", cost=600, complexity=Complexity.HIGH,
                        availability_pct=99.9, team_fit=TeamFit.POOR),
        ]
        rec = recommend(options, budget_monthly_usd=1000, availability_target=99.9)

        assert rec.recommended_id == "A"

    def test_justification_mentions_skill_gap_risk(self):
        options = [
            make_option("A", "Serverless", cost=50, complexity=Complexity.LOW,
                        availability_pct=99.9, team_fit=TeamFit.POOR),
            make_option("B", "Containers", cost=200, complexity=Complexity.MEDIUM,
                        availability_pct=99.9, team_fit=TeamFit.POOR),
        ]
        rec = recommend(options, budget_monthly_usd=1000, availability_target=99.9)

        assert "Poor team fit" in rec.justification
        assert "skill gap" in rec.justification.lower()
        assert "training" in rec.justification.lower()

    def test_all_options_appear_in_eliminated(self):
        """When all options fail team fit, every one of them must appear in eliminated."""
        options = [
            make_option("A", "Serverless", cost=50, complexity=Complexity.LOW,
                        availability_pct=99.9, team_fit=TeamFit.POOR,
                        team_fit_justification="reason A"),
            make_option("B", "Containers", cost=200, complexity=Complexity.MEDIUM,
                        availability_pct=99.9, team_fit=TeamFit.POOR,
                        team_fit_justification="reason B"),
            make_option("C", "Kubernetes", cost=600, complexity=Complexity.HIGH,
                        availability_pct=99.9, team_fit=TeamFit.POOR,
                        team_fit_justification="reason C"),
        ]
        rec = recommend(options, budget_monthly_usd=1000, availability_target=99.9)

        eliminated_ids = {eid for eid, _ in rec.eliminated}
        assert eliminated_ids == {"A", "B", "C"}
        for eid, reason in rec.eliminated:
            assert "Team fit is Poor" in reason


# --- Edge cases ---


class TestEmptyOptionsRaises:
    def test_empty_list_raises_valueerror(self):
        with pytest.raises(ValueError):
            recommend([], budget_monthly_usd=500, availability_target=99.9)
