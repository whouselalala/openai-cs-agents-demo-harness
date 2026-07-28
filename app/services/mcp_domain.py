from __future__ import annotations

from typing import Any

from app.config import Settings
from app.services.domain import DomainError, TransientToolError


class MCPDomainService:
    """Streamable-HTTP MCP client implementing the DomainService interface."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def _call(self, name: str, arguments: dict[str, Any]) -> Any:
        try:
            from mcp import ClientSession
            from mcp.client.streamable_http import streamable_http_client
        except ImportError as exc:
            raise RuntimeError(
                "DOMAIN_BACKEND=mcp 需要安装 requirements.txt 中的 mcp 依赖。"
            ) from exc

        try:
            async with streamable_http_client(
                self.settings.mcp_server_url,
            ) as (read_stream, write_stream, _):
                async with ClientSession(read_stream, write_stream) as session:
                    await session.initialize()
                    result = await session.call_tool(name, arguments=arguments)
                    if result.isError:
                        texts = [getattr(item, "text", str(item)) for item in result.content]
                        raise DomainError("；".join(texts) or f"MCP 工具 {name} 执行失败。")
                    structured = getattr(result, "structuredContent", None)
                    if structured is not None:
                        return structured
                    for item in result.content:
                        text = getattr(item, "text", None)
                        if text is not None:
                            import json

                            try:
                                return json.loads(text)
                            except json.JSONDecodeError:
                                return text
                    return None
        except DomainError:
            raise
        except TimeoutError as exc:
            raise TransientToolError(f"MCP 工具 {name} 超时。") from exc
        except OSError as exc:
            raise TransientToolError(f"无法连接 MCP Server：{exc}") from exc

    async def get_booking(self, confirmation_number: str) -> dict[str, Any] | None:
        return await self._call("get_booking", {"confirmation_number": confirmation_number})

    async def get_flight(self, flight_number: str) -> dict[str, Any] | None:
        return await self._call("get_flight", {"flight_number": flight_number})

    async def get_itinerary_flights(self, confirmation_number: str) -> list[dict[str, Any]]:
        return await self._call(
            "get_itinerary_flights", {"confirmation_number": confirmation_number}
        )

    async def search_alternatives(self, origin: str, destination: str) -> list[dict[str, Any]]:
        return await self._call(
            "search_alternatives", {"origin": origin, "destination": destination}
        )

    async def get_policies(self, intents: tuple[str, ...]) -> dict[str, str]:
        return await self._call("get_policies", {"intents": list(intents)})

    async def rebook_flight(self, confirmation_number: str, new_flight_number: str) -> dict[str, Any]:
        return await self._call(
            "rebook_flight",
            {
                "confirmation_number": confirmation_number,
                "new_flight_number": new_flight_number,
                "shared_secret": self.settings.mcp_shared_secret,
            },
        )

    async def cancel_booking(self, confirmation_number: str) -> dict[str, Any]:
        return await self._call(
            "cancel_booking",
            {
                "confirmation_number": confirmation_number,
                "shared_secret": self.settings.mcp_shared_secret,
            },
        )

    async def assign_seat(self, confirmation_number: str, flight_number: str, seat: str) -> dict[str, Any]:
        return await self._call(
            "assign_seat",
            {
                "confirmation_number": confirmation_number,
                "flight_number": flight_number,
                "seat": seat,
                "shared_secret": self.settings.mcp_shared_secret,
            },
        )

    async def issue_compensation(
        self, confirmation_number: str, plan: dict[str, Any], operation_id: str
    ) -> dict[str, Any]:
        return await self._call(
            "issue_compensation",
            {
                "confirmation_number": confirmation_number,
                "plan": plan,
                "operation_id": operation_id,
                "shared_secret": self.settings.mcp_shared_secret,
            },
        )

    async def health(self) -> dict[str, str]:
        return await self._call("health", {})
