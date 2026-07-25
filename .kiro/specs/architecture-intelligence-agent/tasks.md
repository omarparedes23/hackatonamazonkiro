# Tasks: Architecture Intelligence Agent

## Implementation Plan

Tasks are ordered by dependency. Each task produces a testable, verifiable artifact. Tasks within the same wave can be executed in parallel.

---

## Wave 1: Foundation (no dependencies)

### Task 1: Project Scaffolding & Configuration
- [ ] Create directory structure per design.md
- [ ] Create `pyproject.toml` with dependencies (`boto3>=1.34.0`, `pyyaml>=6.0`, dev deps: `pytest>=8.0`, `pytest-cov>=5.0`)
- [ ] Create `src/__init__.py`
- [ ] Create `output/.gitkeep` and add `output/` to `.gitignore`
- [ ] Create empty module files: `cli.py`, `extractor.py`, `evaluator.py`, `scorer.py`, `cost_calculator.py`, `availability_calculator.py`, `rules_engine.py`, `recommendation_engine.py`, `adr_generator.py`, `handoff_generator.py`, `models.py`

**Verification**: `pip install -e .` succeeds. `arch-agent --help` runs without import errors (can show placeholder help text).

---

### Task 2: Data Models (`models.py`)
- [ ] Implement `ContainerExperience` enum (none, basic, intermediate, advanced)
- [ ] Implement `TeamFit` enum (Good, Acceptable, Poor)
- [ ] Implement `Complexity` enum (Low, Medium, High)
- [ ] Implement `ProjectRequirements` dataclass with all fields + `inferred_fields` tracking
- [ ] Implement `ResourceSizing` dataclass
- [ ] Implement `CostBreakdown` dataclass
- [ ] Implement `ScoredArchitecture` dataclass
- [ ] Implement `Recommendation` dataclass
- [ ] Implement `ADRDocument` dataclass

**Verification**: `pytest tests/test_models.py` — instantiate all dataclasses with sample data, verify field access and enum values.

---

### Task 3: Static Pricing Data (`data/pricing.yaml`)
- [ ] Research current us-east-1 prices for: Lambda, API Gateway, DynamoDB, ECS Fargate, ALB, Aurora Serverless v2, EKS, RDS Aurora (db.r6g.large)
- [ ] Create `data/pricing.yaml` with structure per design.md (meta.region, meta.last_verified, meta.source, services.*)
- [ ] Add source_url for each service price point
- [ ] Create `data/sla.yaml` with SLA percentages per service

**Verification**: YAML loads without error. Every service referenced by the catalog has a pricing entry and an SLA entry.

---

### Task 4: Architecture Catalog (`data/catalog.py`)
- [ ] Define `ArchitectureTemplate` dataclass (id, name, services list, sizing_formula callable, description)
- [ ] Implement Option A: Serverless (API Gateway + Lambda + DynamoDB) with sizing logic (Lambda memory/concurrency from traffic, DynamoDB RCU/WCU from requests)
- [ ] Implement Option B: ECS Fargate (ALB + Fargate + Aurora Serverless v2) with sizing logic (task count from availability + traffic, vCPU/memory from budget)
- [ ] Implement Option C: EKS (EKS + RDS Aurora db.r6g.large) with sizing logic (node count, pod replicas from traffic, RDS instance from budget)
- [ ] Ensure adding Option D only requires appending to the catalog list

**Verification**: `pytest tests/test_catalog.py` — each template instantiates with sample `ProjectRequirements` and produces valid `ResourceSizing`.

---

## Wave 2: Core Calculation Modules (depends on Wave 1)

### Task 5: Cost Calculator (`cost_calculator.py`)
- [ ] Implement `load_pricing(path)` → dict
- [ ] Implement `calculate_cost(architecture_id, sizing, pricing_data)` → `CostBreakdown`
- [ ] Implement per-service formulas:
  - Lambda: (requests - free_tier) × request_cost + gb_seconds × gb_second_cost
  - API Gateway: requests × cost_per_million
  - DynamoDB: WCU × wcu_cost + RCU × rcu_cost + storage × storage_cost
  - Fargate: tasks × vcpu × vcpu_cost × hours + tasks × memory × memory_cost × hours
  - ALB: hourly × 730 + LCU estimate
  - Aurora Serverless v2: ACU × acu_cost × hours + storage + IO
  - EKS: cluster_cost × 730 + Fargate costs for pods
  - RDS Aurora: instance_hour × 730 + storage + IO
- [ ] Add model_notes to output documenting simplifications

**Verification**: `pytest tests/test_cost_calculator.py` — known inputs produce hand-calculated expected costs. Test each architecture type independently.

---

### Task 6: Availability Calculator (`availability_calculator.py`)
- [ ] Implement `load_slas(path)` → dict
- [ ] Implement `calculate_availability(services_list, sla_data)` → float
- [ ] Composite formula: product of individual SLAs (e.g., 0.9995 × 0.9995 = 0.9990)

