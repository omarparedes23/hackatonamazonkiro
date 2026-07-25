"""Recommendation Engine - 7-step elimination algorithm for architecture selection.

Deterministic. No LLM. Same input → same output.
Implements the algorithm from design.md section "Recommendation logic".
"""

from src.models import Complexity, Recommendation, ScoredArchitecture, TeamFit

# Complexity ordering for comparison (lower is better)
_COMPLEXITY_ORDER = {Complexity.LOW: 0, Complexity.MEDIUM: 1, Complexity.HIGH: 2}


def recommend(
    scored_options: list[ScoredArchitecture],
    budget_monthly_usd: float,
    availability_target: float,
) -> Recommendation:
    """Determine the best architecture option using the 7-step elimination algorithm.

    Steps:
    1. Eliminate options where team_fit == "Poor"
    2. Filter by budget compliance (cost ≤ budget)
    3. Filter by availability compliance (availability ≥ target)
    4. Non-empty set → lowest complexity, tie-break lowest cost
    5. Empty availability set, non-empty budget set → highest availability, annotate gap
    6. Empty budget set → cheapest overall, annotate overflow
    7. All eliminated by team_fit → lowest complexity overall, annotate skill gap

    Args:
        scored_options: List of ScoredArchitecture (typically 3)
        budget_monthly_usd: User's monthly budget cap
        availability_target: User's availability target (e.g., 99.9)

    Returns:
        Recommendation with selected option ID, justification, and eliminated list.
    """
    if not scored_options:
        raise ValueError("Cannot recommend from an empty list of options")

    eliminated: list[tuple[str, str]] = []

    # Step 1: Eliminate options where team_fit == Poor
    team_viable = []
    for opt in scored_options:
        if opt.team_fit == TeamFit.POOR:
            eliminated.append((opt.id, f"Team fit is Poor: {opt.team_fit_justification}"))
        else:
            team_viable.append(opt)

    # Step 7: If ALL eliminated by team fit
    if not team_viable:
        chosen = _select_lowest_complexity(scored_options)
        return Recommendation(
            recommended_id=chosen.id,
            justification=(
                f"All options have Poor team fit for this team's experience level. "
                f"Recommending {chosen.name} (Option {chosen.id}) as it has the lowest "
                f"operational complexity ({chosen.complexity.value}), minimizing the skill gap risk. "
                f"IMPORTANT: significant investment in team training is required regardless of choice."
            ),
            eliminated=eliminated,
        )

    # Step 2: Filter by budget compliance
    budget_viable = [opt for opt in team_viable if opt.cost.total_monthly_usd <= budget_monthly_usd]
    for opt in team_viable:
        if opt.cost.total_monthly_usd > budget_monthly_usd:
            eliminated.append(
                (opt.id, f"Exceeds budget: ${opt.cost.total_monthly_usd}/mo > ${budget_monthly_usd}/mo cap")
            )

    # Step 6: If no option meets budget
    if not budget_viable:
        chosen = _select_cheapest(team_viable)
        return Recommendation(
            recommended_id=chosen.id,
            justification=(
                f"No option fits within the ${budget_monthly_usd}/mo budget. "
                f"Recommending {chosen.name} (Option {chosen.id}) as the cheapest viable option "
                f"at ${chosen.cost.total_monthly_usd}/mo. "
                f"Budget would need to increase by "
                f"${round(chosen.cost.total_monthly_usd - budget_monthly_usd, 2)} to accommodate this option."
            ),
            eliminated=eliminated,
        )

    # Step 3: Filter by availability compliance
    avail_viable = [opt for opt in budget_viable if opt.availability_pct >= availability_target]

    # Step 5: Budget-viable options exist but none meets availability target
    if not avail_viable:
        chosen = _select_highest_availability(budget_viable)
        return Recommendation(
            recommended_id=chosen.id,
            justification=(
                f"No option within budget achieves the {availability_target}% availability target. "
                f"Recommending {chosen.name} (Option {chosen.id}) as it has the highest composite "
                f"availability ({chosen.availability_pct}%) among budget-compliant options "
                f"(${chosen.cost.total_monthly_usd}/mo <= ${budget_monthly_usd}/mo). "
                f"Gap: {round(availability_target - chosen.availability_pct, 2)} percentage points below target."
            ),
            eliminated=eliminated,
        )

    # Step 4: Non-empty availability-filtered set → prefer lowest complexity, tie-break lowest cost
    chosen = _select_by_complexity_then_cost(avail_viable)

    # Build justification listing why this option won
    justification_parts = [
        f"Recommending {chosen.name} (Option {chosen.id}): ",
        f"within budget (${chosen.cost.total_monthly_usd}/mo <= ${budget_monthly_usd}/mo), ",
        f"meets availability target ({chosen.availability_pct}% >= {availability_target}%), ",
        f"lowest operational complexity among qualifying options ({chosen.complexity.value})",
    ]

    # Note if tie-break was by cost
    same_complexity = [
        opt for opt in avail_viable if opt.complexity == chosen.complexity and opt.id != chosen.id
    ]
    if same_complexity:
        justification_parts.append(
            f", and lowest cost among options with same complexity"
        )

    justification_parts.append(".")

    return Recommendation(
        recommended_id=chosen.id,
        justification="".join(justification_parts),
        eliminated=eliminated,
    )


# --- Selection helpers ---


def _select_lowest_complexity(options: list[ScoredArchitecture]) -> ScoredArchitecture:
    """Select option with lowest complexity. Tie-break: lowest cost."""
    return min(
        options,
        key=lambda opt: (_COMPLEXITY_ORDER[opt.complexity], opt.cost.total_monthly_usd),
    )


def _select_cheapest(options: list[ScoredArchitecture]) -> ScoredArchitecture:
    """Select cheapest option. Tie-break: lowest complexity."""
    return min(
        options,
        key=lambda opt: (opt.cost.total_monthly_usd, _COMPLEXITY_ORDER[opt.complexity]),
    )


def _select_highest_availability(options: list[ScoredArchitecture]) -> ScoredArchitecture:
    """Select option with highest availability. Tie-break: lowest cost."""
    return max(
        options,
        key=lambda opt: (opt.availability_pct, -opt.cost.total_monthly_usd),
    )


def _select_by_complexity_then_cost(options: list[ScoredArchitecture]) -> ScoredArchitecture:
    """Select by lowest complexity, then lowest cost as tie-breaker."""
    return min(
        options,
        key=lambda opt: (_COMPLEXITY_ORDER[opt.complexity], opt.cost.total_monthly_usd),
    )
