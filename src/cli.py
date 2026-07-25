"""CLI entry point - argument parsing, orchestration, user interaction.

Usage:
    arch-agent "natural language requirement"
    arch-agent --input-file request.json
    arch-agent --input-file request.txt --overrides '{"budget_monthly_usd": 300}'
    echo "requirement" | arch-agent
"""

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from src.adr_generator import generate_adr, render_adr, update_adr_status
from src.evaluator import evaluate
from src.extractor import (
    apply_overrides,
    detect_input_type,
    extract_via_llm,
    parse_json_input,
)
from src.handoff_generator import generate_handoff
from src.scorer import score


def main():
    """Entry point for arch-agent CLI."""
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

    args = _parse_args()

    try:
        # Read input
        _progress("Reading input...")
        raw_input = _read_input(args)

        # Phase 1: Extract requirements
        _progress("Extracting requirements...")
        requirements = _extract(raw_input, args)

        # Display extracted fields for confirmation
        _display_extracted(requirements)
        if not args.skip_confirmation:
            if not _confirm_extraction():
                print("Aborted by user.")
                sys.exit(0)

        # Phase 2: Evaluate architectures
        _progress("Evaluating architectures...")
        instantiated = evaluate(requirements)

        # Phase 3: Score and recommend
        _progress("Scoring options...")
        scored_options, recommendation = score(instantiated, requirements)

        # Phase 4: Generate ADR
        _progress("Generating ADR...")
        adr = generate_adr(requirements, scored_options, recommendation)
        adr_md = render_adr(adr)

        # Display ADR summary and get confirmation
        _display_recommendation(scored_options, recommendation)
        print()
        confirmed_id = _get_user_decision(recommendation, args)

        if confirmed_id is None:
            # User aborted
            adr = update_adr_status(adr, "Rejected")
            adr_md = render_adr(adr)
            _write_adr(adr_md, args)
            print("\nADR saved with status 'Rejected'. No handoff generated.")
            sys.exit(0)

        # Update ADR status
        if confirmed_id != recommendation.recommended_id:
            override_note = (
                f"User selected Option {confirmed_id} instead of "
                f"recommended Option {recommendation.recommended_id}."
            )
            adr = update_adr_status(adr, "Accepted", user_override_note=override_note)
        else:
            adr = update_adr_status(adr, "Accepted")
        adr_md = render_adr(adr)

        # Phase 5: Generate handoff
        _progress("Generating handoff requirements...")
        confirmed_option = next(o for o in scored_options if o.id == confirmed_id)
        handoff_md = generate_handoff(confirmed_option, requirements)

        # Write outputs
        adr_path = _write_adr(adr_md, args)
        handoff_path = _write_handoff(handoff_md, args)

        # Done
        print(f"\n{'='*60}")
        print("Done!")
        print(f"  ADR:     {adr_path}")
        print(f"  Handoff: {handoff_path}")
        spec_name = args.spec_name or "arch-agent-output"
        print(f"\n  Next step: kiro-cli /spec run {spec_name}")
        print(f"{'='*60}")

    except RuntimeError as e:
        print(f"\n[ERROR] {e}", file=sys.stderr)
        sys.exit(1)
    except KeyboardInterrupt:
        print("\nInterrupted.")
        sys.exit(2)


# --- Argument parsing ---


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="arch-agent",
        description="Architecture Intelligence Agent - Evaluate AWS architecture patterns before infrastructure generation.",
    )
    parser.add_argument(
        "requirement",
        nargs="?",
        help="Natural language requirement as a quoted string.",
    )
    parser.add_argument(
        "--input-file",
        type=str,
        help="Path to input file (text or JSON).",
    )
    parser.add_argument(
        "--overrides",
        type=str,
        help="JSON string or path to JSON file with field overrides.",
    )
    parser.add_argument(
        "--output-dir",
        type=str,
        default="output",
        help="Output directory for generated files (default: ./output).",
    )
    parser.add_argument(
        "--spec-name",
        type=str,
        help="Name for Kiro spec directory (default: derived from timestamp).",
    )
    parser.add_argument(
        "--skip-confirmation",
        action="store_true",
        help="Auto-accept recommendation without prompting (for CI/testing).",
    )
    parser.add_argument(
        "--model-id",
        type=str,
        default=None,
        help="Override the Bedrock model ID used for NL extraction (env: ARCH_AGENT_MODEL_ID).",
    )
    return parser.parse_args()


# --- Input reading ---


def _read_input(args: argparse.Namespace) -> str:
    """Read input from positional arg, --input-file, or stdin."""
    if args.requirement:
        return args.requirement

    if args.input_file:
        path = Path(args.input_file)
        if not path.exists():
            raise RuntimeError(f"Input file not found: {path}")
        return path.read_text(encoding="utf-8").strip()

    # Try stdin (only if not a TTY)
    if not sys.stdin.isatty():
        return sys.stdin.read().strip()

    raise RuntimeError(
        "No input provided. Use one of:\n"
        '  arch-agent "your requirement"\n'
        "  arch-agent --input-file request.json\n"
        '  echo "your requirement" | arch-agent'
    )


