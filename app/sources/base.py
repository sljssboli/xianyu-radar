from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable


class SourceError(RuntimeError):
    """数据源返回了不可用结果。"""


class ChallengeDetected(SourceError):
    """平台触发登录/验证码/风控校验时抛出，调用方必须停止并冷却，禁止绕过。"""

    def __init__(self, reason: str, url: str = "", status_code: int | None = None):
        super().__init__(reason)
        self.reason = reason
        self.url = url
        self.status_code = status_code


class BudgetExceeded(SourceError):
    """达到配置的每日请求预算。"""


@dataclass
class ListingDTO:
    platform_item_id: str
    title: str
    price: float
    original_price: float | None = None
    image_url: str = ""
    item_url: str = ""
    seller_name: str = ""
    seller_id: str = ""
    location: str = ""
    condition: str = ""
    want_count: int = 0
    published_at: str = ""


@dataclass
class CrawlPage:
    items: list[ListingDTO] = field(default_factory=list)
    has_more: bool = False
    total: int | None = None


@dataclass
class CrawlContext:
    monitor: dict[str, Any]
    run_id: int
    settings: dict[str, Any]
    cookie: str
    tick: int
    log: Callable[[str, str], None]
    before_request: Callable[[], Awaitable[None]]
    sleep: Callable[[float], Awaitable[None]]


class BaseSource:
    name: str = "base"
    label: str = "数据源"
    description: str = ""
    requires_network: bool = False

    async def fetch_page(self, monitor: dict[str, Any], page: int, ctx: CrawlContext) -> CrawlPage:
        raise NotImplementedError

    async def close(self) -> None:
        return None

    def reset_session(self) -> None:
        return None

    def session_info(self) -> dict[str, Any]:
        return {"name": self.name, "requires_network": self.requires_network}

    def describe(self) -> dict[str, Any]:
        return {
            "id": self.name,
            "label": self.label,
            "description": self.description,
            "requires_network": self.requires_network,
        }
