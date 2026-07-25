"""Cost Calculator - Computes monthly cost breakdown from sizing and static pricing data.

Loads pricing.yaml once, then applies per-service formulas to compute a CostBreakdown
for each architecture option. No network calls. Same input → same output.
"""

from pathlib import Path

import yaml

from src.models import CostBreakdown, ResourceSizing

# Default path to pricing data (relative to project root)
_DEFAULT_PRICING_PATH = Path(__file__).parent.parent / "data" / "pricing.yaml"


def load_pricing(path: Path | None = None) -> dict:
    """Load static pricing data from YAML file.

    Args:
        path: Path to pricing.yaml. Defaults to data/pricing.yaml in project root.

    Returns:
        Parsed pricing dict with 'meta' and 'services' keys.
    """
    pricing_path = path or _DEFAULT_PRICING_PATH
    with open(pricing_path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    if "services" not in data:
        raise ValueError(f"pricing.yaml at {pricing_path} missing 'services' key")

    return data


def calculate_cost(architecture_id: str, sizing: ResourceSizing, pricing: dict) -> CostBreakdown:
    """Calculate monthly cost for an architecture option.

    Args:
        architecture_id: "A", "B", or "C"
        sizing: ResourceSizing with per-service parameters
        pricing: Loaded pricing dict from load_pricing()

    Returns:
        CostBreakdown with per-service costs, total, and model notes.
    """
    services = pricing["services"]
    items: dict[str, float] = {}
    notes: list[str] = []

    for service_key, params in sizing.services.items():
        if service_key == "api_gateway_rest":
            cost = _cost_api_gateway(params, services["api_gateway_rest"])
            items["API Gateway"] = cost

        elif service_key == "lambda":
            cost = _cost_lambda(params, services["lambda"])
            items["Lambda"] = cost

        elif service_key == "dynamodb":
            cost = _cost_dynamodb(params, services["dynamodb"])
            items["DynamoDB"] = cost

        elif service_key == "ecs_fargate":
            cost = _cost_fargate(params, services["ecs_fargate"])
            items["ECS Fargate"] = cost

        elif service_key == "alb":
            cost = _cost_alb(params, services["alb"])
            items["ALB"] = cost

        elif service_key == "aurora_serverless_v2":
            cost = _cost_aurora_serverless(params, services["aurora_serverless_v2"])
            items["Aurora Serverless v2"] = cost

        elif service_key == "eks":
            cost = _cost_eks(params, services["eks"])
            items["EKS"] = cost

        elif service_key == "rds_aurora":
            cost = _cost_rds_aurora(params, services["rds_aurora"])
            items["RDS Aurora"] = cost

        else:
            notes.append(f"Unknown service '{service_key}' - skipped in cost calculation")

    total = round(sum(items.values()), 2)

    # Standard model notes
    notes.insert(0, "Cost model is simplified: requests/month, GB transferred, GB stored, compute-hours.")
    notes.append("Free tier not applied (assumes exhausted or production workload).")
    notes.append("Data transfer between services in same region: $0.00/GB (not included).")
    notes.append(f"Region: {pricing['meta']['region']}. Prices verified: {pricing['meta']['last_verified']}.")

    return CostBreakdown(items=items, total_monthly_usd=total, model_notes=notes)


# --- Per-service cost formulas ---


def _cost_api_gateway(params: dict, pricing: dict) -> float:
    """API Gateway REST: cost = requests × cost_per_million."""
    monthly_requests = params["monthly_requests"]
    cost = (monthly_requests / 1_000_000) * pricing["cost_per_million_requests"]
    return round(cost, 2)


def _cost_lambda(params: dict, pricing: dict) -> float:
    """Lambda: request cost + compute (GB-seconds) cost.

    Compute = invocations × (memory_mb / 1024) × (duration_ms / 1000) × gb_second_cost
    """
    invocations = params["monthly_invocations"]
    memory_gb = params["memory_mb"] / 1024
    duration_s = params["avg_duration_ms"] / 1000

    request_cost = (invocations / 1_000_000) * pricing["request_cost_per_million"]
    gb_seconds = invocations * memory_gb * duration_s
    compute_cost = gb_seconds * pricing["gb_second_cost"]

    return round(request_cost + compute_cost, 2)


def _cost_dynamodb(params: dict, pricing: dict) -> float:
    """DynamoDB on-demand: write cost + read cost + storage cost."""
    writes = params["monthly_writes"]
    reads = params["monthly_reads"]
    storage_gb = params["storage_gb"]

    write_cost = (writes / 1_000_000) * pricing["write_request_cost_per_million"]
    read_cost = (reads / 1_000_000) * pricing["read_request_cost_per_million"]
    storage_cost = storage_gb * pricing["storage_gb_month"]

    return round(write_cost + read_cost + storage_cost, 2)


def _cost_fargate(params: dict, pricing: dict) -> float:
    """ECS Fargate: (tasks × vCPU × vcpu_rate + tasks × memory × memory_rate) × hours."""
    tasks = params["task_count"]
    vcpu = params["vcpu_per_task"]
    memory_gb = params["memory_gb_per_task"]
    hours = params["hours_per_month"]

    vcpu_cost = tasks * vcpu * pricing["vcpu_per_hour"] * hours
    memory_cost = tasks * memory_gb * pricing["gb_memory_per_hour"] * hours

    return round(vcpu_cost + memory_cost, 2)


def _cost_alb(params: dict, pricing: dict) -> float:
    """ALB: hourly fixed cost + LCU usage cost."""
    hours = params["hours_per_month"]
    lcu = params["estimated_lcu"]

    fixed_cost = pricing["hourly"] * hours
    lcu_cost = lcu * pricing["lcu_hour"] * hours

    return round(fixed_cost + lcu_cost, 2)


def _cost_aurora_serverless(params: dict, pricing: dict) -> float:
    """Aurora Serverless v2: ACU cost + storage + I/O."""
    avg_acu = params["avg_acu"]
    storage_gb = params["storage_gb"]
    io_millions = params["monthly_io_millions"]
    hours = params["hours_per_month"]

    acu_cost = avg_acu * pricing["acu_hour"] * hours
    storage_cost = storage_gb * pricing["storage_gb_month"]
    io_cost = io_millions * pricing["io_cost_per_million"]

    return round(acu_cost + storage_cost + io_cost, 2)


def _cost_eks(params: dict, pricing: dict) -> float:
    """EKS: cluster hourly cost."""
    clusters = params["cluster_count"]
    hours = params["hours_per_month"]

    return round(clusters * pricing["cluster_per_hour"] * hours, 2)


def _cost_rds_aurora(params: dict, pricing: dict) -> float:
    """RDS Aurora provisioned: instance cost (× multi-AZ) + storage + I/O."""
    hours = params["hours_per_month"]
    storage_gb = params["storage_gb"]
    io_millions = params["monthly_io_millions"]
    multi_az = params.get("multi_az", False)

    instance_cost = pricing["db_r6g_large_per_hour"] * hours
    if multi_az:
        instance_cost *= pricing["multi_az_multiplier"]

    storage_cost = storage_gb * pricing["storage_gb_month"]
    io_cost = io_millions * pricing["io_cost_per_million"]

    return round(instance_cost + storage_cost + io_cost, 2)
