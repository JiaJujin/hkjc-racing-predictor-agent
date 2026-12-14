"""统一 HTTP 重试模块 — 所有 scraper 共用。

用法:
    from src.hkjc_agent.http_retry import http_get

    html = http_get(url, timeout=30, retries=3, label="HKJC Results").decode("utf-8")
    data = http_get_json(request, timeout=15, label="on.cc Odds")
"""

from __future__ import annotations

import json
import sys
import time
from http.client import IncompleteRead
from urllib.request import Request, urlopen


class HttpError(RuntimeError):
    """可重试的 HTTP 错误，附带 label 和重试次数。"""
    def __init__(self, message: str, *, label: str = "", retries: int = 0):
        super().__init__(message)
        self.label = label
        self.retries = retries


def http_get(
    url_or_request,
    *,
    timeout: int = 30,
    retries: int = 3,
    backoff: float = 1.5,
    label: str = "HTTP",
) -> bytes:
    """GET 请求，自动重试 + 退避 + 日志。

    Args:
        url_or_request: str URL 或 urllib.request.Request
        timeout: 单次请求超时秒数
        retries: 最大重试次数（总尝试 = retries + 1）
        backoff: 退避倍数，第 n 次重试等待 backoff^n 秒
        label: 日志/异常标识

    Returns:
        响应体 bytes

    Raises:
        HttpError: 所有重试用尽
    """
    req = url_or_request if isinstance(url_or_request, Request) else Request(
        url_or_request,
        headers={"User-Agent": "Mozilla/5.0 HKJCAnalysisAgent/0.2"},
    )

    last_error: HttpError | None = None
    max_attempts = retries + 1

    for attempt in range(1, max_attempts + 1):
        try:
            with urlopen(req, timeout=timeout) as resp:
                data = resp.read()
                if attempt > 1:
                    _log(f"[{label}] 第 {attempt} 次尝试成功", force=False)
                return data
        except IncompleteRead as exc:
            if exc.partial:
                _log(f"[{label}] 部分读取 ({len(exc.partial)} bytes)，视为成功", force=False)
                return exc.partial
            last_error = HttpError(
                f"{label} 连接中断（未收到数据）",
                label=label, retries=attempt - 1,
            )
        except TimeoutError:
            last_error = HttpError(
                f"{label} 请求超时 ({timeout}s)",
                label=label, retries=attempt - 1,
            )
        except Exception as exc:
            msg = str(exc).strip()
            if not msg:
                msg = f"{exc.__class__.__name__}"
            last_error = HttpError(
                f"{label} 请求失败: {msg}",
                label=label, retries=attempt - 1,
            )

        if attempt < max_attempts:
            wait = backoff ** attempt
            _log(f"[{label}] 第 {attempt} 次失败，{wait:.1f}s 后重试 ({attempt}/{max_attempts - 1}): {last_error}", force=False)
            time.sleep(wait)

    # 所有重试用尽
    assert last_error is not None
    _log(f"[{label}] 所有 {max_attempts} 次尝试均失败: {last_error}", force=True)
    raise last_error


def http_get_json(
    url_or_request,
    *,
    timeout: int = 30,
    retries: int = 3,
    backoff: float = 1.5,
    label: str = "HTTP JSON",
) -> dict | list:
    """http_get + JSON 解析。

    Raises:
        HttpError: 网络或解析失败
    """
    data = http_get(url_or_request, timeout=timeout, retries=retries, backoff=backoff, label=label)
    try:
        return json.loads(data.decode("utf-8", errors="replace"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise HttpError(f"{label} JSON 解析失败: {exc}", label=label) from exc


def http_get_text(
    url_or_request,
    *,
    timeout: int = 30,
    retries: int = 3,
    backoff: float = 1.5,
    label: str = "HTTP",
    encoding: str = "utf-8",
) -> str:
    """http_get + 文本解码。"""
    data = http_get(url_or_request, timeout=timeout, retries=retries, backoff=backoff, label=label)
    return data.decode(encoding, errors="replace")


def _log(msg: str, *, force: bool = False):
    """统一日志到 stderr。force=True 总是输出，否则只在 verbose 环境输出。"""
    if force or _verbose():
        print(f"  {msg}", file=sys.stderr)


_verbose_flag: bool | None = None


def _verbose() -> bool:
    global _verbose_flag
    if _verbose_flag is None:
        _verbose_flag = sys.stderr.isatty()
    return _verbose_flag


def set_verbose(v: bool):
    """控制 http_retry 内部日志输出。"""
    global _verbose_flag
    _verbose_flag = v