"""Locust load test for public Sewa Tracker endpoints.

Usage (against a running server, ideally staging or local dev — never a live production database):
    backend/.venv/bin/locust -f scripts/loadtest.py --host http://127.0.0.1:8000 \
        --headless -u 50 -r 5 -t 2m --csv=loadtest --only-summary

Notes:
  * Unauthenticated public reads dominate realistic traffic. Authenticated citizen
    writes are intentionally not simulated here to avoid creating junk requests;
    extend with a seeded test account if write-path load is needed.
  * Server rate limits apply (TRACKING_LIMIT, VERIFY_LIMIT); 429 responses are expected
    if you push far beyond the configured per-IP limits from a single load generator.
"""
from __future__ import annotations

import random

from locust import HttpUser, between, task

TRACKING_CODES = [
    "W1-2083-000001-EN",  # may or may not exist; 404/200 both exercise the lookup path
    "W1-2083-000002-NE",
    "W1-2083-000003-EN",
]


class PublicVisitor(HttpUser):
    """Simulates a citizen browsing services, checking status and reading help pages."""

    wait_time = between(1, 3)

    def on_start(self) -> None:
        self.service_ids: list[int] = []
        try:
            response = self.client.get("/api/v1/public/services", name="/api/v1/public/services")
            if response.status_code == 200:
                self.service_ids = [item["id"] for item in response.json().get("items", [])]
        except Exception:
            self.service_ids = []

    @task(5)
    def list_services(self) -> None:
        self.client.get("/api/v1/public/services", name="/api/v1/public/services")

    @task(3)
    def service_detail(self) -> None:
        if self.service_ids:
            service_id = random.choice(self.service_ids)
            self.client.get(f"/api/v1/public/services/{service_id}", name="/api/v1/public/services/[id]")

    @task(2)
    def track_request(self) -> None:
        code = random.choice(TRACKING_CODES)
        # Unknown tracking codes legitimately return 404; that is a successful lookup path, not a failure.
        with self.client.get(f"/api/v1/track/{code}", name="/api/v1/track/[code]", catch_response=True) as response:
            if response.status_code in (200, 404):
                response.success()
            else:
                response.failure(f"Unexpected status {response.status_code}")

    @task(2)
    def health(self) -> None:
        self.client.get("/api/v1/health", name="/api/v1/health")

    @task(1)
    def landing_assets(self) -> None:
        self.client.get("/", name="/ (SPA shell)")
        self.client.get("/js/app.js", name="/js/app.js")
