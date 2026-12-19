from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from urllib.parse import quote

from .base import BaseSource, CrawlContext, CrawlPage, ListingDTO

ACTIVE_BUCKET_SECONDS = 12 * 3600
PRICE_TICK_SECONDS = 30 * 60

LOCATIONS = [
    "广东 深圳", "上海", "北京", "浙江 杭州", "江苏 南京", "四川 成都",
    "湖北 武汉", "福建 厦门", "广东 广州", "陕西 西安", "重庆", "山东 青岛",
]
SELLERS = [
    "数码小铺", "折腾玩家", "阿明二手", "极客小站", "城南数码", "小周严选",
    "老陈好物", "星尘数码", "阿凯回收", "木子优选", "大白科技", "青柠二手",
    "小梁同学", "海风数码", "顺子严选", "北岸科技", "七月好物", "小唐数码",
    "橙子严选", "老友记数码", "云帆科技", "柚子二手", "大白数码", "可乐严选",
]
CONDITIONS = ["全新未拆", "99新", "95新", "拆机", "自用"]

DDR5_SO_TITLES = [
    "英睿达 DDR5 5600 16G 笔记本内存 SO-DIMM 单条 拆机",
    "三星原装 DDR5 5600 16G 笔记本内存条 海力士颗粒",
    "海力士 DDR5 5600 16G 笔记本内存 全新未拆封 单条",
    "联想原装 DDR5 5600 16G 笔记本内存 拆机条 成色好",
    "镁光 DDR5 5600 16G 笔记本内存 SO-DIMM 99新",
    "惠普原装 DDR5 5600 16G 笔记本内存 升级替换拆下",
    "戴尔原装 DDR5 5600 16G 笔记本内存条 单条 16GB",
    "华硕天选拆机 DDR5 5600 16G 笔记本内存 海力士",
    "宏碁 DDR5 5600 16G 笔记本内存 单条 SO-DIMM 95新",
    "光威 DDR5 5600 16G 笔记本内存 弈系列 全新",
    "金百达 DDR5 5600 16G 笔记本内存 原厂颗粒 单条",
    "威刚 DDR5 5600 16G 笔记本内存 万紫千红 拆封",
    "海盗船 DDR5 5600 16G 笔记本内存 复仇者 单条",
    "英睿达 DDR5 5600 16G 笔记本内存 2Rx8 单条 16G",
    "海力士原厂 DDR5 5600 16G 笔记本内存 绿色PCB",
    "三星 DDR5 5600 16G SO-DIMM 笔记本内存 95新 无暗病",
    "联想拯救者拆机 DDR5 5600 16G 笔记本内存条",
    "机械革命拆机 DDR5 5600 16G 笔记本内存 单条",
    "雷神笔记本拆机 DDR5 5600 16G 内存 海力士颗粒",
    "神舟拆机 DDR5 5600 16G 笔记本内存 SO-DIMM",
    "英睿达 DDR5 5600 16G 笔记本内存 自用升级换下",
    "海力士 DDR5 5600 16G 笔记本内存 单条 包点亮",
    "三星 DDR5 5600 16G 笔记本内存 全新散条 单条",
    "镁光原厂 DDR5 5600 16G 笔记本内存 16GB 1Rx8",
    "威刚 DDR5 5600 16G 笔记本内存 游戏本升级拆机",
    "金士顿 DDR5 5600 16G 笔记本内存 单条 拆机",
    "七彩虹 DDR5 5600 16G 笔记本内存 全新 单条",
    "海力士 DDR5 5600 16G 笔记本内存 拆机 成色新 包邮",
]

