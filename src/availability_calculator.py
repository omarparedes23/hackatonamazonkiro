"""Availability Calculator - Computes composite SLA from individual service SLAs.

Composite availability = product of individual SLA percentages for services
in the critical request path. No network calls. Deterministic.
"""

from pathlib import Path

import yaml

# Default path to SLA data
_DEFAULT_SLA_PATH = Path(__file__).parent.parent / "data" / "sla.yaml"

# Mapping from sizing service keys to SLA service keys
_SERVICE_KEY_TO_SLA_KEY: dict[str, str] = {
    "api_gateway_rest": "api_gateway",
    "lambda": "lambda",
    "dynamodb": "dynamodb",
    "alb": "alb",
    "ecs_fargate": "ecs_fargate",
    "aurora_serverless_v2": "aurora",
    "eks": "eks",
    "rds_aurora": "rds_aurora",
}


def load_slas(path: Path | None = None) -> dict[str, float]:
    """Load SLA data from YAML file.

    Args:
        path: Path to sla.yaml. Defaults to data/sla.yaml in project root.

    Returns:
        Dict mapping service key to SLA percentage (e.g., {"api_gateway": 99.95}).
    """
    sla_path = path or _DEFAULT_SLA_PATH
    with open(sla_path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    if "services" not in data:
        raise ValueError(f"sla.yaml at {sla_path} missing 'services' key")

    # Extract just the sla_percent values into a flat dict
    result: dict[str, float] = {}
    for key, value in data["services"].items():
        if isinstance(value, dict):
            result[key] = value["sla_percent"]
        else:
            # Fallback if value is directly a number
            result[key] = float(value)

    return result


def calculate_availability(service_keys: list[str], sla_data: dict[str, float]) -> float:
    """Calculate composite availability for a set of services in the request path.

    The composite SLA is the product of individual SLAs:
    e.g., 99.95% × 99.95% × 99.99% = 99.89%

    Args:
        service_keys: List of sizing service keys (e.g., ["api_gateway_rest", "lambda", "dynamodb"])
        sla_data: Dict from load_slas()

    Returns:
        Composite availability percentage (e.g., 99.89)

    Raises:
        ValueError: If a service key has no SLA mapping.
    """
    if not service_keys:
        raise ValueError("Cannot calculate availability for empty service list")

    composite = 1.0

    for service_key in service_keys:
        sla_key = _SERVICE_KEY_TO_SLA_KEY.get(service_key)
        if sla_key is None:
            raise ValueError(
                f"No SLA mapping for service '{service_key}'. "
                f"Known mappings: {list(_SERVICE_KEY_TO_SLA_KEY.keys())}"
            )

        if sla_key not in sla_data:
            raise ValueError(
                f"Service '{sla_key}' not found in SLA data. "
                f"Available: {list(sla_data.keys())}"
            )

        # Convert percentage to fraction, multiply, then convert back
        sla_fraction = sla_data[sla_key] / 100.0
        composite *= sla_fraction

    # Convert back to percentage and round to 2 decimal places
    return round(composite * 100, 2)
