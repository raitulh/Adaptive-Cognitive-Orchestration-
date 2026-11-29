# ACO Execution Lifecycle & State Machine

## Execution States
`created` → `planning` → `validated` → `queued` → `running` → (`waiting_approval` | `retrying` | `recovering`) → (`completed` | `failed` | `cancelled` | `timed_out`)

## Task States
`pending` → `ready` → `claimed` → `running` → (`waiting` | `retrying`) → (`completed` | `failed` | `cancelled` | `skipped`)

## Optimistic Concurrency & Fencing
Every execution claim atomically increments `fencing_token` inside `SELECT ... FOR UPDATE SKIP LOCKED`. Lease renewals and terminal result writes check `worker_id` and `fencing_token` so a partitioned or slow worker cannot overwrite state after a lease expires and another worker reclaims the job.

## At-Least-Once Delivery + Idempotency
Distributed execution provides at-least-once delivery. Duplicate submissions respect `(project_id, idempotency_key)` uniqueness, and `TaskNode.idempotency_key` skips already-committed idempotent nodes upon checkpoint recovery.