**Verification**: `pytest tests/test_availability_calculator.py` — API GW (99.95%) × Lambda (99.95%) = 99.90%. All 3 architectures produce expected composite values.

---

### Task 7: Rules Engine (`rules_engine.py`)
- [ ] Implement `get_operational_complexity(architecture_id)` → `(Complexity, justification_str)`
- [ ] Implement `get_team_fit(architecture_id, experience, team_size)` → `(TeamFit, justification_str)`
- [ ] Implement `get_compliance_fit(architecture_id, has_pii)` → `(TeamFit, justification_str)`
- [ ] Hardcode lookup tables per AC-4.4, AC-4.6, AC-4.7

**Verification**: `pytest tests/test_rules_engine.py` — exhaustive test of all matrix cells (6 experience×size combos × 3 architectures = 18 team_fit tests, 3×2 = 6 compliance tests, 3 complexity tests). 100% table coverage.

---

## Wave 3: Orchestration Modules (depends on Wave 2)

### Task 8: Recommendation Engine (`recommendation_engine.py`)
- [ ] Implement 7-step elimination algorithm per design.md:
  1. Eliminate team_fit == "Poor"
  2. Filter by budget (cost ≤ budget)
  3. Filter by availability (availability ≥ target)
  4. Non-empty set → lowest complexity, tie-break lowest cost
  5. Empty availability set, non-empty budget set → highest availability, annotate gap
  6. Empty budget set → cheapest overall, annotate overflow
  7. All eliminated by team_fit → lowest complexity overall, annotate skill gap
- [ ] Return `Recommendation` with justification string and eliminated list

**Verification**: `pytest tests/test_recommendation_engine.py` — test each of the 7 paths with crafted inputs. Verify justification text contains expected keywords.

---

### Task 9: Scorer Integration (`scorer.py`)
- [ ] Implement `score(instantiated_architectures, requirements)` → `(list[ScoredArchitecture], Recommendation)`
- [ ] Orchestrate: cost_calculator + availability_calculator + rules_engine for each option
- [ ] Pass scored options to recommendation_engine
- [ ] Return combined result

**Verification**: `pytest tests/test_scorer.py` — end-to-end scoring with fixture `ProjectRequirements` produces consistent `ScoredArchitecture` list.

---

### Task 10: Evaluator (`evaluator.py`)
- [ ] Implement `evaluate(requirements, catalog)` → list of instantiated architectures (id, name, services, sizing)
- [ ] For each catalog entry, call its sizing_formula with the user's requirements
- [ ] Return list ready for scorer

**Verification**: `pytest tests/test_evaluator.py` — sample requirements produce 3 instantiated architectures with non-zero sizing values.

---

## Wave 4: Output Generation (depends on Wave 3)

### Task 11: ADR Generator (`adr_generator.py`)
- [ ] Create `templates/adr_template.md` skeleton with Nygard sections
- [ ] Implement `generate_adr(requirements, scored_options, recommendation)` → `ADRDocument`
- [ ] Implement `render_adr(adr_document)` → markdown string
- [ ] Include in Context: original requirement verbatim, extracted fields table, Assumptions list, Options Evaluated with pros/cons/cost breakdown
- [ ] Include in Decision: recommended option + justification
- [ ] Include in Consequences: positive, negative, risks
- [ ] Set Status = "Proposed"
- [ ] Implement `update_adr_status(adr_document, new_status, user_override_note=None)` → updated ADRDocument

**Verification**: `pytest tests/test_adr_generator.py` — generate ADR from fixture data, verify all sections present, verify markdown renders valid, snapshot test against `tests/fixtures/expected_adr.md`.

---

### Task 12: Handoff Generator (`handoff_generator.py`)
- [ ] Create `templates/handoff/serverless.md` — EARS requirements template for Option A
- [ ] Create `templates/handoff/ecs_fargate.md` — EARS requirements template for Option B
- [ ] Create `templates/handoff/eks.md` — EARS requirements template for Option C
- [ ] Implement `generate_handoff(confirmed_option, requirements)` → markdown string
- [ ] Include context preamble with original functional intent
- [ ] Include constraints: budget ceiling, availability target, region, compliance, team skills
- [ ] Each EARS requirement uses concrete values from the confirmed option

**Verification**: `pytest tests/test_handoff_generator.py` — each template renders valid EARS notation, contains expected constraints, snapshot test against fixture.

---

## Wave 5: Extractor + CLI (depends on Wave 4)

### Task 13: Requirements Extractor (`extractor.py`)
- [ ] Implement `detect_input_type(raw_input)` → "complete_json" | "natural_language"
- [ ] Implement `parse_json_input(raw_input)` → `ProjectRequirements` (validate schema, apply defaults)
- [ ] Implement `extract_via_llm(raw_input)` → `ProjectRequirements`:
  - Build system prompt with JSON schema definition
  - Call `boto3.client('bedrock-runtime').invoke_model()` with Claude
  - Parse response, validate against schema
  - Retry once on malformed response (temperature=0)
