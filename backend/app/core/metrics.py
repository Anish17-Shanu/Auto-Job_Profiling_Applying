from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest

REQUEST_COUNT = Counter(
    "autojob_http_requests_total",
    "HTTP requests handled by the API.",
    ["method", "path", "status"],
)
REQUEST_DURATION = Histogram(
    "autojob_http_request_duration_seconds",
    "HTTP request latency.",
    ["method", "path"],
    buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10),
)
PROVIDER_SYNC_COUNT = Counter(
    "autojob_provider_sync_total",
    "Job source sync results.",
    ["provider", "status"],
)
APPLICATION_SUBMIT_COUNT = Counter(
    "autojob_application_submit_total",
    "Application submission outcomes.",
    ["adapter", "status"],
)


def record_request(method: str, path: str, status: int, duration_seconds: float) -> None:
    REQUEST_COUNT.labels(method=method, path=path, status=str(status)).inc()
    REQUEST_DURATION.labels(method=method, path=path).observe(duration_seconds)


def metrics_payload() -> tuple[bytes, str]:
    return generate_latest(), CONTENT_TYPE_LATEST
