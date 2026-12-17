"""Integration tests for the FastAPI dashboard endpoints and exports."""

from __future__ import annotations

from fastapi.testclient import TestClient

from engine import STUDENT_NAME, STUDENT_SRN
from web.app import create_app


def test_dashboard_and_attribution_endpoints() -> None:
    app = create_app(auto_start=True)
    with TestClient(app) as client:
        html_res = client.get("/")
        assert html_res.status_code == 200
        assert STUDENT_NAME in html_res.text
        assert STUDENT_SRN in html_res.text

        attr_res = client.get("/api/attribution")
        assert attr_res.status_code == 200
        assert attr_res.json()["name"] == STUDENT_NAME
        assert attr_res.json()["srn"] == STUDENT_SRN


def test_config_control_and_export_routes() -> None:
    app = create_app(auto_start=True)
    with TestClient(app) as client:
        # Update N and timings
        cfg_res = client.post(
            "/api/config",
            json={
                "num_philosophers": 7,
                "think_time_ms": 50,
                "eat_time_ms": 50,
                "speed": 2.0,
            },
        )
        assert cfg_res.status_code == 200
        assert cfg_res.json()["config"]["num_philosophers"] == 7
        assert len(cfg_res.json()["philosophers"]) == 7

        # Invalid N rejected
        bad_res = client.post("/api/config", json={"num_philosophers": 2})
        assert bad_res.status_code == 422

        # Live mode switching & controls
        for action, mode in [
            ("switch_mode", "resource_hierarchy"),
            ("switch_mode", "waiter_semaphore"),
            ("pause", None),
            ("step", None),
            ("resume", None),
            ("reset", None),
        ]:
            payload = {"action": action}
            if mode:
                payload["mode"] = mode
            res = client.post("/api/control", json=payload)
            assert res.status_code == 200

        # Exports contain Student Name and SRN
        json_exp = client.get("/api/export/json")
        assert json_exp.status_code == 200
        assert "attachment" in json_exp.headers["content-disposition"]
        assert json_exp.json()["student_attribution"]["name"] == STUDENT_NAME
        assert json_exp.json()["student_attribution"]["srn"] == STUDENT_SRN

        csv_exp = client.get("/api/export/csv")
        assert csv_exp.status_code == 200
        assert "attachment" in csv_exp.headers["content-disposition"]
        assert STUDENT_NAME in csv_exp.text
        assert STUDENT_SRN in csv_exp.text
