# Design Document: Payment API Infrastructure (Serverless)

## Overview

This design elaborates the **infrastructure architecture** for the payment API, as scoped
by `requirements.md` — a handoff document produced upstream by the Architecture
Intelligence Agent (`arch-agent`). That handoff already fixed the architecture pattern
(API Gateway + Lambda + DynamoDB, "Serverless" / Option A) based on a deterministic,
auditable evaluation against the user's original intent:

> "necesito una API de pagos con alta disponibilidad, equipo de 4 personas con experiencia
> básica en contenedores, presupuesto de 400 dólares mensuales, tráfico de 2 millones de
> requests al mes"
> (a payments API, high availability, team of 4 with basic container experience, $400/mo
> budget, 2M requests/month)

Per the accompanying ADR, Serverless was selected over Managed Containers (Option B,
~$212/mo) and Enterprise Kubernetes (Option C, ~$593/mo) because it is the only option
with **Low** operational complexity fitting the team's basic container experience, while
meeting the 99.9% availability target and landing at ~$16.23/mo — comfortably under the
$400/mo ceiling.

**Scope boundary:** `requirements.md` explicitly defers functional/business requirements
("Functional Context (for Kiro to expand)") to a later Kiro spec cycle. This design
therefore does **not** invent payment domain logic (payment resources, refund flows,
idempotency-key business semantics, etc.) — that belongs to a separate functional spec.
This document's job is to make every INFRASTRUCTURE requirement in `requirements.md`
concrete and buildable: the API Gateway/Lambda/DynamoDB topology, IAM/security posture,
IaC approach, observability, deployment strategy, and how the cost/availability targets
are structurally guaranteed rather than hoped for.

### Design goals, derived directly from requirements.md

| Requirement (from requirements.md) | Design commitment |
|---|---|
| REST API via API Gateway, us-east-1 | Regional REST API, single region |
| API Gateway routes to Lambda | Lambda proxy integration, one or more handler functions |
| Handle 2,000,000 req/month, no manual scaling | Fully serverless compute + on-demand DB — no capacity planning |
| Lambda: 512MB memory | Fixed memory config in IaC, applied to all functions |
| Lambda auto-scales concurrency | Regional concurrency default (1000) is used unless reserved/throttled by design |
| Lambda target ~200ms avg duration | Cold-start mitigation + lightweight handler design (see Components) |
| DynamoDB on-demand capacity | `PAY_PER_REQUEST` billing mode, no provisioned throughput |
| ~10GB DynamoDB storage | No explicit provisioning needed (on-demand storage auto-grows); sized as a monitoring baseline |
| DynamoDB encryption at rest (AWS-managed key) | SSE enabled with `AWS_OWNED` (default) KMS key |
| IAM least privilege for Lambda execution | Per-function execution roles scoped to specific table/actions |
| Encryption at rest for all data stores (PII) | DynamoDB SSE; CloudWatch Logs encrypted by default |
| Encryption in transit, TLS 1.2+ | API Gateway minimum TLS security policy `TLS_1_2` |
| CloudTrail audit logging (PII) | Account/organization trail capturing management + data events for the table |
| CloudWatch metrics: API Gateway latency, Lambda errors, DynamoDB throttling | Explicit metric-backed alarms wired to these three signals |
| IaC deployable (Terraform or CDK) | AWS CDK (TypeScript), chosen per team/tooling rationale below |
| Multi-AZ redundancy, single region | Inherent to API Gateway/Lambda/DynamoDB (regional services, no single-AZ dependency) |
| Budget ceiling $400/mo | Structural cost containment: on-demand billing, usage plan throttling, budget alarm |
| Zero-downtime deployments | Lambda versioned aliases + CDK rolling/canary deployment, immutable API Gateway stage deploys |

## Architecture

### High-level infrastructure topology

