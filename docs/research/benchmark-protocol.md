# ACO benchmark protocol

This document defines how to test whether ACO's adaptive orchestration adds measurable value. It intentionally makes no performance or novelty claims before experiments are run.

## Research question

Can a framework that selects and updates orchestration strategies from execution feedback improve task success, latency, cost, or recovery relative to fixed orchestration strategies under the same task, model, tool, and budget conditions?

## Systems under comparison

1. Fixed sequential execution.
2. Fixed parallel execution.
3. Fixed supervisor/worker baseline.
4. ACO adaptive strategy selector.
5. Optional external frameworks as integration baselines, only when each is configured with equivalent model, agent instructions, tools, context, and resource budgets.

The purpose is not to claim that ACO replaces every framework. Compare only scenarios in which all systems can perform the same task.

## Task suite

Use a versioned suite with distinct categories:
- Decomposition: tasks with explicit dependency structure.
- Research synthesis: independent retrieval/analysis tasks followed by synthesis.
- Tool execution: constrained tool use with measurable expected state.
- Recovery: transient provider/tool failures and worker termination.
- Budget-constrained planning: a fixed token, time, or concurrency budget.
- Long-horizon workflows: tasks with multiple dependent steps.

For every item, store input, required constraints, allowed tools, expected output checks, difficulty band, and version.

## Controlled variables

Keep constant across systems:
- Model/provider and exact model version.
- System instructions and per-agent role definitions.
- Tool implementations and tool permissions.
- Maximum context and token budget.
- Timeout and retry policy.
- Hardware, concurrency, and network conditions where possible.
- Evaluation rubric and judge configuration.

Record any unavoidable differences and exclude incomparable runs from headline results.

## Metrics

Primary:
- Task success rate under an explicit test/evaluation rubric.
- Constraint violation rate.
- Total latency (p50/p95).
- Total token usage and estimated cost.

Secondary:
- Retry count.
- Recovery success after injected failures.
- Orchestration overhead excluding model latency.
- Number of agent/model/tool calls.
- Strategy-selection regret relative to best fixed strategy on the same task class.
- Memory overhead and retrieval relevance when memory is evaluated.

## Experimental procedure

1. Freeze task suite, prompts, policies, and code commit.
2. Pre-register hypotheses and primary metric.
3. Run at least five random seeds where stochasticity permits; use more for high-variance tasks.
4. Randomize run order to reduce provider/time bias.
5. Persist raw inputs, outputs, traces, errors, token counts, and evaluator decisions.
6. Compute confidence intervals and paired comparisons for tasks run under the same conditions.
7. Report failed and timed-out runs; do not silently exclude them.
8. Publish environment and reproduction commands.

## Promotion gate for adaptive policies

A candidate policy remains in shadow mode until:
- Its task success is not materially worse than the best safe fixed policy.
- It meets the configured cost and latency budgets.
- It does not increase high-severity policy/tool violations.
- It has enough evaluation examples for the chosen confidence threshold.
- An authorized operator approves promotion.

If the adaptive policy is uncertain or outside its evaluation domain, use the configured safe fallback strategy.

## Reporting template

For each run include:
- Commit SHA and policy version.
- Dataset version and task count.
- Provider/model version.
- Hardware and concurrency configuration.
- Temperature and other generation settings.
- Success rate and confidence interval.
- p50/p95 latency.
- Tokens and estimated cost.
- Safety/constraint violation count.
- Failure categories.
- Reproduction command.

No benchmark metric should appear on the landing page unless the underlying report is public and reproducible.
