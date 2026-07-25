# Architecture Intelligence Agent

> Evaluates AWS architecture patterns BEFORE infrastructure generation.
> Built for the **Hackathon IA Masivo Online AWS (con Kiro)**.

## What it does

Given a business requirement in natural language, this agent:

1. **Extracts** structured fields (traffic, budget, availability, PII, team size/experience)
2. **Evaluates** 3 fixed AWS architecture patterns against your case
3. **Scores** each option with explicit, auditable trade-offs (cost, complexity, availability, team fit, compliance)
4. **Produces** an Architecture Decision Record (ADR) with a recommendation
5. **Generates** a Kiro-compatible `requirements.md` for handoff

## How it complements Kiro

This agent operates **upstream** of Kiro:

| This Agent | Kiro |
|---|---|
| Decides WHICH architecture | Decides HOW to implement it |
| Compares 3 alternatives with costs | Generates 1 design without cost estimation |
| Produces ADR explaining WHY | Produces design.md explaining WHAT |
| Outputs requirements.md for Kiro | Consumes requirements.md as input |

**It never generates infrastructure itself** -- it only decides and documents.

## Quick Start

```bash
# Install
pip install -e .

# Run with JSON input (offline, no AWS credentials needed)
arch-agent --input-file tests/fixtures/sample_input.json --skip-confirmation

# Run with natural language (requires AWS credentials for Bedrock)
arch-agent "necesito una API de pagos con alta disponibilidad, presupuesto ajustado"

# Run with overrides
arch-agent "I need a REST API for user management" --overrides '{"budget_monthly_usd": 200, "has_pii": true}'
```

## Architecture

```
User Input (NL or JSON)
    |
    v
[Extractor] --- LLM (Bedrock Claude) --- only if NL input
    |
    v
[Evaluator] --- sizes 3 architectures from static catalog
    |
    v
[Scorer] --- cost (pricing.yaml) + availability (sla.yaml) + rules (deterministic tables)
    |
    v
[Recommendation Engine] --- 7-step elimination algorithm
    |
    v
[ADR Generator] --- Michael Nygard format markdown
    |
    v
[Handoff Generator] --- EARS notation requirements.md for Kiro
```

All phases after the Extractor are **deterministic**: same input always produces same output.

## The 3 Architecture Options

| Option | Stack | Best for |
|---|---|---|
| A) Serverless | API Gateway + Lambda + DynamoDB | Variable traffic, small teams, low budget |
| B) Managed Containers | ALB + ECS Fargate + Aurora Serverless v2 | Steady traffic, medium teams, balanced control |
| C) Enterprise Kubernetes | ALB + EKS + Fargate Pods + RDS Aurora | Large teams with K8s expertise, max control |

## Scoring Dimensions

All scoring is rule-based and transparent -- no opaque "87/100" scores:

- **Cost**: USD breakdown per service (from verified static pricing table)
- **Availability**: Composite SLA % (product of individual service SLAs)
- **Complexity**: Low/Medium/High (fixed table per architecture)
- **Team Fit**: Good/Acceptable/Poor (matrix: experience x team size x architecture)
- **Compliance**: Good/Acceptable (rules based on PII presence)

## CLI Usage

```
arch-agent "requirement"                         # NL input
arch-agent --input-file request.json             # JSON input (offline)
arch-agent --input-file req.txt --overrides o.json  # NL + overrides
arch-agent ... --output-dir ./my-output          # custom output path
arch-agent ... --spec-name my-api                # custom spec name
arch-agent ... --skip-confirmation               # auto-accept (CI/testing)
```

## Output Files

```
output/
  adr-<timestamp>.md                    # Architecture Decision Record
  .kiro/specs/<name>/requirements.md    # Handoff for Kiro
```

## Pricing Data

All costs use a **static pricing table** (`data/pricing.yaml`) verified against AWS pricing pages:

- Region: us-east-1
- Last verified: 2026-07-24
- Every price point has a `source_url` linking to the official AWS pricing page
- No AWS Pricing API calls at runtime

## Known Limitations

1. Cost model is simplified (requests, transfer, storage, compute-hours). Does not include NAT Gateway, CloudWatch, cross-AZ traffic, backups, or reserved pricing.
2. Pricing is static and may drift. Check `data/pricing.yaml` for last-verified date.
3. Region fixed to us-east-1.
4. Catalog limited to 3 architecture patterns.
5. NL extraction requires Amazon Bedrock access (Claude). JSON mode works fully offline.

## Development

```bash
# Install dev dependencies
pip install -e ".[dev]"

# Run tests (no network required)
pytest tests/test_integration.py -v

# Run with coverage
pytest --cov=src tests/
```

## Demo

```bash
# Offline demo (always works, no AWS credentials)
python demo/run_demo.py

# Pre-generated output available in demo/pre_generated/ as fallback
```

## Tech Stack

- Python 3.11+
- boto3 (Amazon Bedrock - only for NL extraction)
- pyyaml (static data loading)
- pytest (testing)

No frameworks. No LLM in scoring. No network calls except Bedrock for NL input.

## License

MIT