```mermaid
graph TB
    Client[API Client]
    APIGW[API Gateway REST API<br/>Regional endpoint, TLS 1.2+<br/>us-east-1]
    UsagePlan[Usage Plan + API Key<br/>Throttling: rate/burst limits]
    Lambda[Lambda Function(s)<br/>512MB, Python 3.12<br/>Per-function execution role]
    DDB[(DynamoDB Table<br/>PAY_PER_REQUEST<br/>SSE via AWS-owned KMS key<br/>Multi-AZ replication)]
    CW[CloudWatch<br/>Metrics, Alarms, Logs]
    CT[CloudTrail<br/>Management + Data Events]
    Budget[AWS Budgets<br/>$400/mo alert]
    IAM[IAM Roles/Policies<br/>Least privilege per Lambda]

    Client -->|HTTPS/TLS 1.2+| APIGW
    APIGW --> UsagePlan
    APIGW -->|Lambda proxy integration| Lambda
    Lambda -->|scoped IAM role| DDB
    Lambda -. assumes .-> IAM
    APIGW -. emits metrics .-> CW
    Lambda -. emits metrics/logs .-> CW
    DDB -. emits metrics .-> CW
    APIGW -. management events .-> CT
    DDB -. data events .-> CT
    Budget -. tracks spend of .-> APIGW
    Budget -. tracks spend of .-> Lambda
    Budget -. tracks spend of .-> DDB
```

### Request flow (infrastructure perspective)

```mermaid
sequenceDiagram
    participant C as Client
    participant AG as API Gateway
    participant UP as Usage Plan (Throttle)
    participant L as Lambda
    participant D as DynamoDB
    participant CW as CloudWatch

    C->>AG: HTTPS request (TLS 1.2+)
    AG->>UP: check rate/burst limit
    alt over limit
        UP-->>AG: reject
        AG-->>C: 429 Too Many Requests
    else within limit
        AG->>L: invoke (proxy integration, IAM-scoped)
        L->>D: read/write (execution role permits only required actions)
        D-->>L: result
        L-->>AG: response payload
        AG-->>C: response
    end
    AG-->>CW: latency, 4xx/5xx metrics
    L-->>CW: invocation, error, duration metrics
    D-->>CW: consumed capacity, throttle events
```

### Why this topology satisfies the constraints

- **Availability (99.9% target, multi-AZ, single region):** API Gateway, Lambda, and
  DynamoDB are all AWS-managed regional services that transparently replicate/route
  across multiple Availability Zones in us-east-1. No component in this design has a
  single-AZ failure mode, so "multi-AZ redundancy" is satisfied by service selection
  rather than by manual AZ configuration. Per `data/sla.yaml`, the composite SLA for this
  stack (API Gateway × Lambda × DynamoDB = 99.95% × 99.95% × 99.999% ≈ 99.90%) meets the
  99.9% target with effectively zero margin — see Risks in Error Handling for the
  operational implication of that thin margin.
- **Budget ($400/mo ceiling, ~$16.23/mo estimated):** Every layer bills purely on
  consumption (API Gateway per-request, Lambda per-invocation + GB-second, DynamoDB
  on-demand per read/write request unit). There is no idle/reserved capacity to
  over-provision. A Usage Plan throttle and an AWS Budgets alarm are added as structural
  backstops against runaway cost from traffic spikes or a client bug, rather than relying
  solely on the pricing model being favorable.
- **No manual scaling for 2M req/month:** At ~0.77 req/s average (2,000,000 /
  (30×24×3600)), this is comfortably inside Lambda's default regional concurrency (1000)
  and DynamoDB on-demand's automatic scaling — no reserved concurrency or provisioned
  throughput is configured.
- **Team fit (4 devs, basic container experience):** No containers, orchestrators, or
  cluster operations exist anywhere in this design — consistent with the ADR's Team Fit:
  Good rationale for Option A specifically because it requires no container expertise.

## Components and Interfaces

### API Gateway (REST API)

- **Type:** Regional REST API (not Edge-optimized — no CloudFront front-door needed for a
  single-region deployment, which also avoids an extra hop for cost/latency).