DDR5_DESKTOP_TITLES = [
    "英睿达 DDR5 5600 16G 台式机内存 单条 拆机",
    "金百达 DDR5 5600 16G 台式机内存 银爵 单条",
    "光威 DDR5 5600 16G 台式机内存 天策 单条",
    "海力士 DDR5 5600 16G 台式机内存 原厂普条",
    "三星 DDR5 5600 16G 台式机内存 单条 16GB",
    "威刚 DDR5 5600 16G 台式机内存 万紫千红",
    "金士顿 DDR5 5600 16G 台式机内存 骇客神条",
    "海盗船 DDR5 5600 16G 台式机内存 复仇者 单条",
    "芝奇幻锋戟 DDR5 5600 16G 台式机内存 单条",
    "宏碁掠夺者 DDR5 5600 16G 台式机内存 单条",
    "阿斯加特 DDR5 5600 16G 台式机内存 女武神",
    "英睿达 DDR5 5600 16G 台式机内存 裸条 16G",
    "镁光 DDR5 5600 16G 台式机内存 原厂颗粒 单条",
    "海力士 DDR5 5600 16G 台式机内存 2Rx8 单条",
    "联想整机拆机 DDR5 5600 16G 台式机内存",
    "戴尔原装 DDR5 5600 16G 台式机内存 拆机条",
    "惠普拆机 DDR5 5600 16G 台式机内存 单条",
    "金百达 DDR5 5600 16G 台式机内存 黑爵 全新",
    "光威 DDR5 5600 16G 台式机内存 龙武 拆封",
    "威刚 XPG DDR5 5600 16G 台式机内存 单条",
    "海盗船 DDR5 5600 16G 台式机内存 马甲条",
    "英睿达 DDR5 5600 16G 台式机内存 自用升级换下",
    "海力士 DDR5 5600 16G 台式机内存 全新散条",
    "三星 DDR5 5600 16G 台式机内存 小绿条 单条",
    "金士顿 DDR5 5600 16G 台式机内存 普条 拆机",
    "玖合 DDR5 5600 16G 台式机内存 单条 全新",
    "朗科 DDR5 5600 16G 台式机内存 越影 单条",
    "英睿达 DDR5 5600 16G 台式机内存 16GB 单条 包邮",
]

SSD_TITLES = [
    "致态 TiPlus7100 1TB NVMe M.2 固态硬盘 PCIe4.0 拆封",
    "致态 TiPlus7100 1TB 固态硬盘 自用升级换下 国行",
    "致态 TiPlus7100 1TB M.2 固态 99新 带包装",
    "致态 TiPlus7100 1TB PCIe4.0 固态硬盘 通电少",
    "致态 TiPlus7100 1TB 笔记本扩容拆下 成色好",
    "致态 TiPlus7100 1TB 固态硬盘 全新未拆 五年质保",
    "致态 TiPlus7100 1TB NVMe 固态 海力士颗粒",
    "致态 TiPlus7100 1TB 台式机拆机 写入低",
    "致态 TiPlus7100 1TB 固态硬盘 95新 无掉盘",
    "致态 TiPlus7100 1TB 单面颗粒 笔记本可用",
    "致态 TiPlus7100 1TB M.2 2280 SSD 国行盒装",
    "致态 TiPlus7100 1TB 固态 升级 2T 出闲置",
    "致态 TiPlus7100 1TB PCIe4 固态硬盘 包邮",
    "致态 TiPlus7100 1TB 全新散片 未上机",
    "致态 TiPlus7100 1TB 拆机条 写入几十G",
    "致态 TiPlus7100 1TB 高速固态 适合游戏本",
    "致态 TiPlus7100 1TB 固态硬盘 京东自营购入",
    "致态 TiPlus7100 1TB NVMe 固态 成色新",
    "致态 TiPlus7100 1TB 台式机固态 无暗病",
    "致态 TiPlus7100 1TB 原厂正品 可验货",
    "致态 TiPlus7100 1TB M.2 固态 自用一年",
    "致态 TiPlus7100 1TB 固态硬盘 拆封未用",
    "致态 TiPlus7100 1TB 笔记本固态 单条 1T",
    "致态 TiPlus7100 1TB 固态硬盘 顺丰包邮",
    "致态 TiPlus7100 1TB 高性能 NVMe 固态",
    "致态 TiPlus7100 1TB 国行在保 成色 99 新",
    "致态 TiPlus7100 1TB 换本出 写入健康 100%",
    "致态 TiPlus7100 1TB M.2 SSD 原盒原码",
]

