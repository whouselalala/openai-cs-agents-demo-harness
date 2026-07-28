from __future__ import annotations

from typing import Any

from app.config import Settings
from app.db import Database
from app.services.domain import DomainService


def create_domain_service(database: Database, settings: Settings) -> Any:
    """Create the configured airline domain adapter.

    Local mode is the stable default. MCP mode is loaded lazily so the core
    application remains runnable even when the optional MCP dependency is not
    installed.
    """

    if settings.domain_backend == "local":
        return DomainService(database)

    from app.services.mcp_domain import MCPDomainService

    return MCPDomainService(settings)
