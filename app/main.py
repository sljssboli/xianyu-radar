from __future__ import annotations

import argparse
import json
import logging
import logging.handlers
import os
import socket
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

logger = logging.getLogger("xianyu_radar.main")


def _safe_write(text: str) -> None:
    stream = sys.stdout
    if stream is None:
        return
    try:
        stream.write(text + "\n")
        stream.flush()
    except Exception:
        pass


def _attach_parent_console() -> None:
    """无控制台的分发版 exe 从终端启动时附加到父控制台；双击启动则保持无窗口。"""
    if sys.platform != "win32" or (sys.stdout is not None and sys.stderr is not None):
        return
    try:
        import ctypes

        ATTACH_PARENT_PROCESS = -1
        if not ctypes.windll.kernel32.AttachConsole(ATTACH_PARENT_PROCESS):
            return
        for name in ("stdout", "stderr"):
            if getattr(sys, name) is None:
                setattr(sys, name, open("CONOUT$", "w", encoding="utf-8", errors="replace"))
    except Exception:
        pass


def _ensure_stdio() -> None:
    """彻底无控制台时把 stdout/stderr 指向空设备，避免第三方 print 因 None 报错。"""
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            try:
                setattr(sys, name, open(os.devnull, "w", encoding="utf-8", errors="replace"))
            except OSError:
                pass


def _configure_file_logging(log_path: Path) -> bool:
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        handler = logging.handlers.RotatingFileHandler(log_path, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    except OSError:
        return False
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(handler)
    return True


def _show_error(message: str) -> None:
    """无控制台的分发版出错时用系统弹窗提示，避免点击后毫无反应。"""
    if sys.platform != "win32" or sys.stderr is not None:
        return
    try:
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, message, f"{APP_NAME} v{VERSION}", 0x10)
    except Exception:
        pass


def _should_open_browser(frozen: bool, no_browser: bool) -> bool:
    browser_env = os.environ.get("XY_OPEN_BROWSER", "").strip().lower()
    if browser_env in {"1", "true", "yes", "on"}:
        open_browser = True
    elif browser_env in {"0", "false", "no", "off"}:
        open_browser = False
    else:
        open_browser = frozen
    if no_browser:
        open_browser = False
    return open_browser


def _port_listening(host: str, port: int) -> bool:
    target = "127.0.0.1" if host in {"", "0.0.0.0", "::"} else host
    try:
        with socket.create_connection((target, port), timeout=0.8):
            return True
    except OSError:
        return False


def _probe_running_instance(url: str) -> bool:
    try:
        with urllib.request.urlopen(url + "/api/health", timeout=1.5) as response:
            if response.status != 200:
                return False
            payload = json.loads(response.read().decode("utf-8", "replace"))
    except Exception:
        return False
    return bool(payload.get("ok")) and payload.get("app") == APP_NAME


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
    _attach_parent_console()
    _ensure_stdio()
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
    open_browser = _should_open_browser(frozen, args.no_browser)

    local_url = f"http://127.0.0.1:{settings.port}"

    if frozen:
        # 分发版没有控制台，日志落盘便于排查问题
        _configure_file_logging(settings.data_dir / "xianyu_radar.log")

    if _port_listening(settings.host, settings.port):
        if _probe_running_instance(local_url):
            _safe_write(f"{APP_NAME} v{VERSION} 已在运行：{local_url}")
            if open_browser:
                try:
                    webbrowser.open(local_url)
                except Exception:
                    pass
            return 0
        message = f"端口 {settings.port} 已被其他程序占用，{APP_NAME} 无法启动。\n可用 --port 指定其他端口，或关闭占用该端口的程序后重试。"
        _safe_write(message)
        _show_error(message)
        return 1

    app = create_app(settings, start_scheduler=not args.no_scheduler)

    import uvicorn

    config = uvicorn.Config(
        app,
        host=settings.host,
        port=settings.port,
        log_level=settings.log_level,
        access_log=False,
        log_config=None if frozen else uvicorn.config.LOGGING_CONFIG,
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
