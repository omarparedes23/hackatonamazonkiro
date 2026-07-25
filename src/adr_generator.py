"""Phase 4: ADR Generator - Produces Architecture Decision Record in Nygard format.

Generates markdown ADR with: Title, Status, Context (original requirement,
extracted fields, assumptions, options evaluated), Decision, Consequences.
Uses f-strings for templating — no Jinja2 dependency.
"""

import textwrap
from datetime import datetime, timezone

from src.models import (
    ADRDocument,
    ProjectRequirements,
    Recommendation,
    ScoredArchitecture,
    TeamFit,
)


def generate_adr(
    requirements: ProjectRequirements,
    scored_options: list[ScoredArchitecture],
    recommendation: Recommendation,
) -> ADRDocument:
    """Build an ADRDocument from evaluation results.

    Args:
        requirements: Extracted project requirements
        scored_options: All evaluated and scored architecture options
        recommendation: The recommendation from the engine

    Returns:
        ADRDocument ready for rendering to markdown.
    """
    # Find the recommended option
    chosen = next(opt for opt in scored_options if opt.id == recommendation.recommended_id)

    # Build assumptions list from inferred fields
    assumptions: list[tuple[str, str]] = []
    default_rationales = {
        "traffic_rps_month": "Not specified. Assumed 100K requests/month (moderate workload).",
        "availability_target": "Not specified. Assumed 99.9% (standard HA target).",
        "budget_monthly_usd": "Not specified. Assumed $500/month (conservative cap).",
        "has_pii": "Not specified. Assumed PII present (conservative security posture).",
        "team_size": "Not specified. Assumed team of 3 (small team).",
        "container_experience": "Not specified. Assumed no container experience (conservative).",
    }
    for field_name in requirements.inferred_fields:
        rationale = default_rationales.get(field_name, "Default value applied.")
        assumptions.append((field_name, rationale))

    # Build consequences
    positive = _build_positive_consequences(chosen)
    negative = _build_negative_consequences(chosen, scored_options)
    risks = _build_risks(chosen)

    return ADRDocument(
        title=f"Architecture Decision: {chosen.name} for '{_truncate(requirements.original_input, 60)}'",
        status="Proposed",
        context_original_requirement=requirements.original_input,
        context_extracted_fields=requirements,
        context_assumptions=assumptions,
        options=scored_options,
        decision=recommendation,
        consequences_positive=positive,
        consequences_negative=negative,
        consequences_risks=risks,
    )


def render_adr(adr: ADRDocument) -> str:
    """Render an ADRDocument to markdown string.

    Args:
        adr: The ADR document to render.

    Returns:
        Complete markdown string in Nygard format.
    """
    sections = [
        _render_title(adr),
        _render_status(adr),
        _render_context(adr),
        _render_decision(adr),
        _render_consequences(adr),
        _render_metadata(),
    ]
    return "\n".join(sections)


def update_adr_status(
    adr: ADRDocument,
    new_status: str,
    user_override_note: str | None = None,
) -> ADRDocument:
    """Update ADR status and optionally note user override.

    Args:
        adr: The ADR document to update.
        new_status: New status ("Accepted", "Rejected").
        user_override_note: Optional note if user chose different option.

    Returns:
        Updated ADRDocument (new instance).
    """
    updated_decision = adr.decision
    if user_override_note:
        updated_decision = Recommendation(
            recommended_id=adr.decision.recommended_id,
            justification=adr.decision.justification + f"\n\n**User override:** {user_override_note}",
            eliminated=adr.decision.eliminated,
        )

    return ADRDocument(
        title=adr.title,
        status=new_status,
        context_original_requirement=adr.context_original_requirement,
        context_extracted_fields=adr.context_extracted_fields,
        context_assumptions=adr.context_assumptions,
        options=adr.options,
        decision=updated_decision,
        consequences_positive=adr.consequences_positive,
        consequences_negative=adr.consequences_negative,
        consequences_risks=adr.consequences_risks,
    )


# --- Rendering helpers ---


def _render_title(adr: ADRDocument) -> str:
    return f"# {adr.title}\n"


def _render_status(adr: ADRDocument) -> str:
    return f"## Status\n\n{adr.status}\n"


