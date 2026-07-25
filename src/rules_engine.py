"""Rules Engine - Deterministic lookup tables for complexity, team fit, compliance fit.

All assessments are rule-based. No LLM. No randomness. Same input → same output.
Tables correspond exactly to AC-4.4, AC-4.6, AC-4.7 in requirements.md.
"""

from src.models import Complexity, ContainerExperience, TeamFit


# --- AC-4.4: Operational Complexity Table ---
# Fixed per architecture. Does not depend on user requirements.

_COMPLEXITY_TABLE: dict[str, tuple[Complexity, str]] = {
    "A": (
        Complexity.LOW,
        "No servers to manage, auto-scaling built-in, no patching. "
        "Operational burden is minimal - monitoring and IAM configuration only.",
    ),
    "B": (
        Complexity.MEDIUM,
        "Container orchestration is managed by AWS, but requires task definitions, "
        "service configuration, ALB target group rules, and database connection management. "
        "Deployment pipelines need container image builds.",
    ),
    "C": (
        Complexity.HIGH,
        "Cluster upgrades, networking (VPC CNI), RBAC policies, Helm charts, "
        "ingress controller configuration, and node/pod scheduling. "
        "Requires dedicated platform engineering knowledge.",
    ),
}


# --- AC-4.6: Team Fit Matrix ---
# Rows: (experience, team_size_threshold) → per-architecture fit
# "any" size means the rule applies regardless of team size.

_TEAM_FIT_TABLE: dict[tuple[ContainerExperience, str], dict[str, TeamFit]] = {
    # experience=none, any team size
    (ContainerExperience.NONE, "any"): {
        "A": TeamFit.GOOD,
        "B": TeamFit.POOR,
        "C": TeamFit.POOR,
    },
    # experience=basic, small team (≤3)
    (ContainerExperience.BASIC, "small"): {
        "A": TeamFit.GOOD,
        "B": TeamFit.ACCEPTABLE,
        "C": TeamFit.POOR,
    },
    # experience=basic, large team (>3)
    (ContainerExperience.BASIC, "large"): {
        "A": TeamFit.GOOD,
        "B": TeamFit.GOOD,
        "C": TeamFit.POOR,
    },
    # experience=intermediate, small team (≤3)
    (ContainerExperience.INTERMEDIATE, "small"): {
        "A": TeamFit.GOOD,
        "B": TeamFit.GOOD,
        "C": TeamFit.ACCEPTABLE,
    },
    # experience=intermediate, large team (>3)
    (ContainerExperience.INTERMEDIATE, "large"): {
        "A": TeamFit.GOOD,
        "B": TeamFit.GOOD,
        "C": TeamFit.GOOD,
    },
    # experience=advanced, any team size
    (ContainerExperience.ADVANCED, "any"): {
        "A": TeamFit.GOOD,
        "B": TeamFit.GOOD,
        "C": TeamFit.GOOD,
    },
}

# Justification templates per (architecture, fit_result)
_TEAM_FIT_JUSTIFICATIONS: dict[str, dict[TeamFit, str]] = {
    "A": {
        TeamFit.GOOD: "Serverless requires no container expertise. Team can operate independently.",
    },
    "B": {
        TeamFit.GOOD: "Team has sufficient container experience and size to manage ECS Fargate effectively.",
        TeamFit.ACCEPTABLE: "Team can operate ECS Fargate with learning investment in container workflows.",
        TeamFit.POOR: "Significant skill gap - team lacks container experience needed for ECS operations.",
    },
    "C": {
        TeamFit.GOOD: "Team has advanced Kubernetes expertise and sufficient size for EKS operations.",
        TeamFit.ACCEPTABLE: "Team can operate EKS with significant learning investment in Kubernetes.",
        TeamFit.POOR: "Significant skill gap - Kubernetes requires expertise the team does not yet have.",
    },
}


# --- AC-4.7: Compliance Fit Rules ---

_COMPLIANCE_TABLE: dict[tuple[str, bool], tuple[TeamFit, str]] = {
    # (architecture_id, has_pii)
    ("A", True): (
        TeamFit.ACCEPTABLE,
        "DynamoDB encryption at rest is default, but fine-grained access audit trails "
        "require additional configuration (CloudTrail + DynamoDB Streams). "
        "Lambda execution roles provide function-level isolation.",
    ),
    ("A", False): (
        TeamFit.GOOD,
        "No PII handling required. Standard AWS security features are sufficient.",
    ),
    ("B", True): (
        TeamFit.GOOD,
        "Aurora encryption at rest by default, VPC isolation, IAM task roles for "
        "per-container access control, and mature audit logging via CloudTrail. "
        "Well-suited for PII workloads.",
    ),
    ("B", False): (
        TeamFit.GOOD,
        "No PII handling required. Standard AWS security features are sufficient.",
    ),
    ("C", True): (
        TeamFit.GOOD,
        "Full network policy control via Kubernetes NetworkPolicy, secrets management "
        "via AWS Secrets Manager, encryption at rest, pod security standards. "
        "Requires correct RBAC configuration but provides strongest isolation.",
    ),
    ("C", False): (
        TeamFit.GOOD,
        "No PII handling required. Standard AWS security features are sufficient.",
    ),
}


# --- Public API ---


def get_operational_complexity(architecture_id: str) -> tuple[Complexity, str]:
    """Get operational complexity for an architecture.

    Args:
        architecture_id: "A", "B", or "C"

    Returns:
        Tuple of (Complexity enum, justification string)

    Raises:
        KeyError: If architecture_id is not in the table.
    """
    if architecture_id not in _COMPLEXITY_TABLE:
        raise KeyError(
            f"Unknown architecture_id '{architecture_id}'. "
            f"Valid: {list(_COMPLEXITY_TABLE.keys())}"
        )
    return _COMPLEXITY_TABLE[architecture_id]


def get_team_fit(
    architecture_id: str,
    experience: ContainerExperience,
    team_size: int,
) -> tuple[TeamFit, str]:
    """Determine team fit using the lookup matrix.

    Args:
        architecture_id: "A", "B", or "C"
        experience: Team's container/Kubernetes experience level
        team_size: Number of developers

    Returns:
        Tuple of (TeamFit enum, justification string)
    """
    # Determine size bucket
    size_bucket = "small" if team_size <= 3 else "large"

    # Find the matching row — try (experience, size) first, then (experience, "any")
    key = (experience, size_bucket)
    if key not in _TEAM_FIT_TABLE:
        key = (experience, "any")

    if key not in _TEAM_FIT_TABLE:
        raise KeyError(
            f"No team fit rule for experience={experience.value}, "
            f"size_bucket={size_bucket}. Check _TEAM_FIT_TABLE."
        )

    row = _TEAM_FIT_TABLE[key]
    fit = row[architecture_id]

    # Get justification
    justification = _TEAM_FIT_JUSTIFICATIONS[architecture_id][fit]

    return fit, justification


def get_compliance_fit(architecture_id: str, has_pii: bool) -> tuple[TeamFit, str]:
    """Determine compliance fit based on PII presence.

    Args:
        architecture_id: "A", "B", or "C"
        has_pii: Whether the system handles PII/sensitive data

    Returns:
        Tuple of (TeamFit enum [Good/Acceptable/Poor], justification string)
    """
    key = (architecture_id, has_pii)
    if key not in _COMPLIANCE_TABLE:
        raise KeyError(
            f"No compliance rule for architecture={architecture_id}, "
            f"has_pii={has_pii}. Check _COMPLIANCE_TABLE."
        )
    return _COMPLIANCE_TABLE[key]
