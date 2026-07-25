"""Phase 2: Architecture Evaluator - Instantiates catalog architectures with concrete sizing.

Takes ProjectRequirements and the catalog, runs each architecture's sizing formula,
and returns a list of InstantiatedArchitecture ready for scoring.
"""

from data.catalog import CATALOG, ArchitectureTemplate
from src.models import InstantiatedArchitecture, ProjectRequirements


def evaluate(
    requirements: ProjectRequirements,
    catalog: list[ArchitectureTemplate] | None = None,
) -> list[InstantiatedArchitecture]:
    """Instantiate all architecture options with concrete sizing for the user's requirements.

    Args:
        requirements: Extracted/inferred project requirements
        catalog: Architecture catalog to evaluate. Defaults to the global CATALOG.

    Returns:
        List of InstantiatedArchitecture with sizing populated.
    """
    if catalog is None:
        catalog = CATALOG

    results: list[InstantiatedArchitecture] = []

    for template in catalog:
        sizing = template.sizing_formula(requirements)

        instantiated = InstantiatedArchitecture(
            id=template.id,
            name=template.name,
            description=template.description,
            services=template.services,
            sizing=sizing,
        )
        results.append(instantiated)

    return results
