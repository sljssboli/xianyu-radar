from __future__ import annotations

import argparse
import os
import sys
import threading
import time
import urllib.request
import webbrowser
from dataclasses import replace
from pathlib import Path

from .api import create_app, lan_urls
from .config import APP_NAME, APP_SUBTITLE, VERSION, get_settings
from .tray import start_tray, tray_supported


def _safe_write(text: str) -> None:
    stream = sys.stdout
    if stream is None:
        return
    try:
        stream.write(text + "\n")
        stream.flush()
    except Exception:
        pass


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="xianyu-radar",
        description=f"{APP_NAME} - {APP_SUBTITLE}",
    )
    parser.add_argument("--host", default=None, help="监听地址（默认 0.0.0.0，手机/平板可在局域网访问）")
    parser.add_argument("--port", type=int, default=None, help="监听端口（默认 8000）")
    parser.add_argument("--data-dir", default=None, help="数据目录（默认 ./data，Windows 分发版为 %%LOCALAPPDATA%%\\XianyuRadar）")
    parser.add_argument("--no-demo", action="store_true", help="不自动初始化演示数据")
    parser.add_argument("--no-browser", action="store_true", help="启动后不自动打开浏览器")
    parser.add_argument("--no-tray", action="store_true", help="不显示 Windows 系统托盘图标（默认显示，右键托盘图标可退出进程）")
    parser.add_argument("--no-scheduler", action="store_true", help="不启动后台定时巡检调度")
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {VERSION}")
    return parser


def _open_browser_when_ready(url: str, timeout: float = 25.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url + "/api/health", timeout=1.5) as response:
                if response.status == 200:
                    break
        except Exception:
            time.sleep(0.4)
    try:
        webbrowser.open(url)
    except Exception:
        pass


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    settings = get_settings()
    updates: dict[str, object] = {}
    if args.host:
        updates["host"] = args.host
    if args.port:
        updates["port"] = int(args.port)
    if args.data_dir:
        updates["data_dir"] = Path(args.data_dir).expanduser().resolve()
    if args.no_demo:
        updates["demo_seed"] = False
    settings = replace(settings, **updates)
    settings.data_dir.mkdir(parents=True, exist_ok=True)

    frozen = bool(getattr(sys, "frozen", False))
    browser_env = os.environ.get("XY_OPEN_BROWSER", "").strip().lower()
    if browser_env in {"1", "true", "yes", "on"}:
        open_browser = True
    elif browser_env in {"0", "false", "no", "off"}:
        open_browser = False
    else:
        open_browser = frozen and sys.stdout is not None
    if args.no_browser:
        open_browser = False

    app = create_app(settings, start_scheduler=not args.no_scheduler)

    import uvicorn

    local_url = f"http://127.0.0.1:{settings.port}"
    config = uvicorn.Config(
        app,
        host=settings.host,
        port=settings.port,
        log_level=settings.log_level,
        access_log=False,
    )
    server = uvicorn.Server(config)

    tray = None
    if not args.no_tray and tray_supported():
        tray = start_tray(
            title=f"{APP_NAME} v{VERSION}",
            url=local_url,
            on_exit=lambda: setattr(server, "should_exit", True),
        )

    if tray is not None:
        tray_status = "已启用（任务栏右下角图标：双击打开页面，右键 →「退出（关闭进程）」）"
    elif args.no_tray:
        tray_status = "已禁用（--no-tray）"
    elif tray_supported():
        tray_status = "初始化失败（仍可按 Ctrl+C 或关闭窗口停止）"
    else:
        tray_status = "当前系统不支持"

    lines = [
        "=" * 62,
        f"  {APP_NAME} v{VERSION}",
        f"  {APP_SUBTITLE}",
        "-" * 62,
        f"  数据目录: {settings.data_dir}",
        f"  本机访问: {local_url}",
    ]
    lan = [u for u in lan_urls(settings.port, settings.public_url) if u not in (local_url, f"http://127.0.0.1:{settings.port}")]
    for url in lan:
        lines.append(f"  局域网/远程访问: {url}")
    lines.extend(
        [
            "  手机 / 平板连接同一 Wi-Fi 后，用浏览器打开上面的局域网地址即可",
            f"  系统托盘: {tray_status}",
            "  停止服务: 托盘图标右键 →「退出（关闭进程）」，或按 Ctrl+C / 关闭窗口",
            "=" * 62,
        ]
    )
    _safe_write("\n".join(lines))

    if open_browser:
        threading.Thread(target=_open_browser_when_ready, args=(local_url,), daemon=True).start()

    try:
        server.run()
    finally:
        if tray is not None:
            tray.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
