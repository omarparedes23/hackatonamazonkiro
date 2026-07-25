"""Unit tests for extractor.py.

Covers _strip_markdown_fences(), the parsing helper that tolerates LLM responses
wrapped in markdown code fences (```json ... ``` or ``` ... ```) even though the
extraction prompt explicitly asks for plain JSON. No Bedrock calls are made here --
these are pure unit tests of the parsing logic.
"""

from src.extractor import _strip_markdown_fences


class TestStripMarkdownFences:
    def test_json_fence_with_language_tag(self):
        """Case (a): fence opens with ```json and closes with ```."""
        text = '```json\n{"a": 1, "b": 2}\n```'
        result = _strip_markdown_fences(text)
        assert result == '{"a": 1, "b": 2}'

    def test_generic_fence_without_language_tag(self):
        """Case (b): fence opens/closes with bare ``` (no "json" tag)."""
        text = '```\n{"a": 1, "b": 2}\n```'
        result = _strip_markdown_fences(text)
        assert result == '{"a": 1, "b": 2}'

    def test_already_clean_json_returned_unchanged(self):
        """Case (c): text with no fences at all must pass through unchanged."""
        text = '{"a": 1, "b": 2}'
        result = _strip_markdown_fences(text)
        assert result == '{"a": 1, "b": 2}'

    def test_extra_whitespace_around_fences(self):
        """Case (d): leading/trailing whitespace and newlines around the fences."""
        text = '\n\n  ```json\n{"a": 1, "b": 2}\n```  \n\n'
        result = _strip_markdown_fences(text)
        assert result == '{"a": 1, "b": 2}'

    def test_multiline_json_inside_fence(self):
        """Realistic case: pretty-printed multi-line JSON inside a fence."""
        text = '```json\n{\n  "a": 1,\n  "b": 2\n}\n```'
        result = _strip_markdown_fences(text)
        assert result == '{\n  "a": 1,\n  "b": 2\n}'

    def test_reproduces_exact_bug_report_payload(self):
        """The exact payload shape reported as reproducing the bug."""
        text = (
            '```json\n'
            '{"traffic_rps_month": 2000000, "availability_target": 99.9, '
            '"budget_monthly_usd": 400, "has_pii": true, "team_size": 4, '
            '"container_experience": "basic"}\n'
            '```'
        )
        result = _strip_markdown_fences(text)

        import json
        parsed = json.loads(result)  # must not raise
        assert parsed["traffic_rps_month"] == 2000000
        assert parsed["container_experience"] == "basic"

    def test_result_is_valid_json_loads_input_for_fenced_case(self):
        """End-to-end sanity: stripped output must be directly loadable by json.loads."""
        import json

        text = '```json\n{"x": true, "y": null, "z": [1, 2, 3]}\n```'
        result = _strip_markdown_fences(text)
        parsed = json.loads(result)  # must not raise
        assert parsed == {"x": True, "y": None, "z": [1, 2, 3]}

    def test_empty_fence_body(self):
        """Edge case: fence wraps an empty body (should not crash)."""
        text = '```json\n```'
        result = _strip_markdown_fences(text)
        assert result == ""
