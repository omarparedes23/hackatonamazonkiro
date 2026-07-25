# Architecture Decision: Serverless for 'necesito una API de pagos con alta disponibilidad, presup...'

## Status

Accepted

## Context

### Original Requirement

> necesito una API de pagos con alta disponibilidad, presupuesto ajustado

### Extracted Requirements

| Field | Value |
|---|---|
| Traffic | 100,000 requests/month |
| Availability Target | 99.9% |
| Monthly Budget | $500.0 |
| PII/Sensitive Data | Yes |
| Team Size | 3 developers |
| Container Experience | none |

### Assumptions

The following fields were not explicitly provided and were inferred with conservative defaults:

- **team_size**: Not specified. Assumed team of 3 (small team).
- **container_experience**: Not specified. Assumed no container experience (conservative).
- **budget_monthly_usd**: Not specified. Assumed $500/month (conservative cap).
- **traffic_rps_month**: Not specified. Assumed 100K requests/month (moderate workload).

### Options Evaluated

#### Option A: Serverless

*Fully serverless architecture with automatic scaling and pay-per-use pricing. No servers to manage. Best for variable/unpredictable traffic patterns.*

**Services:** API Gateway, Lambda, DynamoDB

**Estimated Monthly Cost: $0.82**

| Service | Cost/month |
|---|---|
| API Gateway | $0.35 |
| Lambda | $0.19 |
| DynamoDB | $0.28 |

**Evaluation:**

- Operational Complexity: **Low** -- No servers to manage, auto-scaling built-in, no patching. Operational burden is minimal - monitoring and IAM configuration only.
- Availability: **99.9%**
- Team Fit: **Good** -- Serverless requires no container expertise. Team can operate independently.
- Compliance Fit: **Acceptable** -- DynamoDB encryption at rest is default, but fine-grained access audit trails require additional configuration (CloudTrail + DynamoDB Streams). Lambda execution roles provide function-level isolation.

#### Option B: Managed Containers

*Container-based architecture with managed orchestration and serverless database. Good balance between control and operational simplicity.*

**Services:** ALB, ECS Fargate, Aurora Serverless v2

**Estimated Monthly Cost: $210.71**

| Service | Cost/month |
|---|---|
| ALB | $28.11 |
| ECS Fargate | $72.08 |
| Aurora Serverless v2 | $110.52 |

**Evaluation:**

- Operational Complexity: **Medium** -- Container orchestration is managed by AWS, but requires task definitions, service configuration, ALB target group rules, and database connection management. Deployment pipelines need container image builds.
- Availability: **99.97%**
- Team Fit: **Poor** -- Significant skill gap - team lacks container experience needed for ECS operations.
- Compliance Fit: **Good** -- Aurora encryption at rest by default, VPC isolation, IAM task roles for per-container access control, and mature audit logging via CloudTrail. Well-suited for PII workloads.

#### Option C: Enterprise Kubernetes

*Full Kubernetes platform with managed control plane and provisioned database. Maximum flexibility and control, but highest operational overhead.*

**Services:** ALB, EKS, Fargate Pods, RDS Aurora

**Estimated Monthly Cost: $590.85**

| Service | Cost/month |
|---|---|
| EKS | $73.0 |
| ALB | $28.11 |
| ECS Fargate | $108.12 |
| RDS Aurora | $381.62 |

**Evaluation:**

- Operational Complexity: **High** -- Cluster upgrades, networking (VPC CNI), RBAC policies, Helm charts, ingress controller configuration, and node/pod scheduling. Requires dedicated platform engineering knowledge.
- Availability: **99.92%**
- Team Fit: **Poor** -- Significant skill gap - Kubernetes requires expertise the team does not yet have.
- Compliance Fit: **Good** -- Full network policy control via Kubernetes NetworkPolicy, secrets management via AWS Secrets Manager, encryption at rest, pod security standards. Requires correct RBAC configuration but provides strongest isolation.

## Decision

Recommending Serverless (Option A): within budget ($0.82/mo <= $500.0/mo), meets availability target (99.9% >= 99.9%), lowest operational complexity among qualifying options (Low).

### Options Eliminated

- **Option B**: Team fit is Poor: Significant skill gap - team lacks container experience needed for ECS operations.
- **Option C**: Team fit is Poor: Significant skill gap - Kubernetes requires expertise the team does not yet have.

## Consequences

### Positive

- Monthly cost of $0.82 fits within budget constraints.
- Composite availability of 99.9% meets or approaches the target.
- Operational complexity is Low, appropriate for the team.
- Team can operate this architecture independently without additional training.

### Negative (Trade-offs Accepted)

- Option B (Managed Containers) offers higher availability (99.97% vs 99.9%), which was traded off.
- Option B (Managed Containers) has better compliance posture (Good vs Acceptable).
- Option C (Enterprise Kubernetes) offers higher availability (99.92% vs 99.9%), which was traded off.
- Option C (Enterprise Kubernetes) has better compliance posture (Good vs Acceptable).

### Risks

- Compliance fit is 'Acceptable' not 'Good' -- additional security configuration may be needed for PII handling (audit trails, fine-grained access control).
- Cost estimates are simplified (requests, transfer, storage, compute-hours only). Actual costs may vary due to NAT Gateway, CloudWatch, cross-AZ traffic, and other factors.

---

*Generated by Architecture Intelligence Agent on 2026-07-24 00:56 UTC.*
*Cost estimates use static pricing data (us-east-1). See pricing.yaml for sources and verification dates.*
