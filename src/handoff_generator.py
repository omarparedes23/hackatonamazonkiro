"""Phase 5: Handoff Generator - Produces Kiro-compatible requirements.md in EARS notation.

Generates a requirements.md file with EARS notation ("WHEN [condition] THE SYSTEM SHALL
[behavior]") containing infrastructure requirements for the confirmed architecture option.
Includes original functional intent as context preamble and derived constraints.
"""

from src.models import ProjectRequirements, ScoredArchitecture


def generate_handoff(
    confirmed_option: ScoredArchitecture,
    requirements: ProjectRequirements,
) -> str:
    """Generate a Kiro-compatible requirements.md in EARS notation.

    Args:
        confirmed_option: The architecture option confirmed by the user
        requirements: The original project requirements

    Returns:
        Complete markdown string ready to write to requirements.md
    """
    sections = [
        _render_header(confirmed_option, requirements),
        _render_context_preamble(requirements),
        _render_constraints(confirmed_option, requirements),
        _render_infrastructure_requirements(confirmed_option, requirements),
        _render_operational_requirements(confirmed_option),
        _render_notes(),
    ]
    return "\n".join(sections)


# --- Section renderers ---


def _render_header(option: ScoredArchitecture, req: ProjectRequirements) -> str:
    return f"""# Requirements: Infrastructure for {option.name} Architecture

## Overview

Infrastructure requirements for deploying a system using the **{option.name}** pattern
({', '.join(option.services)}) in AWS us-east-1.

**Architecture Decision:** See the accompanying ADR for full evaluation context and trade-off analysis.
"""


def _render_context_preamble(req: ProjectRequirements) -> str:
    return f"""## Functional Context (for Kiro to expand)

The user's original intent is provided below as context. Kiro should use this to derive
functional requirements during its own spec cycle (design -> tasks -> implementation).

> {req.original_input}

This document focuses on INFRASTRUCTURE requirements only. Functional requirements
should be elaborated by Kiro based on the context above.
"""


def _render_constraints(option: ScoredArchitecture, req: ProjectRequirements) -> str:
    return f"""## Constraints

| Constraint | Value | Source |
|---|---|---|
| AWS Region | us-east-1 | Fixed for this evaluation |
| Monthly Budget Ceiling | ${req.budget_monthly_usd} | User-specified |
| Availability Target | {req.availability_target}% | User-specified |
| Estimated Monthly Cost | ${option.cost.total_monthly_usd} | Architecture evaluation |
| PII/Sensitive Data | {'Yes' if req.has_pii else 'No'} | User-specified |
| Team Size | {req.team_size} developers | User-specified |
| Container Experience | {req.container_experience.value} | User-specified |
"""


def _render_infrastructure_requirements(option: ScoredArchitecture, req: ProjectRequirements) -> str:
    """Render EARS requirements specific to the confirmed architecture."""
    if option.id == "A":
        return _ears_serverless(option, req)
    elif option.id == "B":
        return _ears_ecs_fargate(option, req)
    elif option.id == "C":
        return _ears_eks(option, req)
    else:
        raise ValueError(f"Unknown architecture option: {option.id}")