# --- Extraction ---


def _extract(raw_input: str, args: argparse.Namespace):
    """Extract requirements from input, applying overrides if provided."""
    input_type = detect_input_type(raw_input)

    if input_type == "complete_json":
        requirements = parse_json_input(raw_input)
    else:
        requirements = extract_via_llm(raw_input, args.model_id)

    # Apply overrides if provided
    if args.overrides:
        overrides_dict = _parse_overrides(args.overrides)
        requirements = apply_overrides(requirements, overrides_dict)

    return requirements


def _parse_overrides(overrides_arg: str) -> dict:
    """Parse --overrides value as inline JSON or path to JSON file."""
    # Try as file path first
    path = Path(overrides_arg)
    if path.exists() and path.suffix == ".json":
        return json.loads(path.read_text(encoding="utf-8"))

    # Try as inline JSON
    try:
        return json.loads(overrides_arg)
    except json.JSONDecodeError:
        raise RuntimeError(
            f"Cannot parse --overrides value as JSON. "
            f"Provide inline JSON or path to a .json file.\n"
            f"Got: {overrides_arg[:100]}"
        )


# --- User interaction ---


def _display_extracted(requirements):
    """Display extracted/inferred fields to user."""
    print(f"\n{'='*60}")
    print("EXTRACTED REQUIREMENTS")
    print(f"{'='*60}")
    print(f"  Traffic:              {requirements.traffic_rps_month:,} requests/month")
    print(f"  Availability target:  {requirements.availability_target}%")
    print(f"  Monthly budget:       ${requirements.budget_monthly_usd}")
    print(f"  PII/sensitive data:   {'Yes' if requirements.has_pii else 'No'}")
    print(f"  Team size:            {requirements.team_size}")
    print(f"  Container experience: {requirements.container_experience.value}")
    if requirements.inferred_fields:
        print(f"\n  [Inferred with defaults: {', '.join(requirements.inferred_fields)}]")
    print(f"{'='*60}")


def _confirm_extraction() -> bool:
    """Ask user to confirm extracted fields."""
    try:
        response = input("\nProceed with these values? [Y/n]: ").strip().lower()
        return response in ("", "y", "yes", "si")
    except EOFError:
        return True


def _display_recommendation(scored_options, recommendation):
    """Display scoring summary and recommendation."""
    print(f"\n{'='*60}")
    print("ARCHITECTURE EVALUATION")
    print(f"{'='*60}")
    for opt in scored_options:
        marker = " << RECOMMENDED" if opt.id == recommendation.recommended_id else ""
        print(f"\n  Option {opt.id}: {opt.name}{marker}")
        print(f"    Cost:       ${opt.cost.total_monthly_usd}/month")
        print(f"    Availability: {opt.availability_pct}%")
        print(f"    Complexity: {opt.complexity.value}")
        print(f"    Team fit:   {opt.team_fit.value}")
        print(f"    Compliance: {opt.compliance_fit.value}")

    print(f"\n{'='*60}")
    print(f"RECOMMENDATION: Option {recommendation.recommended_id}")
    print(f"  {recommendation.justification}")

    if recommendation.eliminated:
        print(f"\n  Eliminated:")
        for eid, reason in recommendation.eliminated:
            print(f"    Option {eid}: {reason}")


def _get_user_decision(recommendation, args) -> str | None:
    """Get user's decision: confirm, select different, or abort.

    Returns:
        Architecture ID ("A", "B", "C") or None for abort.
    """
    if args.skip_confirmation:
        return recommendation.recommended_id

    valid_options = ["A", "B", "C"]
    try:
        print(f"\nOptions: [Enter] confirm recommendation | A/B/C select different | Q abort")
        response = input(f"Your choice [{recommendation.recommended_id}]: ").strip().upper()

        if response == "" or response == recommendation.recommended_id:
            return recommendation.recommended_id
        elif response in valid_options:
            return response
        elif response in ("Q", "QUIT", "ABORT", "X"):
            return None
        else:
            print(f"Invalid choice '{response}'. Using recommendation.")
            return recommendation.recommended_id
    except EOFError:
        return recommendation.recommended_id


# --- Output writing ---


def _write_adr(adr_md: str, args: argparse.Namespace) -> Path:
    """Write ADR to output directory."""
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    filename = f"adr-{timestamp}.md"
    path = output_dir / filename

    path.write_text(adr_md, encoding="utf-8")
    return path


def _write_handoff(handoff_md: str, args: argparse.Namespace) -> Path:
    """Write handoff requirements.md to output directory."""
    output_dir = Path(args.output_dir)
    spec_name = args.spec_name or "arch-agent-output"

    # Write to .kiro/specs/<name>/requirements.md structure
    handoff_dir = output_dir / ".kiro" / "specs" / spec_name
    handoff_dir.mkdir(parents=True, exist_ok=True)
    path = handoff_dir / "requirements.md"

    path.write_text(handoff_md, encoding="utf-8")
    return path


# --- Utilities ---


def _progress(message: str):
    """Display progress indicator."""
    print(f"  [{message}]")


if __name__ == "__main__":
    main()
