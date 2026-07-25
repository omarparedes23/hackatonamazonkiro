# Requirements: Architecture Intelligence Agent

## Overview

An CLI agent that receives a business requirement in natural language and evaluates 3 fixed AWS architecture patterns, producing a cost-aware Architecture Decision Record (ADR) and a Kiro-compatible `requirements.md` handoff — BEFORE any infrastructure is generated.

---

## User Stories & Acceptance Criteria

### US-1: Natural Language Input Processing

**As a** developer planning a new AWS project,
**I want to** describe my system requirements in free-form natural language,
**so that** the agent extracts structured fields without me filling out forms.

#### Architecture Note: LLM Dependency

The Requirements Extractor uses an LLM call (Amazon Bedrock / Claude) to interpret free-form text and produce structured JSON. This is the ONLY phase that requires network access and API credentials. All subsequent phases (evaluation, scoring, ADR generation, handoff) are fully deterministic and offline-capable.

#### Acceptance Criteria

- **AC-1.1**: WHEN the user provides a natural language description in Spanish or English, THE SYSTEM SHALL invoke an LLM (via Amazon Bedrock) with a structured prompt that extracts the following fields into a JSON object: expected traffic (requests/month), target availability (%), monthly budget (USD), PII/sensitive data presence (boolean), team size (integer), and team experience level with Docker/Kubernetes (none | basic | intermediate | advanced).

- **AC-1.2**: WHEN the user's description omits one or more fields, THE SYSTEM SHALL apply the following conservative defaults (no interactive prompting):
  - Traffic: 100,000 requests/month
  - Availability: 99.9%
  - Budget: $500/month
  - PII: true (assumed present)
  - Team size: 3
  - Container experience: none

- **AC-1.3**: WHEN the user provides a `--overrides` flag (inline JSON string or path to a JSON file) alongside a natural language input, THE SYSTEM SHALL first extract fields from the NL via LLM, then apply the override values on top (override wins on conflict). WHEN the primary input is a complete JSON object (all required fields present), THE SYSTEM SHALL skip the LLM call entirely and operate fully offline. Overrides are still applied if provided.

- **AC-1.4**: WHEN extraction is complete, THE SYSTEM SHALL display the extracted/inferred fields to the user for confirmation before proceeding to evaluation.

---

### US-2: Architecture Catalog Evaluation

**As a** developer evaluating infrastructure options,
**I want to** see how 3 predefined AWS architecture patterns apply to my specific case,
**so that** I can understand the concrete implications of each option.

#### Acceptance Criteria

- **AC-2.1**: WHEN the structured requirements are confirmed, THE SYSTEM SHALL instantiate exactly 3 architecture options from a hardcoded catalog:
  - A) Serverless: API Gateway + Lambda + DynamoDB
  - B) Managed Containers: ALB + ECS Fargate + Aurora Serverless v2
  - C) Enterprise Kubernetes: EKS + RDS Aurora

- **AC-2.2**: WHEN instantiating each option, THE SYSTEM SHALL adapt the configuration to the user's extracted fields (e.g., Lambda concurrency based on traffic, Fargate task count based on availability target, RDS instance class based on budget).

- **AC-2.3**: WHEN the catalog data structure is defined, the architecture options SHALL be stored in a format that allows adding new options (D, E, etc.) by adding entries to the same structure without modifying evaluation logic.

---

### US-3: Cost Estimation with Static Pricing

**As a** developer with budget constraints,
**I want to** see realistic monthly cost estimates for each architecture option,
**so that** I can make informed financial decisions before committing to infrastructure.

#### Acceptance Criteria

- **AC-3.1**: WHEN evaluating each architecture option, THE SYSTEM SHALL calculate an estimated monthly cost in USD using a static pricing table versioned in the repository, based on us-east-1 public prices.

- **AC-3.2**: WHEN calculating cost, THE SYSTEM SHALL use a simplified model based on: requests/month, GB transferred/month, GB stored, and compute-hours/month. The model's simplifications SHALL be documented as known limitations in the output.

- **AC-3.3**: WHEN presenting costs, THE SYSTEM SHALL show the cost breakdown by service component (e.g., "Lambda: $X, DynamoDB: $Y, API Gateway: $Z") rather than a single opaque total.

- **AC-3.4**: WHEN the static pricing table is used, THE SYSTEM SHALL include the date the prices were last verified and the source URL for each price point in the pricing data file.

---

### US-4: Multi-Dimensional Scoring with Explicit Trade-offs

**As a** developer choosing between architecture options,
**I want to** see explicit trade-offs across multiple dimensions,
**so that** I understand WHY one option is better for my case without relying on opaque numeric scores.

#### Architecture Note: Deterministic Rules

All scoring in this phase is rule-based and deterministic. No LLM is involved. The qualitative assessments for team fit, compliance fit, and operational complexity are derived from documented lookup tables (below), not from model judgment.

