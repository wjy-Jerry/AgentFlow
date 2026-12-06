import os

from opentelemetry import trace

tracer = trace.get_tracer("agentflow")
_configured = False


def configure(service):
    """Tracing is optional; never attach SQL, prompt bodies, parameters, or credentials."""
    global _configured
    if _configured or not (os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT") or os.getenv("AF_TRACE_CONSOLE") == "1"):
        return
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter

    provider = TracerProvider(resource=Resource.create({"service.name": "agentflow-" + service}))
    if os.getenv("AF_TRACE_CONSOLE") == "1":
        provider.add_span_processor(BatchSpanProcessor(ConsoleSpanExporter()))
    if os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT"):
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    trace.set_tracer_provider(provider)
    _configured = True
