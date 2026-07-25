"""Architecture Catalog - Defines the 3 fixed AWS architecture patterns with sizing formulas.

Each architecture is defined as a dataclass with a sizing function that takes
ProjectRequirements and returns ResourceSizing. Adding Option D only requires
appending a new entry to CATALOG.
"""

import math
from dataclasses import dataclass
from typing import Callable

from src.models import ProjectRequirements, ResourceSizing


@dataclass
class ArchitectureTemplate:
    """Definition of an architecture pattern in the catalog."""

    id: str  # "A", "B", "C"
    name: str
    description: str
    services: list[str]
    sizing_formula: Callable[[ProjectRequirements], ResourceSizing]


def _size_serverless(req: ProjectRequirements) -> ResourceSizing:
    """Size Option A: API Gateway + Lambda + DynamoDB.

    Assumptions:
    - Each request triggers 1 Lambda invocation
    - Average Lambda duration: 200ms
    - Lambda memory: 512MB (general purpose)
    - DynamoDB: 1 write + 1 read per request (simplified)
    - Storage: 0.5 GB per 100K requests/month (rough heuristic)
    """
    monthly_requests = req.traffic_rps_month

    # Lambda sizing
    lambda_memory_mb = 512
    avg_duration_ms = 200
    # Concurrency = (requests/sec) × (duration in seconds)
    requests_per_sec = monthly_requests / (30 * 24 * 3600)
    lambda_concurrency = math.ceil(requests_per_sec * (avg_duration_ms / 1000))
    lambda_concurrency = max(lambda_concurrency, 1)

    # DynamoDB sizing (on-demand, so we just track request volume)
    # Assume 1 write (1KB) + 1 read (4KB eventually consistent) per request
    dynamodb_writes_per_month = monthly_requests
    dynamodb_reads_per_month = monthly_requests
    dynamodb_storage_gb = max(0.5, monthly_requests / 200_000)  # rough heuristic

    return ResourceSizing(
        services={
            "api_gateway_rest": {
                "monthly_requests": monthly_requests,
            },
            "lambda": {
                "memory_mb": lambda_memory_mb,
                "avg_duration_ms": avg_duration_ms,
                "monthly_invocations": monthly_requests,
                "concurrency": lambda_concurrency,
            },
            "dynamodb": {
                "monthly_writes": dynamodb_writes_per_month,
                "monthly_reads": dynamodb_reads_per_month,
                "storage_gb": dynamodb_storage_gb,
            },
        }
    )


def _size_ecs_fargate(req: ProjectRequirements) -> ResourceSizing:
    """Size Option B: ALB + ECS Fargate + Aurora Serverless v2.

    Assumptions:
    - Tasks run 24/7 (long-running service)
    - Each task: 1 vCPU, 2GB memory (balanced general purpose)
    - Min 2 tasks for availability (multi-AZ), scale with traffic
    - ALB with estimated 2 LCU for typical traffic
    - Aurora Serverless v2: min 0.5 ACU, scale with traffic
    """
    monthly_requests = req.traffic_rps_month
    requests_per_sec = monthly_requests / (30 * 24 * 3600)

    # Fargate task sizing
    vcpu_per_task = 1
    memory_gb_per_task = 2

    # Capacity: each task can handle ~500 req/s (conservative for a typical API)
    min_tasks = 2  # minimum for HA across AZs
    tasks_for_traffic = math.ceil(requests_per_sec / 500)
    task_count = max(min_tasks, tasks_for_traffic)

    # If high availability target (≥99.99%), add +1 task for headroom
    if req.availability_target >= 99.99:
        task_count += 1

    # Aurora Serverless v2 sizing
    # Min 0.5 ACU, scale roughly with traffic
    # 1 ACU ≈ 2GB RAM, handles ~1000 simple queries/sec
    aurora_min_acu = 0.5
    aurora_max_acu = max(2.0, math.ceil(requests_per_sec / 1000) * 2)
    # Average utilization estimate: midpoint between min and max
    aurora_avg_acu = (aurora_min_acu + aurora_max_acu) / 2
    aurora_storage_gb = max(10, monthly_requests / 100_000)  # rough heuristic

    # ALB LCU estimate (based on traffic)
    # 1 LCU = 25 new conn/s or 1GB/hr processed
    estimated_lcu = max(2, math.ceil(requests_per_sec / 25))

    return ResourceSizing(
        services={
            "alb": {
                "estimated_lcu": estimated_lcu,
                "hours_per_month": 730,
            },
            "ecs_fargate": {
                "task_count": task_count,
                "vcpu_per_task": vcpu_per_task,
                "memory_gb_per_task": memory_gb_per_task,
                "hours_per_month": 730,
            },
            "aurora_serverless_v2": {
                "avg_acu": aurora_avg_acu,
                "storage_gb": aurora_storage_gb,
                "monthly_io_millions": monthly_requests / 1_000_000,
                "hours_per_month": 730,
            },
        }
    )