#### Acceptance Criteria

- **AC-4.1**: WHEN scoring each architecture option, THE SYSTEM SHALL evaluate the following dimensions using deterministic rules:
  - **Estimated monthly cost (USD)**: calculated by the cost model (US-3)
  - **Operational complexity**: determined by the fixed complexity table (see AC-4.4)
  - **Estimated availability**: calculated from composite AWS SLAs of component services (see AC-4.5)
  - **Team fit**: determined by the team fit matrix (see AC-4.6)
  - **Compliance fit**: determined by the compliance fit rules (see AC-4.7)

- **AC-4.2**: WHEN presenting scores, THE SYSTEM SHALL NOT use opaque numeric scores (e.g., "87/100"). Instead, it SHALL present each dimension as a concrete value or qualitative assessment with the specific rule that produced it.

- **AC-4.3**: WHEN comparing options, THE SYSTEM SHALL highlight which option wins on each dimension and identify where trade-offs exist (e.g., "Option A is cheapest but Option B has better availability").

- **AC-4.4 (Operational Complexity Table)**: THE SYSTEM SHALL assign operational complexity using the following fixed rules:
  | Architecture | Complexity | Justification |
  |---|---|---|
  | Serverless (A) | Low | No servers to manage, auto-scaling built-in, no patching |
  | ECS Fargate (B) | Medium | Container orchestration managed, but requires task definitions, service config, ALB rules, DB connection management |
  | EKS (C) | High | Cluster upgrades, node management, networking (CNI), RBAC, Helm charts, ingress controllers |

- **AC-4.5 (Availability Calculation)**: THE SYSTEM SHALL calculate composite availability as the product of individual service SLAs from the static pricing/SLA table. Example: API Gateway (99.95%) × Lambda (99.95%) = 99.90% composite.

- **AC-4.6 (Team Fit Matrix)**: THE SYSTEM SHALL determine team fit using the following rules:
  | Team Experience | Team Size | Serverless (A) | ECS Fargate (B) | EKS (C) |
  |---|---|---|---|---|
  | none | any | Good | Poor | Poor |
  | basic | ≤ 3 | Good | Acceptable | Poor |
  | basic | > 3 | Good | Good | Poor |
  | intermediate | ≤ 3 | Good | Good | Acceptable |
  | intermediate | > 3 | Good | Good | Good |
  | advanced | any | Good | Good | Good |

  Where: Good = team can operate independently; Acceptable = team can operate with learning investment; Poor = significant skill gap, high risk of operational issues.

- **AC-4.7 (Compliance Fit Rules)**: THE SYSTEM SHALL determine compliance fit using the following rules:
  - WHEN PII is true AND architecture is Serverless (A): "Acceptable" — DynamoDB encryption at rest is default, but fine-grained access audit trails require additional configuration (CloudTrail + DynamoDB Streams).
  - WHEN PII is true AND architecture is ECS Fargate (B): "Good" — Aurora encryption at rest default, VPC isolation, IAM task roles, mature audit logging via CloudTrail.
  - WHEN PII is true AND architecture is EKS (C): "Good" — Full network policy control, secrets management via AWS Secrets Manager, encryption at rest, pod security standards, but requires correct RBAC configuration.
  - WHEN PII is false: all options are "Good" for compliance.

  Each assessment SHALL include the specific AWS features that justify the rating.

---

### US-5: ADR Generation (Michael Nygard Format)

**As a** developer documenting architecture decisions,
**I want to** receive a complete Architecture Decision Record,
**so that** the reasoning behind the recommendation is permanently documented.

#### Acceptance Criteria

- **AC-5.1**: WHEN evaluation is complete, THE SYSTEM SHALL generate an ADR in markdown following the Michael Nygard template with sections: Title, Status, Context, Decision, Consequences.

- **AC-5.2**: WHEN generating the Context section, THE SYSTEM SHALL include:
  - The original user requirement (verbatim)
  - The extracted/inferred structured fields
  - An "Assumptions" subsection listing all inferred defaults with rationale
  - An "Options Evaluated" subsection with pros, cons, and cost breakdown for each of the 3 architectures

- **AC-5.3**: WHEN generating the Decision section, THE SYSTEM SHALL state the recommended architecture AND the primary justification, referencing specific constraints from the user's requirements.

- **AC-5.4**: WHEN generating the Consequences section, THE SYSTEM SHALL list positive consequences, negative consequences (trade-offs accepted), and risks of the chosen option.

- **AC-5.5**: WHEN the ADR is generated, THE SYSTEM SHALL set Status to "Proposed" (not "Accepted") because the user must confirm.

---

### US-6: User Confirmation Gate

**As a** developer retaining control over architecture decisions,
**I want to** confirm or reject the agent's recommendation before any handoff occurs,
**so that** I maintain final authority over the technical direction.

