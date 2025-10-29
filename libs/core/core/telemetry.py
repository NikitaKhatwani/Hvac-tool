"""OpenTelemetry instrumentation setup."""

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

from core.config import get_settings


def init_telemetry(service_name: str | None = None, otlp_endpoint: str | None = None) -> None:
    """Initialize OpenTelemetry tracing (disabled by default)."""
    settings = get_settings()

    if not settings.otel_enabled:
        return

    resource = Resource.create({"service.name": service_name or settings.service_name})
    provider = TracerProvider(resource=resource)

    otlp_exporter = OTLPSpanExporter(endpoint=otlp_endpoint or settings.otel_endpoint)
    provider.add_span_processor(BatchSpanProcessor(otlp_exporter))

    trace.set_tracer_provider(provider)


def get_tracer(name: str) -> trace.Tracer:
    """Get a tracer instance for the given name."""
    return trace.get_tracer(name)
