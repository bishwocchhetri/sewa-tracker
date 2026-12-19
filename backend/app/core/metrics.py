"""Tiny Prometheus-compatible metrics registry (no external dependency)."""
from __future__ import annotations

import threading
from collections import defaultdict

_lock = threading.Lock()
_requests: dict[tuple[str, str, int], int] = defaultdict(int)
_duration_sum: dict[tuple[str, str], float] = defaultdict(float)
_duration_count: dict[tuple[str, str], int] = defaultdict(int)
_in_progress = 0


def observe_request(method: str, path: str, status: int, duration_seconds: float) -> None:
    """Record one HTTP request."""
    global _in_progress
    with _lock:
        _requests[(method, path, status)] += 1
        _duration_sum[(method, path)] += duration_seconds
        _duration_count[(method, path)] += 1


def inc_in_progress(delta: int) -> None:
    """Adjust the in-progress request gauge."""
    global _in_progress
    with _lock:
        _in_progress += delta


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def render_prometheus() -> str:
    """Render metrics in Prometheus text exposition format."""
    lines: list[str] = [
        "# HELP sewa_http_requests_total Total HTTP requests.",
        "# TYPE sewa_http_requests_total counter",
    ]
    with _lock:
        for (method, path, status), count in sorted(_requests.items()):
            lines.append(f'sewa_http_requests_total{{method="{_escape(method)}",path="{_escape(path)}",status="{status}"}} {count}')
        lines += [
            "# HELP sewa_http_request_duration_seconds_sum Total request duration in seconds.",
            "# TYPE sewa_http_request_duration_seconds_sum counter",
        ]
        for (method, path), total in sorted(_duration_sum.items()):
            lines.append(f'sewa_http_request_duration_seconds_sum{{method="{_escape(method)}",path="{_escape(path)}"}} {total:.6f}')
        lines += [
            "# HELP sewa_http_request_duration_seconds_count Number of timed requests.",
            "# TYPE sewa_http_request_duration_seconds_count counter",
        ]
        for (method, path), count in sorted(_duration_count.items()):
            lines.append(f'sewa_http_request_duration_seconds_count{{method="{_escape(method)}",path="{_escape(path)}"}} {count}')
        lines += [
            "# HELP sewa_http_requests_in_progress Current in-progress requests.",
            "# TYPE sewa_http_requests_in_progress gauge",
            f"sewa_http_requests_in_progress {_in_progress}",
            "# HELP sewa_app_info Application build info.",
            "# TYPE sewa_app_info gauge",
            'sewa_app_info{service="sewa-tracker",version="1.0.0"} 1',
        ]
    return "\n".join(lines) + "\n"


def reset_metrics() -> None:
    """Clear all metrics (used by tests)."""
    with _lock:
        _requests.clear()
        _duration_sum.clear()
        _duration_count.clear()