- **TLS:** Minimum TLS security policy `TLS_1_2` on the custom/regional domain, satisfying
  the "TLS 1.2+ in transit" requirement.
- **Throttling:** A Usage Plan with per-client rate and burst limits (e.g. steady-state
  rate sized with headroom above the ~0.77 req/s average to absorb bursts, burst limit
  capped well below account-level API Gateway limits) associated with an API Key. This is
  the primary defense against a single misbehaving client consuming the whole $400/mo
  budget.
- **Integration:** Lambda proxy integration (`AWS_PROXY`) — API Gateway passes the raw
  request through and returns whatever the Lambda response object specifies. This keeps
  request/response shaping in code (versionable, testable) rather than in API Gateway
  mapping templates.
- **Stages:** A single deployed stage per environment (e.g. `prod`). New deployments
  create a new API Gateway deployment resource associated with the same stage — the
  swap is atomic from the client's perspective (see Testing/Deployment below for how this
  combines with Lambda aliases for zero-downtime releases).

### Lambda Function(s)

- **Runtime:** Python 3.12.
- **Memory:** 512MB, fixed in IaC (per requirement) for all functions in this stack.
- **Timeout:** Set conservatively above the 200ms average-duration target (e.g. a few
  seconds) to tolerate tail latency without masking genuine hangs.
- **Execution role:** One IAM role per Lambda function (not a single shared role), scoped
  to exactly the DynamoDB actions and table/index ARNs that function needs — see Security
  below.
- **Versioning:** Every deployment publishes a new Lambda version; API Gateway's
  integration target is a Lambda **alias** (e.g. `live`) rather than `$LATEST`, which is
  what makes traffic shifting/rollback possible without redeploying API Gateway.
- **Cold starts:** Because 512MB and a lightweight Python runtime are already favorable
  for cold-start duration, no provisioned concurrency is configured initially — it would
  add a fixed monthly cost inconsistent with the "everything pay-per-use" budget strategy.
  This is a design trade-off to revisit if p99 latency under real traffic violates the
  200ms target (see Risks).

### DynamoDB Table

- **Billing mode:** `PAY_PER_REQUEST` (on-demand) — matches the requirement exactly and
  removes all provisioned-throughput capacity planning.
- **Encryption at rest:** Server-side encryption enabled using the AWS-owned default key
  (satisfies "default AWS-managed key" requirement at no additional KMS cost; upgradeable
  to a customer-managed KMS key later without a data migration if compliance posture needs
  to move from "Acceptable" to "Good", per the ADR's compliance-fit risk note).
- **Multi-AZ:** Inherent to DynamoDB — every on-demand table synchronously replicates
  across a minimum of three AZs in the region with no separate configuration.
- **Storage:** No capacity to provision; the ~10GB figure from `requirements.md` is
  treated as a monitoring baseline (a CloudWatch alarm on table size growth trending far
  past this baseline is a useful early warning, though DynamoDB has no storage ceiling to
  hit operationally).

### IAM / Security Boundary

- Each Lambda function gets its own IAM execution role with an inline or managed policy
  granting only the specific DynamoDB actions it needs (e.g. a read-only function gets
  `dynamodb:GetItem`/`Query` only; a write function additionally gets `dynamodb:PutItem`/
  `UpdateItem`), scoped to the specific table ARN (and index ARNs where relevant) — never
  `dynamodb:*` or `Resource: "*"`.
- No Lambda function is granted IAM permissions beyond CloudWatch Logs write access (for
  its own log group) and the DynamoDB actions above.

### Infrastructure as Code

- **Tool:** AWS CDK (TypeScript). CDK is chosen over raw Terraform for this stack because
  it keeps Lambda code, IAM policy grants (`table.grantReadData(fn)` style least-privilege
  helpers), and infrastructure definitions in one repository/language, reducing the
  surface for the team's basic-container-experience skill level to make an IAM-policy
  mistake by hand. (Terraform remains an equally valid choice per the requirement
  ["Terraform or AWS CDK"]; this is a team-fit-driven choice, not a hard constraint.)
- **Stack composition:** A single CDK stack for this API, containing the REST API, Lambda
  function(s) + aliases, DynamoDB table, IAM roles, CloudWatch alarms, and the AWS Budgets
  budget. One stack per environment (e.g. `PaymentApiStack-prod`).
- Per the Lambda + CDK deployment lessons captured in this project's steering rules: each
  Lambda's `handler` MUST be a real `lambda_handler(event, context)` entry point (never
  wired directly to a domain function), the response MUST use the API Gateway proxy
  response shape (`statusCode`/`headers`/`body`), and API Gateway `accessLogDestination`/
  `accessLogFormat` is intentionally **not** enabled in this stack's `deployOptions` unless
  the target AWS account has already configured the account-level CloudWatch Logs role —
  execution/error logging via standard Lambda + API Gateway execution logging is used
  instead for the MVP.