def _render_context(adr: ADRDocument) -> str:
    req = adr.context_extracted_fields
    lines = ["## Context\n"]

    # Original requirement
    lines.append("### Original Requirement\n")
    lines.append(f"> {adr.context_original_requirement}\n")

    # Extracted fields
    lines.append("### Extracted Requirements\n")
    lines.append("| Field | Value |")
    lines.append("|---|---|")
    lines.append(f"| Traffic | {req.traffic_rps_month:,} requests/month |")
    lines.append(f"| Availability Target | {req.availability_target}% |")
    lines.append(f"| Monthly Budget | ${req.budget_monthly_usd} |")
    lines.append(f"| PII/Sensitive Data | {'Yes' if req.has_pii else 'No'} |")
    lines.append(f"| Team Size | {req.team_size} developers |")
    lines.append(f"| Container Experience | {req.container_experience.value} |")
    lines.append("")

    # Assumptions
    if adr.context_assumptions:
        lines.append("### Assumptions\n")
        lines.append("The following fields were not explicitly provided and were inferred with conservative defaults:\n")
        for field_name, rationale in adr.context_assumptions:
            lines.append(f"- **{field_name}**: {rationale}")
        lines.append("")

    # Options evaluated
    lines.append("### Options Evaluated\n")
    for opt in adr.options:
        lines.append(f"#### Option {opt.id}: {opt.name}\n")
        lines.append(f"*{opt.description}*\n")
        lines.append(f"**Services:** {', '.join(opt.services)}\n")

        # Cost breakdown
        lines.append(f"**Estimated Monthly Cost: ${opt.cost.total_monthly_usd}**\n")
        lines.append("| Service | Cost/month |")
        lines.append("|---|---|")
        for svc, amount in opt.cost.items.items():
            lines.append(f"| {svc} | ${amount} |")
        lines.append("")

        # Dimensions
        lines.append("**Evaluation:**\n")
        lines.append(f"- Operational Complexity: **{opt.complexity.value}** -- {opt.complexity_justification}")
        lines.append(f"- Availability: **{opt.availability_pct}%**")
        lines.append(f"- Team Fit: **{opt.team_fit.value}** -- {opt.team_fit_justification}")
        lines.append(f"- Compliance Fit: **{opt.compliance_fit.value}** -- {opt.compliance_fit_justification}")
        lines.append("")

    return "\n".join(lines)


def _render_decision(adr: ADRDocument) -> str:
    lines = ["## Decision\n"]
    lines.append(adr.decision.justification)
    lines.append("")

    if adr.decision.eliminated:
        lines.append("### Options Eliminated\n")
        for eid, reason in adr.decision.eliminated:
            lines.append(f"- **Option {eid}**: {reason}")
        lines.append("")

    return "\n".join(lines)


def _render_consequences(adr: ADRDocument) -> str:
    lines = ["## Consequences\n"]

    lines.append("### Positive\n")
    for item in adr.consequences_positive:
        lines.append(f"- {item}")
    lines.append("")

    lines.append("### Negative (Trade-offs Accepted)\n")
    for item in adr.consequences_negative:
        lines.append(f"- {item}")
    lines.append("")

    lines.append("### Risks\n")
    for item in adr.consequences_risks:
        lines.append(f"- {item}")
    lines.append("")

    return "\n".join(lines)


def _render_metadata() -> str:
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    return textwrap.dedent(f"""\
        ---

        *Generated by Architecture Intelligence Agent on {now}.*
        *Cost estimates use static pricing data (us-east-1). See pricing.yaml for sources and verification dates.*
    """)


# --- Consequence builders ---


def _build_positive_consequences(chosen: ScoredArchitecture) -> list[str]:
    positives = []
    positives.append(f"Monthly cost of ${chosen.cost.total_monthly_usd} fits within budget constraints.")
    positives.append(f"Composite availability of {chosen.availability_pct}% meets or approaches the target.")
    positives.append(f"Operational complexity is {chosen.complexity.value}, appropriate for the team.")

    if chosen.team_fit == TeamFit.GOOD:
        positives.append("Team can operate this architecture independently without additional training.")
    if chosen.compliance_fit == TeamFit.GOOD:
        positives.append("Architecture provides strong compliance posture for data sensitivity requirements.")

    return positives


def _build_negative_consequences(
    chosen: ScoredArchitecture, all_options: list[ScoredArchitecture]
) -> list[str]:
    negatives = []

    # Find what we gave up by not choosing other options
    for opt in all_options:
        if opt.id == chosen.id:
            continue
        if opt.availability_pct > chosen.availability_pct:
            negatives.append(
                f"Option {opt.id} ({opt.name}) offers higher availability "
                f"({opt.availability_pct}% vs {chosen.availability_pct}%), which was traded off."
            )
        if opt.compliance_fit == TeamFit.GOOD and chosen.compliance_fit != TeamFit.GOOD:
            negatives.append(
                f"Option {opt.id} ({opt.name}) has better compliance posture "
                f"({opt.compliance_fit.value} vs {chosen.compliance_fit.value})."
            )

    if not negatives:
        negatives.append("No significant trade-offs identified relative to other options.")

    return negatives


def _build_risks(chosen: ScoredArchitecture) -> list[str]:
    risks = []

    if chosen.compliance_fit == TeamFit.ACCEPTABLE:
        risks.append(
            "Compliance fit is 'Acceptable' not 'Good' -- additional security configuration "
            "may be needed for PII handling (audit trails, fine-grained access control)."
        )

    if chosen.team_fit == TeamFit.ACCEPTABLE:
        risks.append(
            "Team fit is 'Acceptable' -- team will need learning investment to operate effectively."
        )

    risks.append(
        "Cost estimates are simplified (requests, transfer, storage, compute-hours only). "
        "Actual costs may vary due to NAT Gateway, CloudWatch, cross-AZ traffic, and other factors."
    )

    return risks


# --- Utilities ---


def _truncate(text: str, max_len: int) -> str:
    """Truncate text with ellipsis if too long."""
    if len(text) <= max_len:
        return text
    return text[: max_len - 3] + "..."
