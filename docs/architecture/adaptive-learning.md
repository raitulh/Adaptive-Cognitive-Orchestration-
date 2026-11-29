# ACO Adaptive Learning Architecture

## Strategy Registry
ACO registers seven bounded coordination strategies: `sequential`, `parallel`, `hierarchical`, `supervisor`, `collaborative`, `event_driven`, and `reviewer_loop`.

## Task Analysis & Context Features
`CognitiveCore.analyze_task` extracts normalized pre-execution features: complexity, subtask count, dependency density, expected duration, tool requirements, parallelization potential, budget constraints, and security sensitivity.

## Interpretable Selectors
- **WeightedRewardSelector**: Calibrated empirical mean + constraint guard.
- **ContextualBanditSelector (LinUCB)**: Ridge regression reward estimate plus upper-confidence exploration bonus over context features.
- **ThompsonSamplingSelector**: Beta posterior sampling over strategy success/quality outcomes.

## Configurable Reward Objective
`R = alpha * Quality - beta * Cost - gamma * Latency - delta * FailurePenalty` (with each term normalized to `[0, 1]` and safety constraints enforced prior to scoring).

## Safe Governance
Candidate policies remain in `candidate` or `shadow` state until evaluated on benchmark datasets and explicitly promoted by an authorized operator. One-step rollback restores the prior active policy version.
