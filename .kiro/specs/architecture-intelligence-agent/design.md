# Design: Architecture Intelligence Agent

## Overview

A Python CLI application with a pipeline architecture: five sequential phases connected by typed data structures. Only the first phase (Requirements Extractor) has an external dependency (LLM via Bedrock). All other phases are deterministic, rule-based, and operate on static bundled data.

---

## System Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                        CLI Entry Point (main.py)                     │
│  Parses args → detects input type → orchestrates pipeline → output  │
└─────────────┬───────────────────────────────────────────────────────┘
              │
              ▼
┌─────────────────────────┐     ┌──────────────────────────────┐
│  Phase 1: Extractor     │────▶│  Phase 2: Evaluator          │
│  (LLM or JSON parse)    │     │  (Catalog instantiation)     │
└─────────────────────────┘     └──────────────┬───────────────┘
                                               │
                                               ▼
                                ┌──────────────────────────────┐
                                │  Phase 3: Scorer             │
                                │  (Cost + rules engine)       │
                                └──────────────┬───────────────┘
                                               │
                                               ▼
                                ┌──────────────────────────────┐
                                │  Phase 4: ADR Generator      │
                                │  (Markdown templating)       │
                                └──────────────┬───────────────┘
                                               │
                                               ▼
                                ┌──────────────────────────────┐
                                │  Phase 5: Handoff Generator  │
                                │  (EARS requirements.md)      │
                                └──────────────────────────────┘
```

---

## Component Design

### Component 1: CLI Entry Point (`cli.py`)

**Responsibility**: Parse arguments, detect input type, orchestrate pipeline, handle user interaction (confirmation gate), manage output files.

**Interface**:
```
arch-agent "natural language requirement"
arch-agent --input-file request.txt
arch-agent --input-file request.json
arch-agent "natural language requirement" --overrides '{"budget_monthly_usd": 300}'
arch-agent --input-file request.txt --overrides overrides.json
echo "requirement" | arch-agent
echo "requirement" | arch-agent --overrides '{"has_pii": false}'
```

**Flags**:
- Positional arg or `--input-file`: input source (text or JSON)
- `--overrides`: JSON string or file path with partial field overrides. Applied AFTER extraction (NL or JSON). Supports inline JSON string or path to a `.json` file.
- `--output-dir`: output directory (default: `./output`)
- `--spec-name`: name for Kiro spec directory (default: derived from input)
- `--skip-confirmation`: auto-accept recommendation (for CI/testing)

**Input type detection logic**:
1. Read primary input (positional arg, `--input-file`, or stdin)
2. Attempt JSON parse of primary input:
   - If valid JSON with ALL required schema fields → treat as complete structured input (no LLM call)
   - If valid JSON but missing required fields → treat as partial JSON override, fail with error suggesting `--overrides` flag instead
   - If not valid JSON → treat as natural language text, invoke LLM
3. If `--overrides` is provided → parse override JSON, merge on top of extracted fields (override wins on conflict)
4. Apply conservative defaults for any still-missing fields

### Component 2: Requirements Extractor (`extractor.py`)

**Responsibility**: Convert user input (NL or JSON) into a `ProjectRequirements` typed structure, applying optional overrides.

**Decision**: Input type is detected automatically:
1. Try to parse primary input as JSON → if valid JSON with ALL required keys, use directly (no LLM call)
2. If not valid JSON (or partial JSON) → invoke LLM via Amazon Bedrock (Claude) with extraction prompt
3. If `--overrides` were provided → merge override fields on top of extracted fields (override wins on conflict)
4. Apply conservative defaults for any remaining missing fields
5. Record which fields were inferred vs explicit vs overridden in `inferred_fields`

**External dependency**: `boto3` → Bedrock Runtime → `invoke_model` (Claude) — only when primary input is natural language text.

**Prompt strategy**: A system prompt with a JSON schema definition forces the LLM to output only the structured fields. Temperature = 0 for deterministic extraction.

### Component 3: Architecture Evaluator (`evaluator.py`)

**Responsibility**: Instantiate the 3 catalog architectures with concrete configurations adapted to the user's requirements.

**Logic**:
- Load architecture catalog from `data/catalog.py` (Python dataclass definitions)
- For each architecture, compute concrete resource sizing:
  - Serverless: Lambda memory/concurrency from traffic, DynamoDB RCU/WCU from requests
  - ECS Fargate: task count from availability + traffic, vCPU/memory from budget
  - EKS: node count, pod replicas, RDS instance class from traffic + budget

### Component 4: Scorer (`scorer.py`)

**Responsibility**: Evaluate each instantiated architecture across 5 dimensions using deterministic rules.

**Sub-modules**:
- `cost_calculator.py`: Loads `data/pricing.yaml`, applies formulas per service
- `rules_engine.py`: Lookup tables for complexity, team fit, compliance fit
- `availability_calculator.py`: Composite SLA multiplication from `data/sla.yaml`

**No LLM involvement. No randomness. Same input → same output.**

### Component 5: ADR Generator (`adr_generator.py`)

**Responsibility**: Assemble evaluation results into a Nygard-format ADR markdown document.

**Template approach**: Python string templating (f-strings or `textwrap.dedent`) — no Jinja2 dependency needed for this scope.

**Implementation note**: The ADR template is implemented as inline Python functions (f-strings), not as a separate `.md` template file. The rendering logic lives in `src/adr_generator.py` across `_render_title`, `_render_status`, `_render_context`, `_render_decision`, `_render_consequences`, and `_render_metadata`. This was a deliberate choice for this project's scope; see the file tree note below.

**Recommendation logic** (deterministic):
1. Eliminate options where team_fit == "Poor"
2. Among remaining, filter by budget compliance (cost ≤ budget_monthly_usd)
3. Among budget-compliant options, filter by availability compliance (availability_pct ≥ availability_target)
4. If the availability-filtered set is non-empty → prefer lowest operational complexity, tie-break by lowest cost
5. If the availability-filtered set is empty BUT budget-compliant options exist → recommend the option with highest composite availability among budget-compliant options; annotate in Consequences that no option meets the availability target
6. If no option meets budget → recommend cheapest overall (ignoring budget), note budget overflow in consequences
7. If all options were eliminated by team_fit → recommend the option with lowest complexity among all, note team skill gap risk in consequences

### Component 6: Handoff Generator (`handoff_generator.py`)

**Responsibility**: Produce a Kiro-compatible `requirements.md` in EARS notation for the confirmed architecture.

**Template**: Each architecture in the catalog has a pre-written set of EARS requirement templates that get populated with concrete values (region, budget, availability, team constraints).

**Implementation note**: As with the ADR Generator, these EARS templates are implemented as inline Python functions (f-strings), not as separate `.md` template files. The rendering logic lives in `src/handoff_generator.py`, with one function per architecture: `_ears_serverless` (Option A), `_ears_ecs_fargate` (Option B), and `_ears_eks` (Option C) — matching the original one-template-per-architecture design, just as functions instead of files.

---

## Data Structures

### Core Types (`models.py`)

```python
from dataclasses import dataclass
from enum import Enum
from typing import Optional

