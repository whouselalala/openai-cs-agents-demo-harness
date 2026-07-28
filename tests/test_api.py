from __future__ import annotations

from fastapi.testclient import TestClient


def post_chat(client: TestClient, message: str, confirmation_number: str | None = None) -> dict:
    response = client.post(
        "/api/chat",
        json={"message": message, "confirmation_number": confirmation_number},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_health(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "healthy"
    assert payload["domain_backend"] == "local"


def test_metrics(client: TestClient) -> None:
    response = client.get("/api/metrics")
    assert response.status_code == 200
    assert response.json()["total_retries"] == 0


def test_simple_flight_query(client: TestClient) -> None:
    data = post_chat(client, "查询确认号 LL0EZ6 的航班状态和登机口。")
    assert data["run"]["status"] == "succeeded"
    assert data["run"]["current_agent"] == "Flight Information Agent"
    assert "FLT-123" in data["response"]
    assert len(data["run"]["tasks"]) == 1


def test_complex_flow_requires_approval_and_resumes(client: TestClient) -> None:
    data = post_chat(
        client,
        "确认号 IRROPS1 的航班延误导致错过转机，请改签到最早航班，安排酒店和餐食，并把座位调整到前排。",
    )
    run = data["run"]
    assert run["status"] == "waiting_approval"
    assert len(run["approvals"]) == 3
    assert all(item["status"] == "pending" for item in run["approvals"])

    final_run = run
    for approval in run["approvals"]:
        response = client.post(
            f"/api/approvals/{approval['id']}/decision",
            json={"decision": "approve", "decided_by": "pytest"},
        )
        assert response.status_code == 200, response.text
        final_run = response.json()

    assert final_run["status"] == "succeeded"
    assert len(final_run["tool_invocations"]) == 3
    assert all(item["status"] == "succeeded" for item in final_run["tool_invocations"])
    assert "执行成功" in final_run["final_response"]

    # Repeating the final decision cannot run the write tools again.
    last_approval = run["approvals"][-1]
    replay = client.post(
        f"/api/approvals/{last_approval['id']}/decision",
        json={"decision": "approve", "decided_by": "pytest"},
    )
    assert replay.status_code == 200
    assert len(replay.json()["tool_invocations"]) == 3


def test_rejected_cancellation_does_not_call_write_tool(client: TestClient) -> None:
    data = post_chat(client, "请取消确认号 LL0EZ6 的航班。")
    run = data["run"]
    assert run["status"] == "waiting_approval"
    assert len(run["approvals"]) == 1

    approval = run["approvals"][0]
    response = client.post(
        f"/api/approvals/{approval['id']}/decision",
        json={
            "decision": "reject",
            "decided_by": "pytest",
            "rejection_reason": "用户改变主意",
        },
    )
    assert response.status_code == 200
    final_run = response.json()
    assert final_run["status"] == "cancelled"
    assert final_run["tool_invocations"] == []


def test_out_of_scope(client: TestClient) -> None:
    data = post_chat(client, "请写一首关于草莓的诗。")
    assert data["run"]["status"] == "succeeded"
    assert "只能处理" in data["response"]


def test_rejected_rebook_blocks_dependent_seat_but_compensation_can_continue(
    client: TestClient,
) -> None:
    data = post_chat(
        client,
        "确认号 IRROPS1 的航班延误，请改签到最早航班，安排酒店和餐食，并把座位调整到前排。",
    )
    approvals = data["run"]["approvals"]
    by_type = {item["operation_type"]: item for item in approvals}

    decisions = {
        "rebook": "reject",
        "assign_seat": "approve",
        "compensation": "approve",
    }
    final_run = data["run"]
    for operation_type in ("rebook", "assign_seat", "compensation"):
        approval = by_type[operation_type]
        response = client.post(
            f"/api/approvals/{approval['id']}/decision",
            json={
                "decision": decisions[operation_type],
                "decided_by": "pytest",
                "rejection_reason": "保留原航班" if operation_type == "rebook" else None,
            },
        )
        assert response.status_code == 200, response.text
        final_run = response.json()

    assert final_run["status"] == "succeeded"
    assert [item["tool_name"] for item in final_run["tool_invocations"]] == [
        "issue_compensation"
    ]
    seat_task = next(item for item in final_run["tasks"] if item["task_key"].startswith("execute_assign_seat"))
    assert seat_task["status"] == "cancelled"
    assert seat_task["output"]["blocked"] is True
    assert "前置条件" in final_run["final_response"]
