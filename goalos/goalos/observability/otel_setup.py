from __future__ import annotations

import logging

from goalos.config import settings

log = logging.getLogger("goalos.otel")
_initialized = False


def init_otel() -> None:
    """验收：接入 OpenTelemetry（可导出 OTLP；默认至少初始化 TracerProvider）。"""
    global _initialized
    if _initialized or not settings.otel_enabled:
        return
    try:
        from opentelemetry import trace
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter

        resource = Resource.create({"service.name": settings.otel_service_name})
        provider = TracerProvider(resource=resource)

        endpoint = settings.otel_exporter_otlp_endpoint
        if endpoint:
            try:
                from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

                exporter = OTLPSpanExporter(endpoint=endpoint)
                provider.add_span_processor(BatchSpanProcessor(exporter))
                log.info("OTel OTLP exporter -> %s", endpoint)
            except Exception as exc:  # noqa: BLE001
                log.warning("OTLP exporter unavailable (%s); using console exporter", exc)
                provider.add_span_processor(BatchSpanProcessor(ConsoleSpanExporter()))
        else:
            # 无 OTLP 时仍启用 provider，便于与 Langfuse/本地联调；避免无导出器静默空跑
            provider.add_span_processor(BatchSpanProcessor(ConsoleSpanExporter()))

        trace.set_tracer_provider(provider)
        _initialized = True
        log.info("OpenTelemetry TracerProvider ready")
    except Exception as exc:  # noqa: BLE001
        if settings.require_stack:
            raise RuntimeError(f"OpenTelemetry 初始化失败: {exc}") from exc
        log.warning("OTel init skipped: %s", exc)


def get_tracer(name: str = "goalos"):
    init_otel()
    from opentelemetry import trace

    return trace.get_tracer(name)