class ContainerExperience(Enum):
    NONE = "none"
    BASIC = "basic"
    INTERMEDIATE = "intermediate"
    ADVANCED = "advanced"

class TeamFit(Enum):
    GOOD = "Good"
    ACCEPTABLE = "Acceptable"
    POOR = "Poor"

class Complexity(Enum):
    LOW = "Low"
    MEDIUM = "Medium"
    HIGH = "High"

@dataclass
class ProjectRequirements:
    """Extracted/inferred from user input."""
    original_input: str                    # verbatim user text
    traffic_rps_month: int                 # requests per month
    availability_target: float             # e.g., 99.9
    budget_monthly_usd: float              # monthly budget cap
    has_pii: bool                          # PII/sensitive data
    team_size: int                         # number of developers
    container_experience: ContainerExperience
    # Tracking which fields were inferred vs explicit
    inferred_fields: list[str]             # field names that used defaults

@dataclass
class ResourceSizing:
    """Concrete resource configuration for one architecture."""
    services: dict[str, dict]              # e.g., {"lambda": {"memory_mb": 512, "concurrency": 100}}

@dataclass
class CostBreakdown:
    """Per-service cost breakdown."""
    items: dict[str, float]                # e.g., {"Lambda": 45.20, "DynamoDB": 12.50}
    total_monthly_usd: float
    model_notes: list[str]                 # simplification disclaimers

@dataclass
class ScoredArchitecture:
    """Complete evaluation of one architecture option."""
    id: str                                # "A", "B", "C"
    name: str                              # "Serverless", etc.
    services: list[str]                    # component list
    sizing: ResourceSizing
    cost: CostBreakdown
    complexity: Complexity
    complexity_justification: str
    availability_pct: float
    team_fit: TeamFit
    team_fit_justification: str
    compliance_fit: TeamFit                # reuses Good/Acceptable/Poor
    compliance_fit_justification: str

