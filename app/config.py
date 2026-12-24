from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

APP_NAME = "闲鱼行情雷达"
APP_ID = "xianyu-radar"
APP_SUBTITLE = "Goofish Radar · 二手行情监控与拟人化巡检"
VERSION = "1.0.12"


def _project_root() -> Path:
    return Path(__file__).resolve().parent.parent


def _default_data_dir() -> Path:
    env = os.environ.get("XY_DATA_DIR", "").strip()
    if env:
        return Path(env).expanduser().resolve()
    if getattr(sys, "frozen", False):
        base = os.environ.get("LOCALAPPDATA") or str(Path.home())
        return Path(base) / "XianyuRadar"
    return _project_root() / "data"


def _static_dir() -> Path:
    env = os.environ.get("XY_STATIC_DIR", "").strip()
    if env:
        return Path(env).expanduser().resolve()
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(getattr(sys, "_MEIPASS")) / "static"
    return _project_root() / "static"


def browser_extension_dir() -> Path:
    env = os.environ.get("XY_EXTENSION_DIR", "").strip()
    if env:
        return Path(env).expanduser().resolve()
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(getattr(sys, "_MEIPASS")) / "browser-extension"
    return _project_root() / "browser-extension"


@dataclass
class AppSettings:
    data_dir: Path
    static_dir: Path
    host: str = "0.0.0.0"
    port: int = 8000
    demo_seed: bool = True
    xianyu_cookie: str = ""
    log_level: str = "info"
    public_url: str = ""
    version: str = VERSION
    ai_enabled: bool = False
    ai_api_key: str = ""
    ai_base_url: str = ""
    ai_model: str = ""


def get_settings() -> AppSettings:
    try:
        port = int(os.environ.get("XY_PORT", "8000"))
    except ValueError:
        port = 8000
    demo_seed = os.environ.get("XY_DEMO_SEED", "1").strip().lower() not in {"0", "false", "no", "off"}
    ai_enabled = os.environ.get("XY_AI_ENABLED", "").strip().lower() in {"1", "true", "yes", "on"}
    return AppSettings(
        data_dir=_default_data_dir(),
        static_dir=_static_dir(),
        host=os.environ.get("XY_HOST", "0.0.0.0"),
        port=port,
        demo_seed=demo_seed,
        xianyu_cookie=os.environ.get("XY_XIANYU_COOKIE", "").strip(),
        log_level=os.environ.get("XY_LOG_LEVEL", "info").lower(),
        public_url=os.environ.get("XY_PUBLIC_URL", "").strip().rstrip("/"),
        ai_enabled=ai_enabled,
        ai_api_key=os.environ.get("XY_AI_API_KEY", "").strip(),
        ai_base_url=os.environ.get("XY_AI_BASE_URL", "").strip().rstrip("/"),
        ai_model=os.environ.get("XY_AI_MODEL", "").strip(),
    )
