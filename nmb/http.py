"""Minimal HTTP fetch helper (urllib only) with bounded retries.

Every source receives a ``fetch`` callable so tests can inject recorded
fixtures and never touch the network:

    fetch(url, data=None, headers=None, timeout=30, retries=0, backoff=1.0)
        -> FetchResult(status, body, headers, url)
    raises FetchError on a non-retryable HTTP error or after retries exhaust.
"""

from __future__ import annotations

import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field

#: Honest identification for endpoints that do not care.
DEFAULT_USER_AGENT = (
    "NordicMaterialsBrief/0.1 (+https://nordicmaterialsbrief.example; "
    "stdlib urllib collector)"
)

#: Browser-like header set for origins that reject non-browser clients (ECHA).
BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": (
        "text/html,application/xhtml+xml,application/xml;q=0.9,"
        "image/avif,image/webp,*/*;q=0.8"
    ),
    "Accept-Language": "en-GB,en;q=0.9,sv;q=0.8,no;q=0.7,da;q=0.6,fi;q=0.5",
    "Cache-Control": "no-cache",
    "Pragma": "no-cache",
    "Upgrade-Insecure-Requests": "1",
}

#: Statuses worth a second attempt.
RETRY_STATUSES = frozenset({408, 425, 429, 500, 502, 503, 504})


class FetchError(Exception):
    """A fetch failed. ``status`` is 0 for transport-level failures."""

    def __init__(self, url: str, status: int, detail: str = ""):
        self.url = url
        self.status = status
        self.detail = detail
        super().__init__(f"fetch failed (HTTP {status or 'n/a'}) for {url}: {detail}")


@dataclass
class FetchResult:
    status: int
    body: bytes
    headers: dict = field(default_factory=dict)
    url: str = ""

    def text(self, encoding: str = "utf-8") -> str:
        return self.body.decode(encoding, "replace")


def fetch(
    url: str,
    *,
    data: bytes | None = None,
    headers: dict | None = None,
    timeout: float = 30.0,
    retries: int = 0,
    backoff: float = 1.0,
    sleep=time.sleep,
) -> FetchResult:
    """GET (or POST when ``data`` is given) ``url`` with optional retries."""
    send_headers = {"User-Agent": DEFAULT_USER_AGENT}
    if headers:
        send_headers.update(headers)
    method = "POST" if data is not None else "GET"
    attempts = retries + 1
    last: FetchError | None = None

    for attempt in range(attempts):
        request = urllib.request.Request(
            url, data=data, headers=send_headers, method=method
        )
        retryable = False
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return FetchResult(
                    status=getattr(response, "status", 200),
                    body=response.read(),
                    headers=dict(response.headers),
                    url=url,
                )
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                detail = (exc.read() or b"")[:400].decode("utf-8", "replace")
            except Exception:  # pragma: no cover - defensive
                detail = ""
            last = FetchError(url, exc.code, detail)
            retryable = exc.code in RETRY_STATUSES
        except urllib.error.URLError as exc:
            last = FetchError(url, 0, str(exc.reason))
            retryable = True
        except TimeoutError as exc:  # socket timeout surfaced directly
            last = FetchError(url, 0, f"timeout: {exc}")
            retryable = True

        if attempt < attempts - 1 and retryable:
            sleep(backoff * (2**attempt))
            continue
        raise last if last else FetchError(url, 0, "unknown failure")

    raise last if last else FetchError(url, 0, "unknown failure")  # pragma: no cover
