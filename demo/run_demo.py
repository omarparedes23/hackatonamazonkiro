"""Offline demo script - runs the full pipeline with JSON input (no AWS credentials needed).

Usage:
    python demo/run_demo.py
"""

import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.evaluator import evaluate
from src.extractor import parse_json_input
from src.scorer import score
from src.adr_generator import generate_adr, render_adr, update_adr_status
from src.handoff_generator import generate_handoff


def main():
    sys.stdout.reconfigure(encoding="utf-8")

    print("=" * 60)
    print("ARCHITECTURE INTELLIGENCE AGENT - DEMO (Offline Mode)")
    print("=" * 60)
    print()

    # Demo input: payment API with tight budget
    demo_input = '''{
        "traffic_rps_month": 2000000,
        "availability_target": 99.9,
        "budget_monthly_usd": 400,
        "has_pii": true,
        "team_size": 4,
        "container_experience": "basic"
    }'''

    print("[1/5] Extracting requirements from JSON input...")
    requirements = parse_json_input(demo_input)
    print(f"      Traffic: {requirements.traffic_rps_month:,} req/month")
    print(f"      Budget: ${requirements.budget_monthly_usd}/month")
    print(f"      Availability: {requirements.availability_target}%")
    print(f"      PII: {'Yes' if requirements.has_pii else 'No'}")
    print(f"      Team: {requirements.team_size} devs, {requirements.container_experience.value} experience")
    print()

    print("[2/5] Evaluating 3 architecture options...")
    instantiated = evaluate(requirements)
    for arch in instantiated:
        print(f"      {arch.id}) {arch.name}: {', '.join(arch.services)}")
    print()

    print("[3/5] Scoring options (cost + availability + rules)...")
    scored_options, recommendation = score(instantiated, requirements)
    print()
    for opt in scored_options:
        marker = " << RECOMMENDED" if opt.id == recommendation.recommended_id else ""
        print(f"      {opt.id}) {opt.name}{marker}")
        print(f"         Cost: ${opt.cost.total_monthly_usd}/month")
        for svc, amount in opt.cost.items.items():
            print(f"           - {svc}: ${amount}")
        print(f"         Availability: {opt.availability_pct}%")
        print(f"         Complexity: {opt.complexity.value}")
        print(f"         Team Fit: {opt.team_fit.value}")
        print(f"         Compliance: {opt.compliance_fit.value}")
        print()

    print(f"[4/5] Generating ADR (recommendation: Option {recommendation.recommended_id})...")
    print(f"      Justification: {recommendation.justification}")
    if recommendation.eliminated:
        print(f"      Eliminated:")
        for eid, reason in recommendation.eliminated:
            print(f"        Option {eid}: {reason}")
    print()

    adr = generate_adr(requirements, scored_options, recommendation)
    adr = update_adr_status(adr, "Accepted")
    adr_md = render_adr(adr)

    print("[5/5] Generating Kiro handoff (EARS requirements)...")
    confirmed = next(o for o in scored_options if o.id == recommendation.recommended_id)
    handoff_md = generate_handoff(confirmed, requirements)
    ears_count = handoff_md.count("THE SYSTEM SHALL")
    print(f"      Generated {ears_count} EARS requirements for {confirmed.name} architecture")
    print()

    # Write outputs
    output_dir = Path(__file__).parent.parent / "output" / "demo"
    output_dir.mkdir(parents=True, exist_ok=True)

    adr_path = output_dir / "adr-demo.md"
    adr_path.write_text(adr_md, encoding="utf-8")

    handoff_path = output_dir / "requirements-handoff.md"
    handoff_path.write_text(handoff_md, encoding="utf-8")

    print("=" * 60)
    print("DEMO COMPLETE")
    print(f"  ADR:     {adr_path}")
    print(f"  Handoff: {handoff_path}")
    print(f"  Next: kiro-cli /spec run arch-agent-demo")
    print("=" * 60)


if __name__ == "__main__":
    main()
