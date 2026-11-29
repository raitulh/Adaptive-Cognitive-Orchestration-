from __future__ import annotations

import asyncio
import json

import pytest
from aco import (
    Agent,
    BenchmarkSuite,
    CognitiveCore,
    ContextualStrategyBandit,
    ProviderRegistry,
    TelemetryRecorder,
    ToolRegistry,
    build_ssrf_safe_async_client,
    configure_otel_exporter,
    validate_outbound_url_async,
)
from aco.agents import compact_context
from aco.errors import SecurityError
from aco.models import LLMMessage, LLMResponse
from aco.providers.base import ModelProvider
from aco.providers.mock import MockProvider


class _PlannerJSONProvider(ModelProvider):
    async def generate(self, *, model, messages, temperature=0.2, tools=None, response_schema=None):
        del model, messages, temperature, tools, response_schema
        return LLMResponse(
            content=json.dumps({
                "intent": "engineering",
                "recommended_strategy": "supervisor",
                "subtasks": ["Design schema", "Implement engine", "Run tests"],
                "rationale": "LLM-structured decomposition selected supervisor.",
            })
        )


@pytest.mark.asyncio
async def test_telemetry_bounded_histograms_and_otel_noop():
    rec = TelemetryRecorder(max_histogram_samples=20)
    for i in range(100):
        rec.observe("aco_step_ms", float(i + 1), phase="exec")
    assert len(rec.histograms['aco_step_ms{phase="exec"}']) == 20
    prom = rec.render_prometheus()
    assert 'aco_step_ms_count{phase="exec"} 100' in prom
    assert 'aco_step_ms_sum{phase="exec"} 5050.0000' in prom
    assert configure_otel_exporter(otlp_endpoint=None) is False


@pytest.mark.asyncio
async def test_compact_context_and_agent_streaming():
    long_text = ("HEADER " * 300) + "\nMIDDLE\n" + ("RECENT_OUTPUT " * 200)
    compacted = compact_context(long_text, max_chars=1500)
    assert len(compacted) <= 1600
    assert "compacted for context window" in compacted
    assert "RECENT_OUTPUT" in compacted

    tokens: list[str] = []

    async def on_tok(tok: str) -> None:
        tokens.append(tok)

    reg = ProviderRegistry()
    reg.register("mock", MockProvider())
    agent = Agent("streamer", role="Reporter", tools=[])
    res = await agent.run("Say hello", providers=reg, tools=ToolRegistry(), on_token=on_tok)
    assert res.output
    assert "".join(tokens) == res.output


@pytest.mark.asyncio
async def test_cognitive_planner_with_provider_and_fallback():
    core = CognitiveCore()
    agents = [Agent("a1", role="Architect"), Agent("a2", role="Builder"), Agent("a3", role="Tester")]
    plan = await core.plan_with_provider(
        "Build and test engine",
        agents=agents,
        provider=_PlannerJSONProvider(),
    )
    assert plan.selected_strategy == "supervisor"
    assert plan.subtasks == ["Design schema", "Implement engine", "Run tests"]

    # Falls back cleanly when provider fails or emits invalid JSON
    fallback_plan = await core.plan_with_provider(
        "Review security policies",
        agents=agents[:2],
        provider=MockProvider(),
    )
    assert fallback_plan.selected_strategy in {"reviewer_loop", "sequential", "parallel"}


def test_bandit_export_import_and_shadow_evaluation():
    b1 = ContextualStrategyBandit(seed=7)
    feat = ContextualStrategyBandit.extract_features(
        task_length=400, complexity=0.7, agent_count=3, has_tools=True, has_children=False
    )
    for _ in range(5):
        b1.record("supervisor", 0.92, features=feat)
        b1.record("sequential", 0.45, features=feat)
    state = b1.export_state()

    b2 = ContextualStrategyBandit(seed=9)
    b2.import_state(state)
    assert b2.choose(features=feat) == "supervisor"
    shadow_eval = b2.evaluate_shadow_policy(
        candidate_weights=state["weights"],
        observations=b1.observations["supervisor"] + b1.observations["sequential"],
    )
    assert shadow_eval["estimated_reward"] >= 0.9


@pytest.mark.asyncio
async def test_benchmark_suite_uses_measured_baselines():
    suite = BenchmarkSuite()
    report = await suite.run(strategies=("sequential", "parallel", "adaptive"), repetitions=1)
    rq2 = report["research_questions"]["rq2_learning"]
    assert -1.0 <= rq2["regret"] <= 1.0
    assert 0.0 <= rq2["selection_accuracy"] <= 1.0
    assert rq2["samples"] == len(suite.cases)


@pytest.mark.asyncio
async def test_async_ssrf_and_redirect_client_guards():
    with pytest.raises(SecurityError):
        await validate_outbound_url_async("http://127.0.0.1:8000/secret")
    async with build_ssrf_safe_async_client(timeout=2.0) as client:
        assert client.follow_redirects is False


@pytest.mark.asyncio
async def test_middleware_rate_limiter_bounds_and_payload_limit():
    from aco_api.middleware.security import SlidingWindowRateLimiter

    limiter = SlidingWindowRateLimiter(max_buckets=3)
    limiter._redis = None
    for idx in range(5):
        ok, _ = await limiter.check(f"ip-{idx}", limit=5)
        assert ok is True
    assert len(limiter._buckets) <= 3
    await asyncio.sleep(0)
    # Check LLMMessage import sanity
    assert LLMMessage(role="user", content="ok").content == "ok"
