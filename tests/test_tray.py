from __future__ import annotations

import socket
import sys

import pytest

from app import main as main_module
from app import tray as tray_module
from app.main import build_parser
from app.tray import TRAY_WINDOW_CLASS, CMD_EXIT, CMD_OPEN, TrayIcon, tray_icon_path, tray_supported


def test_parser_has_no_tray_flag():
    parser = build_parser()
    assert parser.parse_args([]).no_tray is False
    assert parser.parse_args(["--no-tray"]).no_tray is True


def test_tray_icon_path_points_to_existing_ico():
    path = tray_icon_path()
    assert path is not None
    assert path.is_file()
    assert path.suffix.lower() == ".ico"
    assert path.read_bytes()[:4] == b"\x00\x00\x01\x00"


def test_tray_window_class_and_menu_commands_are_stable():
    assert TRAY_WINDOW_CLASS == "XianyuRadarTrayWindow"
    assert CMD_OPEN != CMD_EXIT


def test_tray_supported_matches_platform():
    assert tray_supported() is (sys.platform == "win32")


def test_start_tray_skips_when_platform_not_supported(monkeypatch):
    created: list[object] = []
    monkeypatch.setattr(tray_module, "tray_supported", lambda: False)
    monkeypatch.setattr(tray_module, "TrayIcon", lambda *a, **k: created.append((a, k)))
    assert tray_module.start_tray("title", "http://127.0.0.1:8000") is None
    assert created == []


def test_start_tray_returns_none_when_icon_fails_to_attach(monkeypatch):
    class FailingTray:
        def __init__(self, *args, **kwargs):
            pass

        def start(self, wait: float = 3.0) -> bool:
            return False

    monkeypatch.setattr(tray_module, "tray_supported", lambda: True)
    monkeypatch.setattr(tray_module, "TrayIcon", FailingTray)
    assert tray_module.start_tray("title", "http://127.0.0.1:8000") is None


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_tray_icon_stop_before_start_is_safe():
    icon = TrayIcon("闲鱼行情雷达", "http://127.0.0.1:8000")
    assert icon.added is False
    icon.stop()
    assert icon.added is False


def test_frozen_exe_opens_browser_even_without_console(monkeypatch):
    monkeypatch.delenv("XY_OPEN_BROWSER", raising=False)
    assert main_module._should_open_browser(frozen=True, no_browser=False) is True
    assert main_module._should_open_browser(frozen=True, no_browser=True) is False
    assert main_module._should_open_browser(frozen=False, no_browser=False) is False


def test_open_browser_env_override(monkeypatch):
    monkeypatch.setenv("XY_OPEN_BROWSER", "0")
    assert main_module._should_open_browser(frozen=True, no_browser=False) is False
    monkeypatch.setenv("XY_OPEN_BROWSER", "1")
    assert main_module._should_open_browser(frozen=False, no_browser=False) is True


def test_ensure_stdio_replaces_missing_streams(monkeypatch):
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    main_module._ensure_stdio()
    assert sys.stdout is not None
    assert sys.stderr is not None


def test_port_probe_detects_free_port_and_missing_instance():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    assert main_module._port_listening("0.0.0.0", port) is False
    assert main_module._probe_running_instance(f"http://127.0.0.1:{port}") is False