## Data Models

### DynamoDB table schema (infrastructure-level)

The functional spec (deferred, per Overview) will define the full attribute set for
payment domain data. At the infrastructure level, this design fixes the following, since
they are structural/IaC decisions rather than business logic:

| Property | Value | Rationale |
|---|---|---|
| Table name | `PaymentApiTable` (logical CDK id; physical name generated) | Avoids hardcoding a physical name that blocks stack replacement |
| Billing mode | `PAY_PER_REQUEST` | Required by requirements.md |
| Partition key | Defined by functional spec | Infra design does not assume domain key shape |
| SSE | Enabled, AWS-owned key | Required by requirements.md |
| Point-in-time recovery | Enabled | Not explicitly required, but a near-zero-cost safeguard appropriate for PII/payment data; flagged as a recommendation, not a hard requirement |
| Stream | Disabled by default | No requirement drives this; can be enabled later if the functional spec needs change-driven processing |

### Configuration/environment data (Lambda -> DynamoDB wiring)

Each Lambda function receives the DynamoDB table name (and any index names) via
environment variables injected by CDK at deploy time (`table.tableName`), never
hardcoded — this is what lets the same code deploy unchanged across environments and is
also required for the `lambda_handler` to instantiate `boto3.resource('dynamodb').Table(...)`
per the project's Lambda deployment lessons.

## Correctness Properties

This feature is infrastructure configuration (API Gateway, Lambda, DynamoDB provisioning,
IAM policy, IaC, observability) rather than a pure function or data transformation with a
large, meaningfully-varying input space. Per the PBT applicability guidance: IaC
configuration, encryption/TLS settings, and throttling limits are one-time deployment
facts — running them through 100+ randomized iterations does not find more bugs than a
single verification. Property-based testing is therefore **not applicable** to this
design, and the Correctness Properties section is intentionally omitted in favor of the
snapshot, policy, and integration testing strategy described below.

