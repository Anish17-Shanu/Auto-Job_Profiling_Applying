from typing import Any

import httpx

from app.providers.base import ProviderAuthError, ProviderError

USER_AGENT = "AutoJob/2.0 (self-hosted job application workspace)"
MAX_BYTES = 8 * 1024 * 1024


def fetch_json(
    url: str,
    *,
    params: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    auth: tuple[str, str] | None = None,
    timeout: float = 25.0,
    max_bytes: int = MAX_BYTES,
) -> Any:
    request_headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    if headers:
        request_headers.update(headers)
    try:
        with httpx.Client(timeout=timeout, follow_redirects=True) as client:
            with client.stream("GET", url, params=params, headers=request_headers, auth=auth) as response:
                _raise_for_status(response)
                chunks = []
                size = 0
                for chunk in response.iter_bytes():
                    size += len(chunk)
                    if size > max_bytes:
                        raise ProviderError("Provider response was too large.")
                    chunks.append(chunk)
                body = b"".join(chunks)
    except httpx.TimeoutException as exc:
        raise ProviderError("Provider request timed out.") from exc
    except httpx.HTTPError as exc:
        raise ProviderError("Provider request failed.") from exc
    try:
        return httpx.Response(200, content=body).json()
    except ValueError as exc:
        raise ProviderError("Provider returned an invalid JSON response.") from exc


def fetch_bytes(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    timeout: float = 20.0,
    max_bytes: int = 4 * 1024 * 1024,
) -> tuple[bytes, str, str]:
    request_headers = {"User-Agent": USER_AGENT}
    if headers:
        request_headers.update(headers)
    try:
        with httpx.Client(timeout=timeout, follow_redirects=True) as client:
            with client.stream("GET", url, headers=request_headers) as response:
                _raise_for_status(response)
                chunks = []
                size = 0
                for chunk in response.iter_bytes():
                    size += len(chunk)
                    if size > max_bytes:
                        raise ProviderError("Remote page was too large.")
                    chunks.append(chunk)
                content_type = response.headers.get("content-type", "")
                final_url = str(response.url)
    except httpx.TimeoutException as exc:
        raise ProviderError("Remote page timed out.") from exc
    except httpx.HTTPError as exc:
        raise ProviderError("Remote page could not be fetched.") from exc
    return b"".join(chunks), content_type, final_url


def _raise_for_status(response: httpx.Response) -> None:
    status = response.status_code
    if status < 400:
        return
    if status in {401, 403}:
        raise ProviderAuthError("The provider rejected the supplied credentials.")
    if status == 404:
        raise ProviderError("The provider could not find that board, company, or job.")
    if status == 429:
        raise ProviderError("The provider rate-limited this request. Try again later.")
    raise ProviderError(f"Provider returned HTTP {status}.")
