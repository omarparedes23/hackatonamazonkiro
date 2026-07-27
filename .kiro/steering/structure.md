---
inclusion: always
---

# Project Structure

## File Organization

```
D:\tempo\claudecode\cfhackaton\
├── .kiro/
│   ├── specs/architecture-intelligence-agent/
│   │   ├── requirements.md
│   │   ├── design.md
│   │   └── tasks.md
│   └── steering/
│       ├── product.md          ← you are here (contextually)
│       ├── tech.md
│       ├── conventions.md
│       └── structure.md
├── src/
│   ├── __init__.py
│   ├── cli.py                  ← entry point, orchestration
│   ├── extractor.py            ← Phase 1 (ONLY LLM user)
│   ├── evaluator.py            ← Phase 2
│   ├── scorer.py               ← Phase 3 orchestrator
│   ├── cost_calculator.py      ← Phase 3 sub-module
│   ├── availability_calculator.py ← Phase 3 sub-module
│   ├── rules_engine.py         ← Phase 3 sub-module
│   ├── recommendation_engine.py ← Phase 3 sub-module
│   ├── adr_generator.py        ← Phase 4
│   ├── handoff_generator.py    ← Phase 5
│   └── models.py               ← all dataclasses/enums
├── data/
│   ├── __init__.py
│   ├── pricing.yaml            ← static AWS prices (us-east-1)
│   ├── sla.yaml                ← static AWS SLAs
│   └── catalog.py              ← architecture definitions + sizing formulas
├── templates/
│   ├── adr_template.md
│   └── handoff/
│       ├── serverless.md
│       ├── ecs_fargate.md
│       └── eks.md
├── tests/
│   ├── __init__.py
│   ├── test_models.py
│   ├── test_cost_calculator.py
│   ├── test_availability_calculator.py
│   ├── test_rules_engine.py
│   ├── test_recommendation_engine.py
│   ├── test_evaluator.py
│   ├── test_scorer.py
│   ├── test_extractor.py
│   ├── test_adr_generator.py
│   ├── test_handoff_generator.py
│   ├── test_integration.py
│   └── fixtures/
│       ├── sample_input.json
│       ├── sample_input_nl.txt
│       └── expected_adr.md
├── demo/
│   ├── run_demo.sh             ← JSON mode (offline, reproducible)
│   ├── run_demo_nl.sh          ← NL mode (requires Bedrock)
│   └── pre_generated/          ← real output committed as fallback
│       ├── adr-demo.md
│       └── requirements-handoff.md
├── output/                     ← gitignored, runtime artifacts
│   └── .gitkeep
├── pyproject.toml
├── .gitignore
└── README.md
```

## Downstream Generated Infrastructure

When a spec under `.kiro/specs/<name>/` originates from an Architecture
Intelligence Agent handoff (it has a sibling ADR, or its `requirements.md`
references "Architecture Intelligence Agent" in the footer), the CDK
infrastructure generated for that spec MUST be placed in
`output/<spec-name>/infra/` — never at the repo root and never inside
`.kiro/specs/<name>/`.

Both the repo root and `.kiro/specs/` are tracked in git; this generated
infrastructure is disposable, per-run output, following the same convention
already documented above for `output/` (gitignored except `.gitkeep`).

## Naming Conventions

- **Modules**: snake_case, descriptive (`cost_calculator.py` not `calc.py`)
- **Classes/Dataclasses**: PascalCase (`ProjectRequirements`, `ScoredArchitecture`)
- **Enums**: PascalCase class, UPPER_CASE members for simple enums, TitleCase for string values
- **Functions**: snake_case, verb-first (`calculate_cost`, `get_team_fit`, `generate_adr`)
- **Test files**: `test_<module_name>.py`
- **Test functions**: `test_<what_is_being_tested>_<scenario>`

## Import Order

1. stdlib
2. third-party (`boto3`, `yaml`)
3. local (`from src.models import ...`)

Blank line between each group.

## Pipeline Data Flow

```
user input (str)
    → extractor.py → ProjectRequirements
    → evaluator.py → list[InstantiatedArchitecture]
    → scorer.py    → (list[ScoredArchitecture], Recommendation)
    → adr_generator.py → ADRDocument → markdown string
    → handoff_generator.py → markdown string (EARS)
```

Each phase takes typed input and produces typed output. No global state. No side effects except file I/O in cli.py.
