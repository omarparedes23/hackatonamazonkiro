"""Phase 1: Requirements Extractor - NL or JSON input to structured ProjectRequirements.

Detects input type automatically:
- Complete JSON with all required fields -> parse directly (no LLM, offline)
- Natural language text -> invoke LLM via Amazon Bedrock (Claude) to extract fields

The LLM is ONLY used in this module. All other modules are deterministic.
"""

import json
import os
from typing import Any

from src.models import ContainerExperience, DEFAULTS, ProjectRequirements

# Required fields for a complete JSON input (skip LLM if all present)
_REQUIRED_FIELDS = {
    "traffic_rps_month",
    "availability_target",
    "budget_monthly_usd",
    "has_pii",
    "team_size",
    "container_experience",
}

# Default Bedrock model ID for NL extraction. Override via the model_id parameter
# of extract_via_llm(), or the ARCH_AGENT_MODEL_ID environment variable.
DEFAULT_MODEL_ID = "us.anthropic.claude-haiku-4-5-20251001-v1:0"

# The extraction prompt sent to the LLM
_EXTRACTION_PROMPT = """\
You are a requirements extraction assistant. Given a user's description of a software system,
extract the following fields into a JSON object. If a field is not mentioned or cannot be
inferred from the text, set it to null.

Fields to extract:
- traffic_rps_month (integer): Expected requests per month. Look for mentions of traffic,
  requests, users, or throughput. Convert daily/hourly to monthly if needed.
- availability_target (float): Target uptime percentage (e.g., 99.9, 99.99).
  Look for "high availability", "HA", "always on", "five nines", etc.
- budget_monthly_usd (float): Monthly infrastructure budget in USD.
  Look for budget mentions, cost constraints, "cheap", "expensive", etc.
- has_pii (boolean): Whether the system handles PII or sensitive data.
  Look for "payments", "personal data", "health", "financial", "GDPR", "HIPAA", etc.
- team_size (integer): Number of developers who will maintain this system.
- container_experience (string): Team's experience with Docker/Kubernetes.
  One of: "none", "basic", "intermediate", "advanced".
  Look for mentions of Docker, containers, Kubernetes, K8s, ECS, etc.

Respond ONLY with a valid JSON object. No explanation, no markdown, no code fences.
Example output:
{"traffic_rps_month": 500000, "availability_target": 99.9, "budget_monthly_usd": 300, "has_pii": true, "team_size": 4, "container_experience": "basic"}
"""


def detect_input_type(raw_input: str) -> str:
    """Detect whether input is complete JSON or natural language.

    Args:
        raw_input: The raw user input string.

    Returns:
        "complete_json" if valid JSON with all required fields,
        "natural_language" otherwise.
    """
    try:
        data = json.loads(raw_input)
        if isinstance(data, dict) and _REQUIRED_FIELDS.issubset(data.keys()):
            return "complete_json"
    except (json.JSONDecodeError, TypeError):
        pass
    return "natural_language"


def parse_json_input(raw_input: str) -> ProjectRequirements:
    """Parse a complete JSON input into ProjectRequirements.

    Args:
        raw_input: JSON string with all required fields.

    Returns:
        ProjectRequirements with no inferred fields.

    Raises:
        ValueError: If JSON is invalid or missing required fields.
    """
    try:
        data = json.loads(raw_input)
    except json.JSONDecodeError as e:
        raise ValueError(f"Invalid JSON input: {e}") from e

    missing = _REQUIRED_FIELDS - set(data.keys())
    if missing:
        raise ValueError(
            f"JSON input missing required fields: {sorted(missing)}. "
            f"Required: {sorted(_REQUIRED_FIELDS)}"
        )

    return _build_requirements(raw_input, data, inferred_fields=[])


def _strip_markdown_fences(text: str) -> str:
    """Remove a markdown code fence wrapping (e.g. ```json ... ``` or ``` ... ```).

    LLMs are sometimes asked not to wrap JSON output in markdown fences but do it
    anyway. This strips a single fence pair if present, tolerating it rather than
    relying on the model to obey the prompt. Text without a leading fence is
    returned unchanged.

    Args:
        text: Raw text possibly wrapped in a markdown code fence.

    Returns:
        The text with the fence removed (if present), trimmed of surrounding
        whitespace.
    """
    stripped = text.strip()
    if not stripped.startswith("```"):
        return stripped

    lines = stripped.splitlines()
    # Drop the opening fence line (e.g. "```json" or "```")
    lines = lines[1:]
    # Drop the closing fence line, if present
    if lines and lines[-1].strip() == "```":
        lines = lines[:-1]

    return "\n".join(lines).strip()


