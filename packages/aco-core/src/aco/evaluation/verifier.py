from __future__ import annotations

import json
from typing import Any

from aco.models import EvaluationCheck, EvaluationReport, ExecutionResult, ExecutionStatus
from aco.tools.base import validate_json_schema


class VerificationEngine:
    """Validates execution outputs, structured schemas, constraints, and computes quality scores."""

    def evaluate(
        self,
        result: ExecutionResult,
        *,
        required_substrings: list[str] | None = None,
        forbidden_substrings: list[str] | None = None,
        expected_schema: dict[str, Any] | None = None,
        min_output_length: int = 8,
        budget_max_tokens: int | None = None,
    ) -> EvaluationReport:
        checks: list[EvaluationCheck] = []
        incomplete_reasons: list[str] = []

        status_ok = result.status == ExecutionStatus.COMPLETED
        if not status_ok:
            incomplete_reasons.append(f"Execution ended in status '{result.status.value}'")
        checks.append(EvaluationCheck(
            name="terminal_status",
            passed=status_ok,
            score=1.0 if status_ok else 0.0,
            detail=f"status={result.status.value}",
        ))

        text = (result.output or "").strip()
        non_empty = len(text) >= min_output_length
        if not non_empty:
            incomplete_reasons.append(f"Output shorter than {min_output_length} characters")
        checks.append(EvaluationCheck(
            name="output_completeness",
            passed=non_empty,
            score=1.0 if non_empty else (len(text) / max(1, min_output_length)),
            detail=f"length={len(text)}",
        ))

        constraint_scores: list[float] = []
        for needle in required_substrings or []:
            matched = needle.lower() in text.lower()
            if not matched:
                incomplete_reasons.append(f"Missing required substring '{needle}'")
            checks.append(EvaluationCheck(
                name=f"required:{needle[:24]}",
                passed=matched,
                score=1.0 if matched else 0.0,
            ))
            constraint_scores.append(1.0 if matched else 0.0)

        for banned in forbidden_substrings or []:
            absent = banned.lower() not in text.lower()
            if not absent:
                incomplete_reasons.append(f"Forbidden content detected '{banned}'")
            checks.append(EvaluationCheck(
                name=f"forbidden:{banned[:24]}",
                passed=absent,
                score=1.0 if absent else 0.0,
            ))
            constraint_scores.append(1.0 if absent else 0.0)

        if expected_schema is not None:
            schema_ok = False
            detail = ""
            try:
                parsed = json.loads(text)
                validate_json_schema(expected_schema, parsed, label="output")
                schema_ok = True
                detail = "valid JSON schema"
            except Exception as exc:
                detail = str(exc)
                incomplete_reasons.append(f"Schema validation failed: {exc}")
            checks.append(EvaluationCheck(
                name="structured_schema",
                passed=schema_ok,
                score=1.0 if schema_ok else 0.0,
                detail=detail,
            ))
            constraint_scores.append(1.0 if schema_ok else 0.0)

        total_tokens = int(result.usage.get("input_tokens", 0) or 0) + int(result.usage.get("output_tokens", 0) or 0)
        budget_ok = True
        if budget_max_tokens is not None:
            budget_ok = total_tokens <= budget_max_tokens
            if not budget_ok:
                incomplete_reasons.append(f"Token budget exceeded ({total_tokens} > {budget_max_tokens})")
            checks.append(EvaluationCheck(
                name="token_budget",
                passed=budget_ok,
                score=1.0 if budget_ok else max(0.0, 1.0 - (total_tokens - budget_max_tokens) / max(1, budget_max_tokens)),
                detail=f"tokens={total_tokens}/{budget_max_tokens}",
            ))

        completeness_score = round((checks[0].score + checks[1].score) / 2.0, 4)
        constraint_score = round(sum(constraint_scores) / len(constraint_scores), 4) if constraint_scores else 1.0
        retries = sum(max(0, r.attempts - 1) for r in result.node_results.values())
        efficiency_score = round(max(0.1, (1.0 if budget_ok else 0.5) - min(0.4, retries * 0.1)), 4)

        quality_score = round((0.45 * completeness_score) + (0.35 * constraint_score) + (0.20 * efficiency_score), 4)
        passed = status_ok and non_empty and all(c.passed for c in checks)

        return EvaluationReport(
            execution_id=result.execution_id,
            passed=passed,
            quality_score=quality_score,
            completeness_score=completeness_score,
            constraint_score=constraint_score,
            efficiency_score=efficiency_score,
            checks=checks,
            incomplete_reasons=incomplete_reasons,
        )
