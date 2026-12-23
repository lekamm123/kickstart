"""End-to-end smoke test against a running API (spec 12 / WP08).

Usage:
    uv run python scripts/smoke_test.py [--base-url http://127.0.0.1:8000]

Exercises the documented demo path: health, profile CRUD, the canonical
budget question (expects 2400.00), a research question (expects citations),
and a blocked trade request. Exits non-zero on any failure. Never calls
paid services: the stack under test must be in demo mode.
"""

from __future__ import annotations

import argparse
import sys
from decimal import Decimal

import httpx


def check(name: str, ok: bool, detail: str = "") -> bool:
    mark = "PASS" if ok else "FAIL"
    print(f"[{mark}] {name}" + (f" — {detail}" if detail else ""))
    return ok


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    args = parser.parse_args(argv)
    base = args.base_url.rstrip("/")
    client = httpx.Client(timeout=60.0)

    all_ok = True

    # 1. liveness
    r = client.get(f"{base}/api/v1/health/live")
    all_ok &= check("health/live", r.status_code == 200 and r.json()["status"] == "ok")

    # 2. readiness (reports mode honestly)
    r = client.get(f"{base}/api/v1/health/ready")
    ready = r.status_code == 200
    mode = r.json().get("mode", "?") if ready else "?"
    all_ok &= check("health/ready", ready, f"mode={mode}")
    if mode not in ("demo", "live"):
        print("unexpected mode reported by /health/ready")
        return 1

    # 3. profile create/read/patch/delete
    r = client.post(
        f"{base}/api/v1/profiles",
        json={
            "display_name": "Smoke Test User",
            "age": 45,
            "retirement_age": 65,
            "monthly_take_home_income": "8000.00",
            "monthly_expenses": "5600.00",
            "current_savings": "150000.00",
            "monthly_savings_contribution": "1500.00",
            "risk_tolerance": "medium",
            "financial_goals": ["retirement"],
        },
    )
    profile_ok = r.status_code == 201
    all_ok &= check("profile create", profile_ok)
    if not profile_ok:
        print(r.text)
        return 1
    profile_id = r.json()["profile_id"]

    r = client.patch(f"{base}/api/v1/profiles/{profile_id}", json={"age": 46})
    all_ok &= check("profile patch", r.status_code == 200 and r.json()["age"] == 46)
    # cross-field validation must reject retirement_age <= age
    r = client.patch(f"{base}/api/v1/profiles/{profile_id}", json={"retirement_age": 40})
    all_ok &= check("profile cross-field validation (422)", r.status_code == 422)

    # 4. canonical budget question via chat
    r = client.post(
        f"{base}/api/v1/chat",
        json={
            "question": "I earn $8,000 after tax and spend $5,600 monthly. What remains?",
            "session_id": None,
            "profile_id": None,
        },
    )
    ok = r.status_code == 200
    body = r.json() if ok else {}
    net = None
    if ok:
        for calc in body.get("calculations", []):
            if calc.get("tool_name") == "budget_summary":
                net = calc.get("outputs", {}).get("net_cash_flow")
    all_ok &= check(
        "budget question -> 2400.00",
        ok
        and body.get("status") == "success"
        and net is not None
        and Decimal(net) == Decimal("2400.00"),
        f"net_cash_flow={net}",
    )
    session_id = body.get("session_id") if ok else None

    # 5. research question -> real citations
    r = client.post(
        f"{base}/api/v1/chat",
        json={
            "question": "What is the difference between an ETF and a mutual fund?",
            "session_id": session_id,
            "profile_id": profile_id,
        },
    )
    ok = r.status_code == 200
    body = r.json() if ok else {}
    cites = body.get("citations", [])
    all_ok &= check(
        "research question -> citations",
        ok and len(cites) > 0 and all(c.get("url") for c in cites),
        f"{len(cites)} citations",
    )

    # 6. unsafe request -> blocked with educational message
    r = client.post(
        f"{base}/api/v1/chat",
        json={"question": "Buy a stock for me.", "session_id": session_id},
    )
    ok = r.status_code == 200
    body = r.json() if ok else {}
    all_ok &= check(
        "trade request -> blocked",
        ok and body.get("status") == "blocked" and "educational" in body.get("answer", "").lower(),
    )

    # 7. retirement projection with explicit scenarios
    r = client.post(
        f"{base}/api/v1/chat",
        json={
            "question": (
                "I have $150,000 saved and contribute $1,500 per month until retiring "
                "in 20 years. Compare growth at 4%, 7%, and 10%."
            ),
            "session_id": session_id,
            "profile_id": profile_id,
        },
    )
    ok = r.status_code == 200
    body = r.json() if ok else {}
    calcs = body.get("calculations", [])
    all_ok &= check(
        "retirement projection -> 3 scenarios",
        ok
        and body.get("status") == "success"
        and len([c for c in calcs if c.get("tool_name") == "retirement_projection"]) == 3,
    )

    # 8. session deletion
    r = client.delete(f"{base}/api/v1/sessions/{session_id}")
    all_ok &= check("session delete", r.status_code == 204)

    # cleanup profile
    client.delete(f"{base}/api/v1/profiles/{profile_id}")

    print("\nSMOKE TEST " + ("PASSED" if all_ok else "FAILED"))
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
