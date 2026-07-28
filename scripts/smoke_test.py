from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def main() -> None:
    app = create_app(
        Settings(
            app_env="test",
            database_url="sqlite://",
            agent_mode="deterministic",
            domain_backend="local",
        )
    )
    with TestClient(app) as client:
        health = client.get("/api/health")
        health.raise_for_status()
        chat = client.post(
            "/api/chat",
            json={"message": "查询确认号 LL0EZ6 的航班状态和登机口。"},
        )
        chat.raise_for_status()
        payload = chat.json()
        assert payload["run"]["status"] == "succeeded"
        assert "FLT-123" in payload["response"]
        print("Smoke test passed")
        print(payload["response"])


if __name__ == "__main__":
    main()