#### Acceptance Criteria

- **AC-6.1**: WHEN the ADR is generated and displayed, THE SYSTEM SHALL prompt the user to confirm the recommended option, select a different evaluated option, or abort.

- **AC-6.2**: WHEN the user confirms an option, THE SYSTEM SHALL update the ADR Status from "Proposed" to "Accepted" and proceed to handoff generation.

- **AC-6.3**: WHEN the user selects a different option than recommended, THE SYSTEM SHALL update the ADR Decision section to reflect the user's choice with a note that it diverges from the agent's recommendation, then proceed to handoff.

- **AC-6.4**: WHEN the user aborts, THE SYSTEM SHALL save the ADR with Status "Rejected" and exit without generating handoff artifacts.

---

### US-7: Kiro-Compatible Handoff Generation

**As a** developer ready to proceed with implementation,
**I want to** receive a `requirements.md` in EARS notation compatible with Kiro's spec workflow,
**so that** I can feed it directly to `kiro-cli` for design→tasks→implementation.

#### Acceptance Criteria

- **AC-7.1**: WHEN the user confirms an architecture option, THE SYSTEM SHALL generate a `requirements.md` file in EARS notation ("WHEN [condition] THE SYSTEM SHALL [behavior]") containing infrastructure requirements for the confirmed option.

- **AC-7.2**: WHEN generating the handoff requirements, THE SYSTEM SHALL include the user's original functional intent as a context preamble (not as elaborated functional requirements), so Kiro can expand them during its own spec cycle.

- **AC-7.3**: WHEN generating the handoff requirements, THE SYSTEM SHALL include constraints derived from the evaluation: budget ceiling, availability target, region, compliance requirements, and team skill constraints.

- **AC-7.4**: WHEN the handoff file is generated, THE SYSTEM SHALL save it to a path compatible with Kiro's spec structure (`.kiro/specs/<name>/requirements.md`) or a user-specified output directory.

- **AC-7.5**: WHEN handoff generation is complete, THE SYSTEM SHALL display the command the user can run to continue with Kiro (e.g., `kiro-cli /spec run <name>`).

---

### US-8: CLI Interface and Output

**As a** developer working from the terminal,
**I want to** run the agent as a simple CLI command,
**so that** it integrates with my existing workflow without requiring a GUI.

#### Acceptance Criteria

- **AC-8.1**: WHEN invoked from the command line, THE SYSTEM SHALL accept input via: (a) a positional argument with the requirement as a quoted string, (b) `--input-file` flag pointing to a text or JSON file, or (c) stdin pipe.

- **AC-8.2**: WHEN processing is complete, THE SYSTEM SHALL write the ADR to `output/adr-<timestamp>.md` (or a user-specified path via `--output-dir`) and the handoff requirements to the appropriate location.

- **AC-8.3**: WHEN running, THE SYSTEM SHALL display progress indicators for each phase (extracting → evaluating → scoring → generating ADR → awaiting confirmation → generating handoff).

- **AC-8.4**: WHEN an error occurs in any phase, THE SYSTEM SHALL display a clear error message indicating which phase failed and why, then exit with a non-zero exit code.

---

## Non-Functional Requirements

- **NFR-1**: The agent SHALL complete the full pipeline (input → ADR) in under 10 seconds for the deterministic scoring path (excluding user confirmation wait time).

- **NFR-2**: The static pricing table SHALL be a standalone file (JSON or YAML) that can be updated independently without modifying application logic.

- **NFR-3 (Network dependency scope)**: The agent's evaluation, scoring, ADR generation, and handoff phases SHALL NOT make network calls — all pricing, SLA, and rule data is bundled. The ONLY network dependency is the LLM call in the Requirements Extractor (US-1) for natural language input. WHEN the primary input is a complete JSON object with all required fields, the entire pipeline SHALL operate without network access (regardless of whether `--overrides` is also provided).

- **NFR-4**: The agent SHALL be implemented in Python 3.11+ with minimal dependencies.

- **NFR-5**: All output files SHALL be valid UTF-8 markdown.

---

## Known Limitations (Documented by Design)

1. Cost model is simplified (requests, transfer, storage, compute-hours only). Does not include: NAT Gateway, CloudWatch, data transfer between AZs, backups, or reserved instance pricing.
2. Pricing is static and may drift from current AWS prices. Last-verified date is documented in the pricing file.
3. Region is fixed to us-east-1.
4. The catalog is limited to 3 architecture patterns. Custom or hybrid architectures are out of scope.
5. Functional requirements are passed through as context — the agent does not validate or elaborate them.
6. Natural language input processing requires an LLM call (Amazon Bedrock) and therefore network access + valid AWS credentials. This dependency is eliminated when input is provided as pure JSON.
