from __future__ import annotations

import contextlib
import time
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterator
from uuid import uuid4

from aco.security.redaction import redact_secrets

otel_trace: Any
try:
    from opentelemetry import trace as otel_trace
except Exception:  # pragma: no cover - optional dependency path
    otel_trace = None


@dataclass
class SpanRecord:
    span_id: str
    trace_id: str
    name: str
    started_at: datetime
    duration_ms: float
    attributes: dict[str, Any] = field(default_factory=dict)
    status: str = "ok"
    error: str | None = None


@dataclass
class MetricSample:
    name: str
    value: float
    labels: dict[str, str] = field(default_factory=dict)
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


class TelemetryRecorder:
    """OpenTelemetry-compatible tracer and Prometheus-exportable metrics store."""

    def __init__(self, service_name: str = "aco-runtime") -> None:
        self.service_name = service_name
        self.spans: list[SpanRecord] = []
        self.counters: dict[str, float] = defaultdict(float)
        self.histograms: dict[str, list[float]] = defaultdict(list)
        self._tracer = otel_trace.get_tracer(service_name) if otel_trace else None

    def increment(self, metric: str, amount: float = 1.0, **labels: str) -> None:
        key = self._metric_key(metric, labels)
        self.counters[key] += amount

    def observe(self, metric: str, value: float, **labels: str) -> None:
        key = self._metric_key(metric, labels)
        self.histograms[key].append(value)

    @contextlib.contextmanager
    def span(self, name: str, *, trace_id: str | None = None, **attributes: Any) -> Iterator[SpanRecord]:
        tid = trace_id or uuid4().hex
        sid = uuid4().hex[:16]
        started = datetime.now(timezone.utc)
        t0 = time.perf_counter()
        safe_attrs = redact_secrets(attributes)
        record = SpanRecord(
            span_id=sid,
            trace_id=tid,
            name=name,
            started_at=started,
            duration_ms=0.0,
            attributes=safe_attrs if isinstance(safe_attrs, dict) else {},
        )
        otel_cm = self._tracer.start_as_current_span(name) if self._tracer else contextlib.nullcontext()
        with otel_cm as otel_span:
            if otel_span is not None:
                for k, v in record.attributes.items():
                    otel_span.set_attribute(str(k), str(v))
            try:
                yield record
            except Exception as exc:
                record.status = "error"
                record.error = redact_secrets(f"{type(exc).__name__}: {exc}")
                raise
            finally:
                record.duration_ms = round((time.perf_counter() - t0) * 1000.0, 3)
                self.spans.append(record)
                if len(self.spans) > 2000:
                    self.spans = self.spans[-1000:]
                self.observe("aco_span_duration_ms", record.duration_ms, span=name, status=record.status)

    def render_prometheus(self) -> str:
        lines: list[str] = []
        for key, val in sorted(self.counters.items()):
            lines.append(f"{key} {val}")
        for key, samples in sorted(self.histograms.items()):
            if not samples:
                continue
            name_part, _, label_part = key.partition("{")
            lbl = "{" + label_part if label_part else ""
            lines.append(f"{name_part}_count{lbl} {len(samples)}")
            lines.append(f"{name_part}_sum{lbl} {sum(samples):.4f}")
        return "\n".join(lines) + ("\n" if lines else "")

    @staticmethod
    def _metric_key(metric: str, labels: dict[str, str]) -> str:
        if not labels:
            return metric
        formatted = ",".join(f'{k}="{v}"' for k, v in sorted(labels.items()))
        return f"{metric}{{{formatted}}}"
