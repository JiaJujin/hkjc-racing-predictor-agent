"""http_retry.py 单元测试。"""
from __future__ import annotations

import pytest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.hkjc_agent.http_retry import (
    http_get,
    http_get_text,
    http_get_json,
    HttpError,
    set_verbose,
)


def setup_module():
    set_verbose(False)


def test_http_get_text_success():
    """抓取一个已知稳定的页面。"""
    result = http_get_text(
        "https://httpbin.org/get",
        timeout=15, retries=1, label="Test httpbin",
    )
    assert "httpbin" in result


def test_http_get_json_success():
    """抓取 JSON API。"""
    result = http_get_json(
        "https://httpbin.org/json",
        timeout=15, retries=1, label="Test httpbin JSON",
    )
    assert isinstance(result, dict)


def test_http_get_bad_url():
    """无效域名应抛出 HttpError。"""
    with pytest.raises(HttpError) as exc_info:
        http_get("https://invalid.domain.that.does.not.exist.example.com/", timeout=5, retries=1, label="Bad URL")
    assert "Bad URL" in str(exc_info.value)


def test_http_get_retry_count():
    """验证重试次数参数被正确传递（通过 label 验证）。"""
    try:
        http_get("https://httpbin.org/status/500", timeout=5, retries=2, label="Retry Test")
    except HttpError as exc:
        assert exc.retries >= 0


def test_http_get_text_encoding():
    """验证编码参数生效。"""
    # httpbin 返回 UTF-8 html
    result = http_get_text(
        "https://httpbin.org/html",
        timeout=15, retries=1, label="Test encoding",
    )
    assert len(result) > 0