@dataclass
class Recommendation:
    """The agent's recommendation with reasoning."""
    recommended_id: str                    # "A", "B", or "C"
    justification: str
    eliminated: list[tuple[str, str]]      # [(id, reason), ...]

@dataclass
class ADRDocument:
    """Complete ADR ready for markdown rendering."""
    title: str
    status: str                            # "Proposed" | "Accepted" | "Rejected"
    context_original_requirement: str
    context_extracted_fields: ProjectRequirements
    context_assumptions: list[tuple[str, str]]  # [(field, rationale)]
    options: list[ScoredArchitecture]
    decision: Recommendation
    consequences_positive: list[str]
    consequences_negative: list[str]
    consequences_risks: list[str]
```

### Static Data Files

```
data/
├── pricing.yaml          # AWS service prices (us-east-1), with dates and source URLs
├── sla.yaml              # AWS service SLA percentages
└── catalog.py            # Architecture definitions (dataclasses with sizing formulas)
```

**pricing.yaml structure**:
```yaml
meta:
  region: us-east-1
  last_verified: "2026-07-20"
  source: "https://aws.amazon.com/pricing/"

services:
  lambda:
    request_cost_per_million: 0.20
    gb_second_cost: 0.0000166667
    free_tier_requests: 1000000
    free_tier_gb_seconds: 400000
    source_url: "https://aws.amazon.com/lambda/pricing/"

  api_gateway:
    rest_api_cost_per_million: 3.50
    source_url: "https://aws.amazon.com/api-gateway/pricing/"

  dynamodb:
    wcu_cost_per_million: 1.25
    rcu_cost_per_million: 0.25
    storage_gb_month: 0.25
    source_url: "https://aws.amazon.com/dynamodb/pricing/"

  ecs_fargate:
    vcpu_per_hour: 0.04048
    gb_memory_per_hour: 0.004445
    source_url: "https://aws.amazon.com/fargate/pricing/"

  alb:
    hourly: 0.0225
    lcu_hour: 0.008
    source_url: "https://aws.amazon.com/elasticloadbalancing/pricing/"

  aurora_serverless_v2:
    acu_hour: 0.12
    storage_gb_month: 0.10
    io_per_million: 0.20
    source_url: "https://aws.amazon.com/rds/aurora/pricing/"

  eks:
    cluster_hour: 0.10
    source_url: "https://aws.amazon.com/eks/pricing/"

  rds_aurora:
    db_r6g_large_hour: 0.260
    storage_gb_month: 0.10
    io_per_million: 0.20
    source_url: "https://aws.amazon.com/rds/aurora/pricing/"
```

**sla.yaml structure**:
```yaml
services:
  api_gateway: 99.95
  lambda: 99.95
  dynamodb: 99.999
  alb: 99.99
  ecs_fargate: 99.99
  aurora: 99.99
  eks: 99.95
  rds_aurora: 99.99
```

---

## Sequence Diagram: Full Pipeline (Natural Language Input)

```mermaid
sequenceDiagram
    participant User
    participant CLI
    participant Extractor
    participant Bedrock as Amazon Bedrock (Claude)
    participant Evaluator
    participant Scorer
    participant ADRGen as ADR Generator
    participant HandoffGen as Handoff Generator

    User->>CLI: arch-agent "necesito una API de pagos..."
    CLI->>CLI: detect input type (not JSON → NL mode)
    CLI->>Extractor: extract(raw_input)
    Extractor->>Bedrock: invoke_model(extraction_prompt + user_input)
    Bedrock-->>Extractor: structured JSON response
    Extractor->>Extractor: apply defaults for missing fields
    Extractor-->>CLI: ProjectRequirements

    CLI->>User: display extracted fields, ask confirmation
    User->>CLI: confirm

    CLI->>Evaluator: evaluate(requirements, catalog)
    Evaluator->>Evaluator: size resources for each architecture
    Evaluator-->>CLI: list[InstantiatedArchitecture]

    CLI->>Scorer: score(instantiated_architectures, requirements)
    Scorer->>Scorer: calculate costs (pricing.yaml)
    Scorer->>Scorer: apply complexity table
    Scorer->>Scorer: calculate composite SLAs
    Scorer->>Scorer: apply team fit matrix
    Scorer->>Scorer: apply compliance fit rules
    Scorer->>Scorer: determine recommendation
    Scorer-->>CLI: list[ScoredArchitecture] + Recommendation

    CLI->>ADRGen: generate(requirements, scored_options, recommendation)
    ADRGen-->>CLI: ADRDocument (status="Proposed")

    CLI->>CLI: render ADR to markdown, display to user
    CLI->>User: "Recommend Option A. Confirm / Change / Abort?"
    User->>CLI: confirm

    CLI->>CLI: update ADR status → "Accepted"
    CLI->>HandoffGen: generate(confirmed_option, requirements)
    HandoffGen-->>CLI: requirements.md (EARS notation)

    CLI->>CLI: write ADR to output/adr-<ts>.md
    CLI->>CLI: write handoff to .kiro/specs/<name>/requirements.md
    CLI->>User: "Done. Run: kiro-cli /spec run <name>"