def _size_eks(req: ProjectRequirements) -> ResourceSizing:
    """Size Option C: EKS + Fargate (pods) + RDS Aurora.

    Assumptions:
    - EKS cluster runs 24/7
    - Pods run on Fargate (no EC2 node management)
    - Each pod: 1 vCPU, 2GB memory
    - Min 3 pods for availability, scale with traffic
    - RDS Aurora db.r6g.large with Multi-AZ for HA
    """
    monthly_requests = req.traffic_rps_month
    requests_per_sec = monthly_requests / (30 * 24 * 3600)

    # Pod sizing (same as Fargate tasks but on EKS)
    vcpu_per_pod = 1
    memory_gb_per_pod = 2

    # Min 3 pods for HA (spread across AZs)
    min_pods = 3
    pods_for_traffic = math.ceil(requests_per_sec / 500)
    pod_count = max(min_pods, pods_for_traffic)

    # RDS Aurora (provisioned, not serverless) — db.r6g.large
    # Multi-AZ for HA
    rds_storage_gb = max(20, monthly_requests / 50_000)
    rds_monthly_io_millions = monthly_requests / 1_000_000

    return ResourceSizing(
        services={
            "eks": {
                "cluster_count": 1,
                "hours_per_month": 730,
            },
            "alb": {
                "estimated_lcu": max(2, math.ceil(requests_per_sec / 25)),
                "hours_per_month": 730,
            },
            "ecs_fargate": {
                "task_count": pod_count,  # pods on Fargate
                "vcpu_per_task": vcpu_per_pod,
                "memory_gb_per_task": memory_gb_per_pod,
                "hours_per_month": 730,
            },
            "rds_aurora": {
                "instance_type": "db.r6g.large",
                "multi_az": True,
                "storage_gb": rds_storage_gb,
                "monthly_io_millions": rds_monthly_io_millions,
                "hours_per_month": 730,
            },
        }
    )


# --- CATALOG ---
# Add new architectures here. The evaluation logic does not need to change.

CATALOG: list[ArchitectureTemplate] = [
    ArchitectureTemplate(
        id="A",
        name="Serverless",
        description="Fully serverless architecture with automatic scaling and pay-per-use pricing. "
        "No servers to manage. Best for variable/unpredictable traffic patterns.",
        services=["API Gateway", "Lambda", "DynamoDB"],
        sizing_formula=_size_serverless,
    ),
    ArchitectureTemplate(
        id="B",
        name="Managed Containers",
        description="Container-based architecture with managed orchestration and serverless database. "
        "Good balance between control and operational simplicity.",
        services=["ALB", "ECS Fargate", "Aurora Serverless v2"],
        sizing_formula=_size_ecs_fargate,
    ),
    ArchitectureTemplate(
        id="C",
        name="Enterprise Kubernetes",
        description="Full Kubernetes platform with managed control plane and provisioned database. "
        "Maximum flexibility and control, but highest operational overhead.",
        services=["ALB", "EKS", "Fargate Pods", "RDS Aurora"],
        sizing_formula=_size_eks,
    ),
]
