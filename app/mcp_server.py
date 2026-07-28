from __future__ import annotations

import hmac
from typing import Any

from app.config import get_settings
from app.db import Database
from app.seed import seed_domain_data
from app.services.domain import DomainService

try:
    from mcp.server.fastmcp import FastMCP
except ImportError as exc:  # pragma: no cover - optional process entry point
    raise RuntimeError("请先安装 requirements.txt 中的 mcp 依赖。") from exc


settings = get_settings()
database = Database(settings.database_url)
database.create_schema()
seed_domain_data(database)
domain = DomainService(database)

mcp = FastMCP(
    "Airline Domain MCP",
    instructions=(
        "航空订单、航班和政策工具。读取工具可直接使用；写工具需要服务间共享密钥，"
        "并且应只由主应用的审批感知 ToolGateway 调用。"
    ),
    host=settings.mcp_host,
    port=settings.mcp_port,
    stateless_http=True,
    json_response=True,
)


def _authorize(shared_secret: str) -> None:
    if not hmac.compare_digest(shared_secret, settings.mcp_shared_secret):
        raise PermissionError("MCP 写工具认证失败。")


@mcp.tool()
async def get_booking(confirmation_number: str) -> dict[str, Any] | None:
    """按确认号读取订单。"""
    return await domain.get_booking(confirmation_number)


@mcp.tool()
async def get_flight(flight_number: str) -> dict[str, Any] | None:
    """读取单个航班。"""
    return await domain.get_flight(flight_number)


@mcp.tool()
async def get_itinerary_flights(confirmation_number: str) -> list[dict[str, Any]]:
    """读取订单行程内的全部航班。"""
    return await domain.get_itinerary_flights(confirmation_number)


@mcp.tool()
async def search_alternatives(origin: str, destination: str) -> list[dict[str, Any]]:
    """查询同起讫点的可用替代航班。"""
    return await domain.search_alternatives(origin, destination)


@mcp.tool()
async def get_policies(intents: list[str]) -> dict[str, str]:
    """根据业务意图查询演示政策。"""
    return await domain.get_policies(tuple(intents))


@mcp.tool()
async def rebook_flight(
    confirmation_number: str, new_flight_number: str, shared_secret: str
) -> dict[str, Any]:
    """执行已在主 Harness 中批准的改签。"""
    _authorize(shared_secret)
    return await domain.rebook_flight(confirmation_number, new_flight_number)


@mcp.tool()
async def cancel_booking(confirmation_number: str, shared_secret: str) -> dict[str, Any]:
    """执行已在主 Harness 中批准的取消。"""
    _authorize(shared_secret)
    return await domain.cancel_booking(confirmation_number)


@mcp.tool()
async def assign_seat(
    confirmation_number: str, flight_number: str, seat: str, shared_secret: str
) -> dict[str, Any]:
    """执行已在主 Harness 中批准的座位调整。"""
    _authorize(shared_secret)
    return await domain.assign_seat(confirmation_number, flight_number, seat)


@mcp.tool()
async def issue_compensation(
    confirmation_number: str,
    plan: dict[str, Any],
    operation_id: str,
    shared_secret: str,
) -> dict[str, Any]:
    """执行已在主 Harness 中批准且具备业务幂等键的赔偿发放。"""
    _authorize(shared_secret)
    return await domain.issue_compensation(confirmation_number, plan, operation_id)


@mcp.tool()
async def health() -> dict[str, str]:
    """MCP 航空领域服务健康检查。"""
    return await domain.health()


def main() -> None:
    mcp.run(transport="streamable-http")


if __name__ == "__main__":
    main()