```

---

## Sequence Diagram: JSON-Only Input (Offline Mode)

```mermaid
sequenceDiagram
    participant User
    participant CLI
    participant Extractor
    participant Evaluator
    participant Scorer
    participant ADRGen as ADR Generator
    participant HandoffGen as Handoff Generator

    User->>CLI: arch-agent --input-file request.json
    CLI->>CLI: detect input type (valid JSON → offline mode)
    CLI->>Extractor: extract(json_input)
    Extractor->>Extractor: parse JSON, validate fields, apply defaults
    Note over Extractor: NO network call
    Extractor-->>CLI: ProjectRequirements

    CLI->>User: display extracted fields, ask confirmation
    User->>CLI: confirm

    CLI->>Evaluator: evaluate(requirements, catalog)
    Evaluator-->>CLI: instantiated architectures

    CLI->>Scorer: score(architectures, requirements)
    Scorer-->>CLI: scored options + recommendation

    CLI->>ADRGen: generate(all data)
    ADRGen-->>CLI: ADR markdown

    CLI->>User: display + confirm
    User->>CLI: confirm

    CLI->>HandoffGen: generate(confirmed)
    HandoffGen-->>CLI: requirements.md

    CLI->>User: "Done. Run: kiro-cli /spec run <name>"
```

---

## Sequence Diagram: User Overrides Recommendation

```mermaid
sequenceDiagram
    participant User
    participant CLI
    participant ADRGen as ADR Generator
    participant HandoffGen as Handoff Generator

    Note over CLI: ...after scoring completes...
    CLI->>User: "Recommend Option A (Serverless). Confirm / Change / Abort?"
    User->>CLI: "B" (selects ECS Fargate instead)

    CLI->>ADRGen: update_decision(option="B", diverges_from_recommendation=true)
    ADRGen->>ADRGen: update Decision section with user's choice + note
    ADRGen-->>CLI: updated ADR (status="Accepted")

    CLI->>HandoffGen: generate(option_B, requirements)
    HandoffGen-->>CLI: requirements.md for ECS Fargate

    CLI->>User: "Done. Run: kiro-cli /spec run <name>"
```

---

## Directory Structure

```
architecture-intelligence-agent/
├── README.md
├── pyproject.toml                    # Python project config (dependencies: boto3, pyyaml)
├── src/
│   ├── __init__.py
│   ├── cli.py                        # Entry point, arg parsing, orchestration
│   ├── extractor.py                  # Phase 1: NL → structured requirements
│   ├── evaluator.py                  # Phase 2: Catalog instantiation
│   ├── scorer.py                     # Phase 3: Multi-dimensional scoring
│   ├── cost_calculator.py            # Sub-module: cost formulas
│   ├── availability_calculator.py    # Sub-module: composite SLA
│   ├── rules_engine.py              # Sub-module: team fit + compliance fit tables
│   ├── recommendation_engine.py     # Sub-module: deterministic recommendation logic
│   ├── adr_generator.py             # Phase 4: ADR markdown generation
│   ├── handoff_generator.py         # Phase 5: EARS requirements.md generation
│   └── models.py                    # All dataclasses and enums
├── data/
│   ├── pricing.yaml                 # Static AWS pricing (us-east-1)
│   ├── sla.yaml                     # AWS service SLAs
│   └── catalog.py                   # Architecture definitions + sizing formulas
├── templates/                        # NOT USED in the current implementation.
│                                      # ADR and handoff templates are implemented inline
│                                      # as Python f-strings in adr_generator.py and
│                                      # handoff_generator.py (see Component 5/6 notes above).
├── tests/
│   ├── test_extractor.py
│   ├── test_evaluator.py
│   ├── test_scorer.py
│   ├── test_cost_calculator.py
│   ├── test_adr_generator.py
│   ├── test_handoff_generator.py
│   └── fixtures/
│       ├── sample_input_nl.txt
│       ├── sample_input.json
│       └── expected_adr.md
└── output/                           # Generated artifacts (gitignored)
    └── .gitkeep
