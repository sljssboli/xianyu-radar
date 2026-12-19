from __future__ import annotations

import pytest

from app.cookies import CookieParseError, is_loopback_host, normalize_cookie_input


def test_normalize_plain_cookie_header():
    info = normalize_cookie_input("t=abc123; _m_h5_tk=xyz_999; cookie2=deadbeef")
    assert info["cookie"] == "t=abc123; _m_h5_tk=xyz_999; cookie2=deadbeef"
    assert info["count"] == 3
    assert info["source"] == "header"
    assert info["length"] == len(info["cookie"])


def test_normalize_strips_prefix_newlines_and_duplicates():
    raw = "Cookie: a=1;\n b=2 ; a=3; invalid; c=x=y\r\n"
    info = normalize_cookie_input(raw)
    assert info["cookie"] == "a=3; b=2; c=x=y"
    assert info["names"] == ["a", "b", "c"]


def test_extract_cookie_from_curl_bash_style():
    curl = (
        "curl 'https://h5api.m.goofish.com/h5/mtop.taobao.idlemtopsearch.pc.search/1.0/?jsv=2.7.2&appKey=34839810' \\\n"
        "  -H 'accept: application/json' \\\n"
        "  -H 'cookie: t=abc; _m_h5_tk=token_123; cookie2=xyz' \\\n"
        "  -H 'referer: https://www.goofish.com/' --compressed"
    )
    info = normalize_cookie_input(curl)
    assert info["source"] == "curl"
    assert info["cookie"] == "t=abc; _m_h5_tk=token_123; cookie2=xyz"
    assert info["count"] == 3


def test_extract_cookie_from_curl_cmd_style_and_cookie_flag():
    cmd_curl = (
        'curl ^"https://h5api.m.goofish.com/h5/mtop.taobao.idlemtopsearch.pc.search/1.0/^" ^\n'
        '  -H ^"cookie: a=1; b=2^" ^\n'
        '  -H ^"user-agent: Mozilla/5.0^"'
    )
    info = normalize_cookie_input(cmd_curl)
    assert info["source"] == "curl"
    assert info["cookie"] == "a=1; b=2"

    cookie_flag = "curl 'https://www.goofish.com/' -b 'x=1; y=2'"
    assert normalize_cookie_input(cookie_flag)["cookie"] == "x=1; y=2"

    attached = "curl https://www.goofish.com/ --cookie='p=1; q=2'"
    assert normalize_cookie_input(attached)["cookie"] == "p=1; q=2"


def test_curl_without_cookie_raises_helpful_error():
    with pytest.raises(CookieParseError) as exc:
        normalize_cookie_input("curl 'https://www.goofish.com/' -H 'accept: */*'")
    assert "Cookie" in str(exc.value)


@pytest.mark.parametrize("raw", ["", "   ", "not-a-cookie", "no equals here", ";;;"])
def test_invalid_inputs_raise(raw):
    with pytest.raises(CookieParseError):
        normalize_cookie_input(raw)


def test_cookie_length_limit():
    huge = "a=" + "x" * 20000
    with pytest.raises(CookieParseError) as exc:
        normalize_cookie_input(huge)
    assert "16384" in str(exc.value)


def test_loopback_host_detection():
    assert is_loopback_host("127.0.0.1") is True
    assert is_loopback_host("::1") is True
    assert is_loopback_host("localhost") is True
    assert is_loopback_host("testclient") is True
    assert is_loopback_host("192.168.1.20") is False
    assert is_loopback_host("") is False
    assert is_loopback_host(None) is False
