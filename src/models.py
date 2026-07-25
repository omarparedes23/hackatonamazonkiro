"""Core data models for the Architecture Intelligence Agent.

All data structures used across the pipeline are defined here as dataclasses and enums.
No business logic — just typed containers.
"""

from dataclasses import dataclass, field
from enum import Enum


# --- Enums ---


class ContainerExperience(Enum):
    """Team's experience level with Docker/Kubernetes."""

    NONE = "none"
    BASIC = "basic"
    INTERMEDIATE = "intermediate"
    ADVANCED = "advanced"


class TeamFit(Enum):
    """How well an architecture fits the team's capabilities."""

    GOOD = "Good"
    ACCEPTABLE = "Acceptable"
    POOR = "Poor"


class Complexity(Enum):
    """Operational complexity of an architecture."""

    LOW = "Low"
    MEDIUM = "Medium"
    HIGH = "High"


# --- Input/Extraction ---


@dataclass
class ProjectRequirements:
    """Structured requirements extracted/inferred from user input.

    Fields are populated by the extractor (Phase 1) via LLM or JSON parsing.
    """

    original_input: str
    traffic_rps_month: int  # requests per month
    availability_target: float  # e.g., 99.9
    budget_monthly_usd: float  # monthly budget cap in USD
    has_pii: bool  # PII/sensitive data present
    team_size: int  # number of developers
    container_experience: ContainerExperience
    inferred_fields: list[str] = field(default_factory=list)  # field names that used defaults


# --- Evaluation/Sizing ---


@dataclass
class ResourceSizing:
    """Concrete resource configuration for one architecture option.

    The `services` dict maps service names to their sizing parameters.
    Example: {"lambda": {"memory_mb": 512, "concurrency": 100, "avg_duration_ms": 200}}
    """

    services: dict[str, dict]


@dataclass
class InstantiatedArchitecture:
    """An architecture option with concrete sizing for the user's requirements."""

    id: str  # "A", "B", "C"
    name: str  # "Serverless", "Managed Containers", "Enterprise Kubernetes"
    description: str  # brief description of the pattern
    services: list[str]  # component list, e.g. ["API Gateway", "Lambda", "DynamoDB"]
    sizing: ResourceSizing


# --- Scoring ---


@dataclass
class CostBreakdown:
    """Per-service cost breakdown with total and notes."""

    items: dict[str, float]  # e.g., {"Lambda": 45.20, "DynamoDB": 12.50}
    total_monthly_usd: float
    model_notes: list[str] = field(default_factory=list)  # simplification disclaimers


@dataclass
class ScoredArchitecture:
    """Complete evaluation of one architecture option across all dimensions."""

    id: str  # "A", "B", "C"
    name: str
    description: str
    services: list[str]
    sizing: ResourceSizing
    cost: CostBreakdown
    complexity: Complexity
    complexity_justification: str
    availability_pct: float
    team_fit: TeamFit
    team_fit_justification: str
    compliance_fit: TeamFit
    compliance_fit_justification: str


# --- Recommendation ---


@dataclass
class Recommendation:
    """The agent's architecture recommendation with reasoning."""

    recommended_id: str  # "A", "B", or "C"
    justification: str  # human-readable explanation
    eliminated: list[tuple[str, str]] = field(default_factory=list)  # [(id, reason), ...]


# --- ADR ---


@dataclass
class ADRDocument:
    """Complete Architecture Decision Record ready for markdown rendering."""

    title: str
    status: str  # "Proposed" | "Accepted" | "Rejected"
    context_original_requirement: str
    context_extracted_fields: ProjectRequirements
    context_assumptions: list[tuple[str, str]]  # [(field_name, rationale)]
    options: list[ScoredArchitecture]
    decision: Recommendation
    consequences_positive: list[str]
    consequences_negative: list[str]
    consequences_risks: list[str]


# --- Defaults ---

# Conservative defaults applied when fields are missing from user input (AC-1.2)
DEFAULTS = {
    "traffic_rps_month": 100_000,
    "availability_target": 99.9,
    "budget_monthly_usd": 500.0,
    "has_pii": True,
    "team_size": 3,
    "container_experience": ContainerExperience.NONE,
}