```

---

## Key Design Decisions

### D1: Pipeline over Agent Loop
The system is a **linear pipeline**, not an agent loop. Each phase transforms data and passes it forward. No phase calls back to a previous phase. This makes the system predictable, testable, and debuggable.

### D2: LLM Isolation
The LLM is confined to a single module (`extractor.py`) with a clear contract: text in → `ProjectRequirements` out. If the LLM fails or returns malformed JSON, the system fails fast with a clear error. The LLM is never used for scoring, evaluation, or generation — those are deterministic.

### D3: Static Data over API Calls
Pricing and SLA data are YAML files in the repo. This makes the system:
- Reproducible (same input → same output regardless of when you run it)
- Auditable (git blame on pricing changes)
- Offline-capable (JSON input mode)
- Testable (no mocking of external services for 4 of 5 phases)

### D4: Templates over LLM Generation for ADR/Handoff
The ADR and handoff documents are assembled from templates with variable substitution, not generated by an LLM. This guarantees:
- Consistent format every time
- No hallucinated content in the ADR
- Deterministic output (critical for the "verifiable" requirement)

### D5: Recommendation as Elimination + Priority
The recommendation logic is a 7-step elimination algorithm: (1) remove Poor team fit, (2) filter by budget, (3) filter by availability, (4) select by lowest complexity + cost tie-break. Steps 5-7 handle degraded cases (no availability match, no budget match, all eliminated) by selecting the least-bad option and documenting the shortfall in Consequences. Not a weighted scoring system, not an LLM judgment. Fully traceable and deterministic.

---

## Error Handling Strategy

| Phase | Failure Mode | Behavior |
|---|---|---|
| Extractor (LLM) | Bedrock unreachable | Exit with error: "Cannot reach Amazon Bedrock. Use --input-file with JSON to run offline." |
| Extractor (LLM) | Malformed LLM response | Retry once with temperature=0. If still malformed, exit with error showing raw response. |
| Extractor (JSON) | Invalid JSON schema | Exit with error listing missing/invalid fields. |
| Evaluator | Catalog load failure | Exit with error (this indicates a code bug, not a user error). |
| Scorer | Pricing data missing | Exit with error identifying the missing service in pricing.yaml. |
| ADR Generator | Template rendering | Exit with error (code bug). |
| Handoff Generator | Template rendering | Exit with error (code bug). |
| Confirmation gate | User aborts | Save ADR with "Rejected" status, exit code 0. |

---

## Dependencies (Minimal)

```toml
[project]
name = "arch-agent"
version = "0.1.0"
requires-python = ">=3.11"
dependencies = [
    "boto3>=1.34.0",      # Amazon Bedrock access (only for NL mode)
    "pyyaml>=6.0",        # Load pricing.yaml and sla.yaml
]

[project.optional-dependencies]
dev = [
    "pytest>=8.0",
    "pytest-cov>=5.0",
]

[project.scripts]
arch-agent = "src.cli:main"
```

---

## Testing Strategy

| Layer | What | How |
|---|---|---|
| Unit | Cost calculator formulas | pytest with known inputs → expected USD values |
| Unit | Team fit matrix | Exhaustive test of all 6 rows × 3 architectures |
| Unit | Compliance fit rules | Test PII=true and PII=false for each architecture |
| Unit | Availability calculator | Known SLA products verified by hand |
| Unit | Recommendation engine | Test elimination + priority logic with edge cases |
| Integration | Full pipeline (JSON mode) | End-to-end with fixture JSON → verify ADR + handoff output |
| Integration | Full pipeline (NL mode) | Requires Bedrock access; marked as `@pytest.mark.integration` |
| Snapshot | ADR output format | Compare generated ADR against expected markdown fixture |
| Snapshot | Handoff output format | Compare generated requirements.md against expected fixture |
