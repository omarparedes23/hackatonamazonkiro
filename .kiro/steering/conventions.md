---
inclusion: always
---

# Conventions & Hard Rules

These rules apply to EVERY task in the project. Violating any of them is a bug.

## Rule 1: LLM Isolation

The LLM (Amazon Bedrock / Claude) is ONLY called from `src/extractor.py`.

- No other module may import `boto3`, call `invoke_model`, or use any LLM/AI API
- The evaluator, scorer, rules engine, recommendation engine, ADR generator, and handoff generator are 100% deterministic
- If you're tempted to use an LLM for scoring, formatting, or generation — stop. Use lookup tables, formulas, or string templates instead.

## Rule 2: No Opaque Numeric Scores

Never output scores like "87/100", "4.2/5", or weighted aggregates.

- Cost is expressed as USD with per-service breakdown
- Availability is a percentage derived from SLA multiplication
- Complexity, team fit, and compliance fit use qualitative values (Low/Medium/High or Good/Acceptable/Poor) with explicit justification text
- The justification must cite the specific rule or data that produced it

## Rule 3: Static Pricing and SLA Data

All pricing and SLA data lives in `data/pricing.yaml` and `data/sla.yaml`.

- These files are NEVER generated at runtime
- No module may call AWS Pricing API, Cost Explorer, or any live pricing endpoint
- The `meta.last_verified` field in pricing.yaml must reflect the ACTUAL date someone verified the prices — not a placeholder
- Every price point must have a `source_url` pointing to the AWS pricing page

## Rule 4: Deterministic = Testable

Every module except `extractor.py` must satisfy: **same input → same output, always**.

- No `random`, no `datetime.now()` in scoring logic (timestamps are OK in filenames/output metadata)
- No environment-dependent behavior in evaluation/scoring
- Every lookup table, formula, and decision path must have a corresponding pytest case
- The recommendation engine's 7-step algorithm must have a test for EACH of the 7 paths

## Rule 5: Type Safety

- All function signatures use type hints
- All data structures are `@dataclass` from stdlib (not dicts)
- Enums for categorical values (`ContainerExperience`, `TeamFit`, `Complexity`)
- No `Any` types unless wrapping an external API response

## Rule 6: Error Messages

- Every error message must state: which phase failed, what went wrong, and what the user can do about it
- Never swallow exceptions silently
- Exit codes: 0 = success, 1 = error, 2 = user abort

## Rule 7: Output Format

- All generated files are valid UTF-8 markdown
- ADR follows Michael Nygard format exactly (Title, Status, Context, Decision, Consequences)
- Handoff requirements use EARS notation: "WHEN [condition] THE SYSTEM SHALL [behavior]"
- No HTML in markdown output

## Rule 8: Test Coverage Expectations

- Unit tests for every formula, lookup table, and decision path
- Integration test for the full pipeline in JSON-only mode (no network)
- Snapshot tests for ADR and handoff output format
- Tests marked `@pytest.mark.integration` for anything that hits Bedrock