MOUSE_TITLES = [
    "罗技 MX Master 3S 无线办公鼠标 石墨黑 国行",
    "罗技 MX Master 3S 静音鼠标 自用出 成色好",
    "罗技 MX Master 3S 无线鼠标 拆封试用 带接收器",
    "罗技 MX Master 3S 办公鼠标 95新 功能全正常",
    "罗技 MX Master 3S 石墨黑 国行在保 箱说全",
    "罗技 MX Master 3S 无线蓝牙鼠标 99新 送充电线",
    "罗技 MX Master 3S 静音微动 二手 无打油",
    "罗技 MX Master 3S 鼠标 自用一年 成色不错",
    "罗技 MX Master 3S 商用办公鼠标 全新未拆",
    "罗技 MX Master 3S 无线鼠标 换新出闲置",
    "罗技 MX Master 3S 石墨黑 拆封未用 国行",
    "罗技 MX Master 3S 办公旗舰鼠标 包邮",
    "罗技 MX Master 3S 静音无线鼠标 电池健康",
    "罗技 MX Master 3S 鼠标 9成新 滚轮顺滑",
    "罗技 MX Master 3S 无线鼠标 带原装接收器",
    "罗技 MX Master 3S 人体工学鼠标 自用",
    "罗技 MX Master 3S 黑色 国行正品 支持验货",
    "罗技 MX Master 3S 鼠标 办公设计 静音升级",
    "罗技 MX Master 3S 蓝牙无线鼠标 成色新",
    "罗技 MX Master 3S 换 Mac 出 功能完美",
    "罗技 MX Master 3S 鼠标 京东购入 有发票",
    "罗技 MX Master 3S 雾白白 自用 成色 95 新",
    "罗技 MX Master 3S 无线鼠标 拆机 无盒",
    "罗技 MX Master 3S 静音办公鼠标 顺丰包邮",
    "罗技 MX Master 3S 鼠标 准新 仅拆封",
    "罗技 MX Master 3S 石墨黑 办公外设 自用",
    "罗技 MX Master 3S 无线鼠标 换设备出",
    "罗技 MX Master 3S 国行 成色好 包邮",
]

GENERIC_TITLES = [
    "{kw} 99新 自用出 成色好",
    "{kw} 拆封试用 箱说全 国行",
    "{kw} 全新未拆 正品 包邮",
    "{kw} 自用一年 功能正常 无暗病",
    "{kw} 升级换下 95新 带配件",
    "{kw} 京东购入 有发票 准新",
    "{kw} 闲置出 成色新 支持验货",
    "{kw} 拆机 功能完好 单件",
    "{kw} 国行在保 成色不错",
    "{kw} 全新散片 未使用",
    "{kw} 自用闲置 轻微使用痕迹",
    "{kw} 原装正品 顺丰包邮",
    "{kw} 95新 配件齐全 无拆修",
    "{kw} 准新 仅拆封 试了一下",
    "{kw} 换新出 功能完美",
    "{kw} 自提优先 可小刀",
    "{kw} 个人闲置 非商家",
    "{kw} 箱说全 成色 9 成新",
    "{kw} 全新未使用 送礼多余",
    "{kw} 二手正品 支持验货",
    "{kw} 自用出 无磕碰 无划痕",
    "{kw} 国行 功能正常 包邮",
    "{kw} 闲置数码 成色新",
    "{kw} 准新 带原包装 配件齐",
]


@dataclass(frozen=True)
class DemoCatalogItem:
    idx: int
    title: str
    base_price: float
    condition: str
    location: str
    seller: str
    want_base: int


@dataclass(frozen=True)
class CatalogKind:
    key: str
    label: str
    anchor: float
    titles: tuple[str, ...]
    keywords: tuple[str, ...] = ()