def extract_via_llm(raw_input: str, model_id: str | None = None) -> ProjectRequirements:
    """Extract structured fields from natural language using Amazon Bedrock (Claude).

    Args:
        raw_input: Natural language description.
        model_id: Bedrock model ID to use. Resolution order if not passed:
            1. This parameter, if provided.
            2. The ARCH_AGENT_MODEL_ID environment variable, if set.
            3. DEFAULT_MODEL_ID as fallback.

    Returns:
        ProjectRequirements with inferred_fields populated for any defaults applied.

    Raises:
        RuntimeError: If Bedrock is unreachable or returns malformed response.
    """
    try:
        import boto3
    except ImportError:
        raise RuntimeError(
            "boto3 is required for natural language extraction. "
            "Install it with: pip install boto3"
        )

    resolved_model_id = model_id or os.environ.get("ARCH_AGENT_MODEL_ID") or DEFAULT_MODEL_ID

    client = boto3.client("bedrock-runtime", region_name="us-east-1")

    body = json.dumps({
        "anthropic_version": "bedrock-2023-05-31",
        "max_tokens": 512,
        "temperature": 0,
        "messages": [
            {"role": "user", "content": f"{_EXTRACTION_PROMPT}\n\nUser input:\n{raw_input}"}
        ],
    })

    try:
        response = client.invoke_model(
            modelId=resolved_model_id,
            contentType="application/json",
            accept="application/json",
            body=body,
        )
    except Exception as e:
        raise RuntimeError(
            f"Cannot reach Amazon Bedrock: {e}\n"
            f"Use --input-file with a JSON file to run offline."
        ) from e

    response_body = json.loads(response["body"].read())

    # Extract text content from Claude response
    try:
        text_content = response_body["content"][0]["text"]
        extracted = json.loads(_strip_markdown_fences(text_content))
    except (KeyError, IndexError, json.JSONDecodeError) as e:
        # Retry once on malformed response
        try:
            response2 = client.invoke_model(
                modelId=resolved_model_id,
                contentType="application/json",
                accept="application/json",
                body=body,
            )
            response_body2 = json.loads(response2["body"].read())
            text_content2 = response_body2["content"][0]["text"]
            extracted = json.loads(_strip_markdown_fences(text_content2))
        except Exception as retry_e:
            raise RuntimeError(
                f"LLM returned malformed response after retry. "
                f"Last response: {text_content if 'text_content' in dir() else 'N/A'}. "
                f"Error: {retry_e}"
            ) from retry_e

    # Track which fields need defaults
    inferred_fields = []
    for field in _REQUIRED_FIELDS:
        if extracted.get(field) is None:
            inferred_fields.append(field)

    return _build_requirements(raw_input, extracted, inferred_fields)


def apply_overrides(
    requirements: ProjectRequirements, overrides: dict[str, Any]
) -> ProjectRequirements:
    """Apply override values on top of extracted requirements.

    Args:
        requirements: Existing requirements (from LLM or JSON parse).
        overrides: Dict of field_name -> value to override.

    Returns:
        New ProjectRequirements with overrides applied.
        Overridden fields are removed from inferred_fields.
    """
    data = {
        "traffic_rps_month": requirements.traffic_rps_month,
        "availability_target": requirements.availability_target,
        "budget_monthly_usd": requirements.budget_monthly_usd,
        "has_pii": requirements.has_pii,
        "team_size": requirements.team_size,
        "container_experience": requirements.container_experience.value,
    }

    # Apply overrides
    for key, value in overrides.items():
        if key in _REQUIRED_FIELDS:
            data[key] = value

    # Remove overridden fields from inferred list
    new_inferred = [f for f in requirements.inferred_fields if f not in overrides]

    return _build_requirements(requirements.original_input, data, new_inferred)


def apply_defaults(data: dict, inferred_fields: list[str]) -> dict:
    """Fill missing/null fields with conservative defaults.

    Mutates data in place and appends to inferred_fields.

    Args:
        data: Extracted fields dict (may have None values).
        inferred_fields: List to append newly-defaulted field names to.

    Returns:
        data dict with defaults applied.
    """
    for field, default_value in DEFAULTS.items():
        if data.get(field) is None:
            if isinstance(default_value, ContainerExperience):
                data[field] = default_value.value
            else:
                data[field] = default_value
            if field not in inferred_fields:
                inferred_fields.append(field)
    return data


# --- Internal helpers ---


def _build_requirements(
    original_input: str, data: dict, inferred_fields: list[str]
) -> ProjectRequirements:
    """Build ProjectRequirements from a data dict, applying defaults for missing fields."""
    data = apply_defaults(data, inferred_fields)

    # Parse container_experience
    exp_value = data["container_experience"]
    if isinstance(exp_value, ContainerExperience):
        experience = exp_value
    else:
        try:
            experience = ContainerExperience(str(exp_value).lower())
        except ValueError:
            experience = ContainerExperience.NONE
            if "container_experience" not in inferred_fields:
                inferred_fields.append("container_experience")

    return ProjectRequirements(
        original_input=original_input,
        traffic_rps_month=int(data["traffic_rps_month"]),
        availability_target=float(data["availability_target"]),
        budget_monthly_usd=float(data["budget_monthly_usd"]),
        has_pii=bool(data["has_pii"]),
        team_size=int(data["team_size"]),
        container_experience=experience,
        inferred_fields=inferred_fields,
    )