def _ears_serverless(option: ScoredArchitecture, req: ProjectRequirements) -> str:
    sizing = option.sizing.services
    lambda_cfg = sizing.get("lambda", {})
    dynamo_cfg = sizing.get("dynamodb", {})

    return f"""## Infrastructure Requirements (EARS Notation)

### API Layer

- WHEN the system is deployed, THE SYSTEM SHALL expose a REST API via Amazon API Gateway in us-east-1.

- WHEN API Gateway receives a request, THE SYSTEM SHALL route it to an AWS Lambda function for processing.

- WHEN the API is under load, THE SYSTEM SHALL handle up to {req.traffic_rps_month:,} requests per month without manual scaling intervention.

### Compute Layer

- WHEN a Lambda function is invoked, THE SYSTEM SHALL execute with {lambda_cfg.get('memory_mb', 512)}MB of allocated memory.

- WHEN traffic increases, THE SYSTEM SHALL auto-scale Lambda concurrency up to {lambda_cfg.get('concurrency', 100)} concurrent executions.

- WHEN a Lambda function executes, THE SYSTEM SHALL complete within a target duration of {lambda_cfg.get('avg_duration_ms', 200)}ms average.

### Data Layer

- WHEN data persistence is required, THE SYSTEM SHALL use Amazon DynamoDB in on-demand capacity mode.

- WHEN storing data, THE SYSTEM SHALL provision DynamoDB to accommodate approximately {dynamo_cfg.get('storage_gb', 1):.1f} GB of storage.

- WHEN DynamoDB is configured, THE SYSTEM SHALL enable encryption at rest (default AWS-managed key).

### Security

- WHEN the system handles requests, THE SYSTEM SHALL use IAM roles with least-privilege policies for Lambda execution.
{_pii_requirements(req)}
### Monitoring

- WHEN the system is operational, THE SYSTEM SHALL emit CloudWatch metrics for API Gateway latency, Lambda errors, and DynamoDB throttling.
"""


def _ears_ecs_fargate(option: ScoredArchitecture, req: ProjectRequirements) -> str:
    sizing = option.sizing.services
    fargate_cfg = sizing.get("ecs_fargate", {})
    aurora_cfg = sizing.get("aurora_serverless_v2", {})

    return f"""## Infrastructure Requirements (EARS Notation)

### Load Balancing

- WHEN the system is deployed, THE SYSTEM SHALL use an Application Load Balancer (ALB) in us-east-1 spanning at least 2 Availability Zones.

- WHEN the ALB receives traffic, THE SYSTEM SHALL distribute requests across healthy ECS tasks using round-robin routing.

### Compute Layer

- WHEN the system is deployed, THE SYSTEM SHALL run on Amazon ECS with AWS Fargate launch type (no EC2 instances to manage).

- WHEN ECS tasks are configured, THE SYSTEM SHALL run {fargate_cfg.get('task_count', 2)} tasks, each with {fargate_cfg.get('vcpu_per_task', 1)} vCPU and {fargate_cfg.get('memory_gb_per_task', 2)}GB memory.

- WHEN tasks are deployed, THE SYSTEM SHALL distribute them across at least 2 Availability Zones for high availability.

- WHEN traffic patterns change, THE SYSTEM SHALL use ECS Service Auto Scaling to adjust task count based on CPU/memory utilization.

### Data Layer

- WHEN data persistence is required, THE SYSTEM SHALL use Amazon Aurora Serverless v2 (PostgreSQL-compatible) in us-east-1.

- WHEN Aurora is configured, THE SYSTEM SHALL set minimum capacity to {aurora_cfg.get('avg_acu', 1):.1f} ACU and allow auto-scaling.

- WHEN Aurora is deployed, THE SYSTEM SHALL enable Multi-AZ deployment for high availability.

- WHEN Aurora stores data, THE SYSTEM SHALL provision approximately {aurora_cfg.get('storage_gb', 10):.0f} GB of initial storage with auto-expansion.

### Security

- WHEN ECS tasks execute, THE SYSTEM SHALL use IAM task roles with least-privilege policies.

- WHEN containers communicate with Aurora, THE SYSTEM SHALL use VPC security groups restricting access to the database port only from ECS tasks.
{_pii_requirements(req)}
### Monitoring

- WHEN the system is operational, THE SYSTEM SHALL emit CloudWatch metrics for ALB request count, ECS CPU/memory utilization, and Aurora connections.
"""