CATALOG_KINDS: dict[str, CatalogKind] = {
    "ddr5_so": CatalogKind("ddr5_so", "DDR5 SO 5600 16G", 369.0, tuple(DDR5_SO_TITLES)),
    "ddr5_desktop": CatalogKind("ddr5_desktop", "DDR5 5600 16G 台式机", 389.0, tuple(DDR5_DESKTOP_TITLES)),
    "ssd_1tb": CatalogKind("ssd_1tb", "致态 TiPlus7100 1TB", 459.0, tuple(SSD_TITLES)),
    "mouse": CatalogKind("mouse", "罗技 MX Master 3S", 389.0, tuple(MOUSE_TITLES)),
    "generic": CatalogKind("generic", "通用数码", 199.0, tuple(GENERIC_TITLES)),
}


def _unit(*parts: Any) -> float:
    raw = "|".join(str(p) for p in parts).encode("utf-8")
    digest = hashlib.sha256(raw).digest()
    return int.from_bytes(digest[:8], "big") / float(2**64)


def detect_kind(monitor: dict[str, Any]) -> str:
    text = f"{monitor.get('name', '')} {monitor.get('keyword', '')} {monitor.get('category', '')}".lower()
    if "ddr5" in text and any(k in text for k in ("so", "笔记本", "sodimm", "so-dimm", "内存条")):
        if not any(k in text for k in ("台式", "desktop")):
            return "ddr5_so"
    if "ddr5" in text or ("内存" in text and "ddr" in text):
        return "ddr5_desktop"
    if any(k in text for k in ("致态", "tiplus", "7100", "ssd", "固态", "nvme")):
        return "ssd_1tb"
    if any(k in text for k in ("mx master", "罗技", "鼠标")):
        return "mouse"
    return "generic"


def _kind_seed(kind: str) -> int:
    digest = hashlib.sha256(kind.encode("utf-8")).digest()
    return digest[0] % 17


def catalog_for(monitor: dict[str, Any]) -> tuple[str, list[DemoCatalogItem]]:
    kind = detect_kind(monitor)
    spec = CATALOG_KINDS[kind]
    keyword = str(monitor.get("keyword") or spec.label).strip() or spec.label
    titles = [t.format(kw=keyword) for t in spec.titles]
    items: list[DemoCatalogItem] = []
    for idx, title in enumerate(titles):
        base = spec.anchor * (0.86 + 0.30 * _unit(kind, idx, "base"))
        want = int(round(4 + 48 * _unit(kind, idx, "want") + (spec.anchor / max(base, 1.0)) * 6))
        items.append(
            DemoCatalogItem(
                idx=idx,
                title=title,
                base_price=round(base, 2),
                condition=CONDITIONS[int(_unit(kind, idx, "cond") * len(CONDITIONS)) % len(CONDITIONS)],
                location=LOCATIONS[int(_unit(kind, idx, "loc") * len(LOCATIONS)) % len(LOCATIONS)],
                seller=SELLERS[int(_unit(kind, idx, "seller") * len(SELLERS)) % len(SELLERS)],
                want_base=want,
            )
        )
    return kind, items


def platform_item_id(kind: str, idx: int) -> str:
    return f"demo-{kind}-{idx:02d}"