The idempotency, encryption, and scaling behaviors called out in the task ("idempotency,
encryption, throttling behavior, scaling limits") are real correctness concerns, but at
the infrastructure layer they resolve to **fixed configuration assertions** (e.g. "SSE is
enabled," "TLS policy is TLS_1_2," "billing mode is PAY_PER_REQUEST") rather than
universal properties over an input domain — there is no "for all X" input space over which
these vary. Where genuine input-varying logic exists (e.g. a future idempotency-key
business rule inside a Lambda handler), that belongs to the deferred functional spec and
its own design/Correctness Properties section, not this infrastructure design.

## Error Handling

| Scenario | Handling |
|---|---|
| Client exceeds Usage Plan rate/burst limit | API Gateway returns `429 Too Many Requests` before Lambda is invoked — no compute cost incurred |
| Lambda throttled (concurrency limit reached) | API Gateway surfaces `429`/`502` depending on integration timeout; CloudWatch alarm on `Throttles` metric notifies operators |
| DynamoDB request throttled (rare under on-demand, but possible on sudden spikes) | SDK-level retries with exponential backoff inside the Lambda handler; sustained throttling raises a CloudWatch alarm on `ThrottledRequests` |
| Lambda execution error/unhandled exception | Caught by a top-level handler wrapper; mapped to a `5xx` proxy response; error logged to CloudWatch Logs (no PII in log payloads); `Errors` metric feeds a CloudWatch alarm |
| API Gateway integration timeout | Mapped to `504`; investigated via API Gateway execution logs + Lambda duration metrics |
| TLS handshake below TLS 1.2 | Rejected at the API Gateway edge by the domain's minimum TLS security policy — never reaches application code |
| Deployment failure mid-rollout | Lambda alias traffic shifting (see Testing Strategy) allows immediate rollback to the previous version without an API Gateway redeploy |
| Monthly spend approaches $400 ceiling | AWS Budgets alert (e.g. at 80% and 100% of $400) notifies operators; Usage Plan throttling caps the worst-case runaway scenario |
| Composite SLA margin risk | The 99.95%×99.95%×99.999% ≈ 99.90% composite SLA leaves ~0% margin against the 99.9% target (see Architecture rationale); any future added synchronous dependency (e.g. a third-party call) would drop the composite below target and must be evaluated against this budget before being added |

## Testing Strategy

Since this feature is infrastructure/IaC rather than application logic with a large input
space, testing follows the IaC-appropriate strategies rather than property-based testing
(see Correctness Properties above for the applicability assessment):

- **IaC snapshot tests:** CDK snapshot tests (`cdk synth` output, or the CDK `Template`
  assertions library) verifying the synthesized CloudFormation for: DynamoDB billing mode
  (`PAY_PER_REQUEST`) and SSE configuration, Lambda memory (512MB) and runtime, API Gateway
  minimum TLS policy (`TLS_1_2`), and presence of the Usage Plan/API Key association.
- **IAM least-privilege policy tests:** For each Lambda execution role, an assertion that
  its policy document grants only the specific DynamoDB actions and resource ARNs that
  function requires — one test per role, failing the build if a wildcard action/resource
  is introduced.
- **Integration/smoke tests against a deployed stage:** 1-3 representative requests per
  route verifying end-to-end wiring (API Gateway → Lambda → DynamoDB) and that responses
  use the correct proxy-integration shape; a request exceeding the Usage Plan burst limit
  verifying a `429` is returned.
- **Observability wiring tests:** Confirm CloudWatch alarms exist and are attached to the
  three required metrics (API Gateway latency, Lambda errors, DynamoDB throttling), and
  that a CloudTrail trail is capturing management events for this stack's resources plus
  data events for the DynamoDB table.
- **Cost/budget check:** A one-time (not per-build) verification that the AWS Budgets
  alert threshold is configured against the $400/mo ceiling from `requirements.md`.
- **Deployment/rollback test:** A staging-environment exercise of the Lambda alias
  traffic-shift deploy (see below), confirming a mid-rollout rollback restores the
  previous alias target with no API Gateway downtime.

### Zero-downtime deployment mechanism

1. CDK deploys a new Lambda **version** (immutable) alongside existing versions.
2. The `live` alias is shifted to the new version — either atomically, or via a weighted
   traffic-shift (e.g. CodeDeploy `Canary10Percent5Minutes` style) if a canary rollout is
   configured, so a bad deployment only affects a fraction of traffic before automated
   alarms (on the `Errors`/`Throttles` metrics above) trigger a rollback.
3. API Gateway's integration always points at the alias, not a specific version, so no
   API Gateway redeployment or stage change is required during a Lambda rollout — clients
   see uninterrupted routing throughout.
4. DynamoDB requires no migration step for additive schema changes (schemaless), and any
   destructive change is out of scope for zero-downtime guarantees and must be handled by
   the functional spec that introduces it.

No property-based tests are included in this testing strategy, consistent with the
Correctness Properties section above — this feature's correctness is verified through
configuration snapshots, least-privilege policy assertions, and integration smoke tests.