- [ ] Implement `apply_overrides(requirements, overrides_dict)` → `ProjectRequirements`
- [ ] Implement `apply_defaults(requirements)` → `ProjectRequirements` (fill missing with conservative values per AC-1.2)

**Verification**:
- `pytest tests/test_extractor.py` — test JSON path (no network), test defaults application, test override merge logic
- `pytest tests/test_extractor.py -m integration` — test LLM path with real Bedrock call (requires credentials)

---

### Task 14: CLI Entry Point (`cli.py`)
- [ ] Implement argument parsing (positional arg, `--input-file`, `--overrides`, `--output-dir`, `--spec-name`, `--skip-confirmation`, stdin detection)
- [ ] Implement input reading logic (arg > file > stdin)
- [ ] Implement progress display (phase indicators: extracting → evaluating → scoring → generating ADR → awaiting confirmation → generating handoff)
- [ ] Implement confirmation gate:
  - Display ADR summary
  - Prompt: confirm recommended / select different (A/B/C) / abort
  - Handle `--skip-confirmation` flag
- [ ] Implement output writing:
  - ADR → `{output_dir}/adr-{timestamp}.md`
  - Handoff → `{output_dir}/.kiro/specs/{spec_name}/requirements.md` or `{output_dir}/requirements.md`
- [ ] Implement error handling per phase with clear messages and non-zero exit codes
- [ ] Display final command: `kiro-cli /spec run {spec_name}`
- [ ] Wire `main()` as entrypoint in `pyproject.toml`

**Verification**: Manual end-to-end test:
1. `arch-agent --input-file tests/fixtures/sample_input.json --skip-confirmation` → produces ADR + handoff
2. `echo "necesito una API de pagos con alta disponibilidad" | arch-agent --overrides '{"budget_monthly_usd": 200}'` → produces ADR + handoff (requires Bedrock)

---

## Wave 6: Integration Testing & Polish (depends on Wave 5)

### Task 15: End-to-End Integration Tests
- [ ] Create `tests/fixtures/sample_input.json` (complete JSON, no LLM needed)
- [ ] Create `tests/fixtures/sample_input_nl.txt` (natural language for integration test)
- [ ] Create `tests/fixtures/expected_adr.md` (snapshot for Option A recommendation)
- [ ] Implement `tests/test_integration.py`:
  - Test full pipeline JSON mode: input → ADR matches expected structure
  - Test full pipeline JSON mode: handoff contains EARS notation
  - Test abort flow: ADR saved with "Rejected", no handoff generated
  - Test override flow: NL + overrides produces merged requirements
- [ ] Implement `tests/test_integration_bedrock.py` (marked `@pytest.mark.integration`):
  - Test full pipeline NL mode with real Bedrock call

**Verification**: `pytest tests/test_integration.py` passes (no network). `pytest -m integration` passes (with Bedrock credentials).

---

### Task 16: README & Demo Script
- [ ] Write `README.md`:
  - Project description and hackathon context
  - Architecture diagram (text-based from design.md)
  - Installation instructions (`pip install -e .`)
  - Usage examples (NL mode, JSON mode, overrides, abort)
  - How it complements Kiro (not competes)
  - Known limitations
  - Pricing data sources and last-verified dates
- [ ] Create `demo/run_demo.sh` script that executes the JSON-mode demo end-to-end without Bedrock (reproducible)
- [ ] Create `demo/run_demo_nl.sh` script that executes the NL-mode demo with Bedrock (for live demo, with fallback note)

**Verification**: `demo/run_demo.sh` executes cleanly, produces ADR and handoff files in `output/`.

---

## Dependency Graph Summary

```
Wave 1 (parallel):  Task 1, Task 2, Task 3, Task 4
                         │
Wave 2 (parallel):  Task 5, Task 6, Task 7
                         │
Wave 3 (parallel):  Task 8, Task 9, Task 10
                         │
Wave 4 (parallel):  Task 11, Task 12
                         │
Wave 5 (parallel):  Task 13, Task 14
                         │
Wave 6 (parallel):  Task 15, Task 16
```

**Total: 16 tasks, 6 waves. Critical path: 6 sequential steps.**

---

## Estimated Effort (Hackathon Context)

| Wave | Tasks | Estimated Time | Notes |
|---|---|---|---|
| 1 | Scaffolding, Models, Data, Catalog | 2-3 hours | Mostly data entry + research for pricing |
| 2 | Cost, Availability, Rules | 2-3 hours | Formula implementation + exhaustive tests |
| 3 | Recommendation, Scorer, Evaluator | 1-2 hours | Orchestration, logic already defined |
| 4 | ADR Generator, Handoff Generator | 2-3 hours | Template creation + rendering |
| 5 | Extractor, CLI | 2-3 hours | Bedrock integration + arg parsing |
| 6 | Integration tests, README, Demo | 1-2 hours | Polish and verification |

**Total estimated: 10-16 hours** (single developer, with Kiro assistance for boilerplate).
