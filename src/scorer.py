"""Phase 3: Scorer - Orchestrates cost, availability, rules, and recommendation.

Takes instantiated architectures and requirements, runs all scoring dimensions,
and returns scored options with a recommendation.
"""

from pathlib import Path

from src.availability_calculator import calculate_availability, load_slas
from src.cost_calculator import calculate_cost, load_pricing
from src.models import (
    InstantiatedArchitecture,
    ProjectRequirements,
    Recommendation,
    ScoredArchitecture,
)
from src.recommendation_engine import recommend
from src.rules_engine import get_compliance_fit, get_operational_complexity, get_team_fit


def score(
    instantiated_architectures: list[InstantiatedArchitecture],
    requirements: ProjectRequirements,
    pricing_path: Path | None = None,
    sla_path: Path | None = None,
) -> tuple[list[ScoredArchitecture], Recommendation]:
    """Score all architecture options and produce a recommendation.

    Orchestrates:
    - cost_calculator: monthly cost breakdown per option
    - availability_calculator: composite SLA per option
    - rules_engine: complexity, team fit, compliance fit per option
    - recommendation_engine: 7-step elimination to select best option

    Args:
        instantiated_architectures: Output from evaluator.evaluate()
        requirements: User's project requirements
        pricing_path: Optional path to pricing.yaml (for testing)
        sla_path: Optional path to sla.yaml (for testing)

    Returns:
        Tuple of (list of ScoredArchitecture, Recommendation)
    """
    # Load static data
    pricing = load_pricing(pricing_path)
    sla_data = load_slas(sla_path)

    scored_options: list[ScoredArchitecture] = []

    for arch in instantiated_architectures:
        # Cost
        cost = calculate_cost(arch.id, arch.sizing, pricing)

        # Availability
        service_keys = list(arch.sizing.services.keys())
        availability_pct = calculate_availability(service_keys, sla_data)

        # Rules
        complexity, complexity_justification = get_operational_complexity(arch.id)
        team_fit, team_fit_justification = get_team_fit(
            arch.id, requirements.container_experience, requirements.team_size
        )
        compliance_fit, compliance_fit_justification = get_compliance_fit(
            arch.id, requirements.has_pii
        )

        scored = ScoredArchitecture(
            id=arch.id,
            name=arch.name,
            description=arch.description,
            services=arch.services,
            sizing=arch.sizing,
            cost=cost,
            complexity=complexity,
            complexity_justification=complexity_justification,
            availability_pct=availability_pct,
            team_fit=team_fit,
            team_fit_justification=team_fit_justification,
            compliance_fit=compliance_fit,
            compliance_fit_justification=compliance_fit_justification,
        )
        scored_options.append(scored)

    # Recommendation
    recommendation = recommend(
        scored_options,
        budget_monthly_usd=requirements.budget_monthly_usd,
        availability_target=requirements.availability_target,
    )

    return scored_options, recommendation
