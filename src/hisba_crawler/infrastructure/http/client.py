"""httpx-based implementation of ``sites.base.Fetcher`` with politeness and retries."""

import logging
from collections.abc import Mapping
from types import TracebackType
from typing import Any, Self

import httpx
from tenacity import (
    AsyncRetrying,
    before_sleep_log,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential_jitter,
)

from hisba_crawler.config import HttpSettings
from hisba_crawler.infrastructure.http.rate_limiter import RateLimiter

logger = logging.getLogger(__name__)

_RETRYABLE_STATUS = frozenset({408, 425, 429, 500, 502, 503, 504})


def _is_retryable(exc: BaseException) -> bool:
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code in _RETRYABLE_STATUS
    return isinstance(exc, httpx.TransportError)


class HttpClient:
    def __init__(
        self,
        *,
        base_url: str,
        settings: HttpSettings,
        requests_per_second: float,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        self._client = httpx.AsyncClient(
            base_url=base_url,
            timeout=settings.timeout_seconds,
            headers={"User-Agent": settings.user_agent, **(headers or {})},
            follow_redirects=True,
        )
        self._limiter = RateLimiter(requests_per_second)
        self._max_attempts = settings.max_attempts

    async def get_text(self, url: str, params: Mapping[str, Any] | None = None) -> str:
        return (await self._request("GET", url, params)).text

    async def get_json(self, url: str, params: Mapping[str, Any] | None = None) -> Any:
        return (await self._request("GET", url, params)).json()

    async def post_json(
        self, url: str, params: Mapping[str, Any] | None = None, body: Any = None
    ) -> Any:
        return (await self._request("POST", url, params, body)).json()

    async def _request(
        self, method: str, url: str, params: Mapping[str, Any] | None, body: Any = None
    ) -> httpx.Response:
        retrying = AsyncRetrying(
            stop=stop_after_attempt(self._max_attempts),
            wait=wait_exponential_jitter(initial=1, max=30),
            retry=retry_if_exception(_is_retryable),
            before_sleep=before_sleep_log(logger, logging.WARNING),
            reraise=True,
        )
        async for attempt in retrying:
            with attempt:
                await self._limiter.acquire()
                response = await self._client.request(method, url, params=params, json=body)
                response.raise_for_status()
                return response
        raise AssertionError("unreachable: tenacity reraises on final failure")

    async def aclose(self) -> None:
        await self._client.aclose()

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.aclose()