def is_active(kind: str, idx: int, ts: datetime) -> bool:
    bucket = int(ts.timestamp() // ACTIVE_BUCKET_SECONDS)
    seed = _kind_seed(kind)
    return ((idx * 5 + bucket * 2 + seed) % 17) >= 4


def demo_price(kind: str, item: DemoCatalogItem, ts: datetime, tick: int = 0) -> float:
    day = ts.timestamp() / 86400.0
    seed = _kind_seed(kind)
    market = 1.0 + 0.030 * math.sin(2 * math.pi * (day + 4 + seed) / 27.0) - 0.022 * math.sin(
        2 * math.pi * (day + 11) / 61.0
    )
    item_wave = 0.018 * math.sin(2 * math.pi * (day + item.idx * 1.7) / 9.0 + item.idx * 0.7)
    step = int(ts.timestamp() // PRICE_TICK_SECONDS)
    noise = (_unit(kind, item.idx, step) - 0.5) * 0.032
    tick_noise = 0.0
    if tick:
        tick_noise = (_unit(kind, item.idx, step, tick) - 0.5) * 0.024
    price = item.base_price * market * (1.0 + item_wave + noise + tick_noise)
    if item.base_price >= 100:
        return float(max(1, round(price / 5.0) * 5))
    return float(max(1, round(price)))


def demo_dto(
    monitor: dict[str, Any],
    kind: str,
    item: DemoCatalogItem,
    ts: datetime,
    tick: int = 0,
) -> ListingDTO:
    price = demo_price(kind, item, ts, tick)
    want = int(max(0, round(item.want_base * (1.0 + 0.35 * math.sin(2 * math.pi * ts.timestamp() / 86400.0 + item.idx))
                                         + (_unit(kind, item.idx, int(ts.timestamp() // 3600), "want") - 0.5) * 8)))
    keyword = str(monitor.get("keyword") or monitor.get("name") or CATALOG_KINDS[kind].label)
    return ListingDTO(
        platform_item_id=platform_item_id(kind, item.idx),
        title=item.title,
        price=price,
        original_price=None,
        image_url="",
        item_url="https://www.goofish.com/search?q=" + quote(keyword),
        seller_name=item.seller,
        seller_id=f"demo-seller-{item.idx % 17:02d}",
        location=item.location,
        condition=item.condition,
        want_count=want,
    )


def active_dtos(monitor: dict[str, Any], ts: datetime, tick: int = 0) -> list[ListingDTO]:
    kind, catalog = catalog_for(monitor)
    return [demo_dto(monitor, kind, item, ts, tick) for item in catalog if is_active(kind, item.idx, ts)]


def active_set(kind: str, total: int, ts: datetime) -> set[int]:
    return {idx for idx in range(total) if is_active(kind, idx, ts)}


def transitions(kind: str, total: int, start: datetime, end: datetime) -> list[tuple[datetime, str, int]]:
    """返回 (时间, 'new'|'sold', 目录下标) 事件列表，按时间升序。"""
    if end <= start:
        return []
    events: list[tuple[datetime, str, int]] = []
    first_bucket = int(start.timestamp() // ACTIVE_BUCKET_SECONDS)
    last_bucket = int(end.timestamp() // ACTIVE_BUCKET_SECONDS)
    for bucket in range(first_bucket + 1, last_bucket + 1):
        boundary = datetime.fromtimestamp(bucket * ACTIVE_BUCKET_SECONDS).astimezone()
        if boundary > end:
            break
        prev = {idx for idx in range(total) if ((idx * 5 + (bucket - 1) * 2 + _kind_seed(kind)) % 17) >= 4}
        curr = {idx for idx in range(total) if ((idx * 5 + bucket * 2 + _kind_seed(kind)) % 17) >= 4}
        for idx in sorted(curr - prev):
            events.append((boundary, "new", idx))
        for idx in sorted(prev - curr):
            events.append((boundary, "sold", idx))
    return events


class DemoSource(BaseSource):
    name = "demo"
    label = "演示数据"
    description = "内置离线行情模拟器：完整生成挂牌、成交、价格波动与 30 天历史曲线，不访问闲鱼。"
    requires_network = False

    async def fetch_page(self, monitor: dict[str, Any], page: int, ctx: CrawlContext) -> CrawlPage:
        if page > 1:
            return CrawlPage(items=[], has_more=False, total=0)
        now = datetime.now().astimezone()
        if ctx.monitor.get("_now"):
            now = ctx.monitor["_now"]
        items = active_dtos(monitor, now, tick=ctx.tick)
        ctx.log("debug", f"演示数据源生成 {len(items)} 条在售挂牌（批次 #{ctx.tick}）")
        return CrawlPage(items=items, has_more=False, total=len(items))
