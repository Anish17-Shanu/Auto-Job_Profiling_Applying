import ipaddress
import socket
from urllib.parse import urljoin, urlparse

import httpx

from app.core.config import settings
from app.providers.base import ProviderError
from app.providers.http import USER_AGENT

MAX_REDIRECTS = 5
MAX_BYTES = 4 * 1024 * 1024


def validate_public_url(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        raise ProviderError("Only http and https URLs are supported.")
    if parsed.username or parsed.password:
        raise ProviderError("URLs containing credentials are not allowed.")
    hostname = parsed.hostname
    if not hostname:
        raise ProviderError("The URL is missing a hostname.")
    if not settings.allow_private_url_import:
        if parsed.port not in (None, 80, 443):
            raise ProviderError("Only standard web ports are allowed.")
        try:
            addresses = {info[4][0] for info in socket.getaddrinfo(hostname, parsed.port or 443, proto=socket.IPPROTO_TCP)}
        except socket.gaierror as exc:
            raise ProviderError("The hostname could not be resolved.") from exc
        for address in addresses:
            ip = ipaddress.ip_address(address)
            if (
                ip.is_private
                or ip.is_loopback
                or ip.is_link_local
                or ip.is_multicast
                or ip.is_reserved
                or ip.is_unspecified
            ):
                raise ProviderError("Private and internal addresses are not allowed.")
    return url


def safe_fetch(url: str) -> tuple[bytes, str, str]:
    current = validate_public_url(url)
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml,application/json;q=0.9,*/*;q=0.5",
    }
    try:
        with httpx.Client(timeout=20, follow_redirects=False, headers=headers) as client:
            for _ in range(MAX_REDIRECTS + 1):
                with client.stream("GET", current) as response:
                    if response.status_code in {301, 302, 303, 307, 308}:
                        location = response.headers.get("location")
                        if not location:
                            raise ProviderError("Remote page redirected without a destination.")
                        current = validate_public_url(urljoin(current, location))
                        continue
                    if response.status_code in {401, 403}:
                        raise ProviderError("The remote site blocked access to that page.")
                    if response.status_code == 404:
                        raise ProviderError("The remote page was not found.")
                    if response.status_code == 429:
                        raise ProviderError("The remote site rate-limited this request.")
                    if response.status_code >= 400:
                        raise ProviderError(f"The remote site returned HTTP {response.status_code}.")
                    chunks: list[bytes] = []
                    size = 0
                    for chunk in response.iter_bytes():
                        size += len(chunk)
                        if size > MAX_BYTES:
                            raise ProviderError("The remote page is too large to import.")
                        chunks.append(chunk)
                    content_type = response.headers.get("content-type", "")
                    return b"".join(chunks), content_type, str(response.url)
    except httpx.TimeoutException as exc:
        raise ProviderError("The remote page timed out.") from exc
    except httpx.HTTPError as exc:
        raise ProviderError("The remote page could not be fetched.") from exc
    raise ProviderError("Too many redirects.")