def _ears_eks(option: ScoredArchitecture, req: ProjectRequirements) -> str:
    sizing = option.sizing.services
    fargate_cfg = sizing.get("ecs_fargate", {})
    rds_cfg = sizing.get("rds_aurora", {})

    return f"""## Infrastructure Requirements (EARS Notation)

### Load Balancing

- WHEN the system is deployed, THE SYSTEM SHALL use an Application Load Balancer (ALB) in us-east-1 with the AWS Load Balancer Controller for Kubernetes ingress.

- WHEN the ALB receives traffic, THE SYSTEM SHALL route to Kubernetes pods via target group bindings.

### Orchestration

- WHEN the system is deployed, THE SYSTEM SHALL use Amazon EKS with Kubernetes version under standard support in us-east-1.

- WHEN pods are scheduled, THE SYSTEM SHALL run on AWS Fargate profiles (no self-managed EC2 nodes).

- WHEN workloads are deployed, THE SYSTEM SHALL run {fargate_cfg.get('task_count', 3)} pod replicas, each with {fargate_cfg.get('vcpu_per_task', 1)} vCPU and {fargate_cfg.get('memory_gb_per_task', 2)}GB memory.

- WHEN pods are scheduled, THE SYSTEM SHALL use pod topology spread constraints to distribute across at least 2 Availability Zones.

- WHEN traffic increases, THE SYSTEM SHALL use Horizontal Pod Autoscaler (HPA) to scale pod replicas based on CPU utilization.

### Data Layer

- WHEN data persistence is required, THE SYSTEM SHALL use Amazon Aurora (PostgreSQL-compatible) with instance type db.r6g.large in us-east-1.

- WHEN Aurora is deployed, THE SYSTEM SHALL enable Multi-AZ deployment for high availability.

- WHEN Aurora stores data, THE SYSTEM SHALL provision approximately {rds_cfg.get('storage_gb', 20):.0f} GB of initial storage with auto-expansion enabled.

### Security

- WHEN pods access AWS resources, THE SYSTEM SHALL use IAM Roles for Service Accounts (IRSA) with least-privilege policies.

- WHEN pods communicate with Aurora, THE SYSTEM SHALL use Kubernetes NetworkPolicy and VPC security groups restricting database access.

- WHEN the EKS cluster is configured, THE SYSTEM SHALL enable pod security standards (restricted profile).
{_pii_requirements(req)}
### Monitoring

- WHEN the system is operational, THE SYSTEM SHALL use Amazon CloudWatch Container Insights for EKS metrics and logging.

- WHEN the system is operational, THE SYSTEM SHALL emit metrics for pod CPU/memory, ALB latency, and Aurora connections.
"""


def _pii_requirements(req: ProjectRequirements) -> str:
    """Add PII-specific EARS requirements if applicable."""
    if not req.has_pii:
        return ""

    return """
- WHEN the system handles PII/sensitive data, THE SYSTEM SHALL enable encryption at rest for all data stores.

- WHEN the system handles PII/sensitive data, THE SYSTEM SHALL enable encryption in transit (TLS 1.2+) for all communications.

- WHEN the system handles PII/sensitive data, THE SYSTEM SHALL enable AWS CloudTrail for API-level audit logging.
"""


def _render_operational_requirements(option: ScoredArchitecture) -> str:
    return f"""## Operational Requirements

- WHEN the infrastructure is provisioned, THE SYSTEM SHALL be deployable via Infrastructure as Code (Terraform or AWS CDK).

- WHEN the infrastructure is deployed, THE SYSTEM SHALL use a single AWS region (us-east-1) with multi-AZ redundancy.

- WHEN costs are monitored, THE SYSTEM SHALL not exceed the budget ceiling defined in the Constraints section above.

- WHEN the system requires updates, THE SYSTEM SHALL support zero-downtime deployments.
"""


def _render_notes() -> str:
    return """---

*This file was generated by the Architecture Intelligence Agent as a handoff to Kiro.*
*Feed this file to `kiro-cli /spec run` to continue with design, tasks, and implementation.*
"""
