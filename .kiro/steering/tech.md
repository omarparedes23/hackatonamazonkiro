---
inclusion: always
---

# Technology Stack

## Language

- **Python 3.11+** (required for modern type hints: `list[str]`, `tuple[str, str]`, `|` union syntax)

## Dependencies (minimal by design)

| Package | Version | Purpose | Used in |
|---|---|---|---|
| `boto3` | >=1.34.0 | Amazon Bedrock API access (Claude) | `extractor.py` ONLY |
| `pyyaml` | >=6.0.1 | Load `pricing.yaml` and `sla.yaml` | `cost_calculator.py`, `availability_calculator.py` |

## Dev dependencies

| Package | Version | Purpose |
|---|---|---|
| `pytest` | >=8.0.0 | Testing |
| `pytest-cov` | >=5.0.0 | Coverage reporting |

## Explicit non-dependencies

Do NOT introduce:
- `jinja2` — use f-strings and `textwrap.dedent` for template rendering
- `click` or `typer` — use `argparse` from stdlib for CLI
- `pydantic` — use `dataclasses` from stdlib for data models
- `requests` or `httpx` — no HTTP calls except via boto3
- Any LLM framework (langchain, llama-index, etc.) — direct boto3 calls only

## Runtime

- CLI entry point: `arch-agent` (via `pyproject.toml [project.scripts]`)
- No web server, no API, no daemon — single invocation, pipeline completes, process exits

## Project structure

```
src/           → application code (all modules)
data/          → static YAML data files + catalog.py
templates/     → markdown templates for ADR and handoff
tests/         → pytest tests + fixtures
demo/          → demo scripts and pre-generated output
output/        → generated artifacts (gitignored)
```
