"""Request hardening: host and origin checks, SSRF-safe page fetching, security headers, request IDs, logging and rate limits.

`fetch` checks every redirect hop with `validate_url` and, through unstructured's connection
adapter, checks the address it actually connects to, so DNS rebinding can't reach a private host.
"""
import ipaddress
import logging
import os
import re
import socket
import time
from threading import Lock
from uuid import uuid4
from urllib.parse import urljoin, urlsplit

import requests
from starlette.responses import JSONResponse
# shortcut: private helper of unstructured (pinned in uv.lock); test_security fails if it moves
from unstructured.safe_http import _SafeHTTPAdapter

MAX_URL_LENGTH = 2048
MAX_REDIRECTS = 5
MAX_PAGE_BYTES = 10 * 1024 * 1024
FETCH_TIMEOUT = (10, 30)  # connect, read between bytes (seconds)
FETCH_DEADLINE = 120  # whole download (seconds): a host trickling bytes can't hold a worker


def _blocked(address):
    ip = ipaddress.ip_address(address.split("%", 1)[0])  # drop an IPv6 zone such as %eth0
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    # is_global is False for loopback, private, link-local, reserved, unspecified and shared ranges
    return not ip.is_global or ip.is_multicast


def validate_url(url):
    """Raise ValueError with a message for the user if `url` must not be fetched.

    A hostname that does not resolve passes: the fetch then fails and the source is reported
    as unreachable. Set GROUNDWORK_ALLOW_PRIVATE_URLS=1 to allow private addresses."""
    if len(url) > MAX_URL_LENGTH:
        raise ValueError(f"URLs must be {MAX_URL_LENGTH} characters or shorter.")
    if any(char <= " " or char == "\x7f" for char in url):
        raise ValueError("URLs must not contain spaces or control characters.")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise ValueError(f"{url} is not a valid web address.") from exc
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError(f"{url} is not a web address. Use a full http:// or https:// URL.")
    if parts.username is not None or parts.password is not None:
        raise ValueError(f"{url} contains a user name or password. Remove it and try again.")
    if os.environ.get("GROUNDWORK_ALLOW_PRIVATE_URLS") == "1":
        return
    try:
        addresses = socket.getaddrinfo(parts.hostname, port or (443 if parts.scheme == "https" else 80),
                                       type=socket.SOCK_STREAM)
    except UnicodeError as exc:
        raise ValueError(f"{url} is not a valid web address.") from exc
    except socket.gaierror:
        return
    if any(_blocked(info[4][0]) for info in addresses):
        raise ValueError(f"{parts.hostname} points to a private or local network address, which Groundwork doesn't fetch.")


def fetch(url, headers):
    """Download a web page and return (body bytes, content type without parameters).

    Follows at most MAX_REDIRECTS redirects, validating each hop, and stops at MAX_PAGE_BYTES."""
    deadline = time.monotonic() + FETCH_DEADLINE
    with requests.Session() as session:
        if os.environ.get("GROUNDWORK_ALLOW_PRIVATE_URLS") != "1":
            session.trust_env = False  # an environment proxy would bypass the connect-time check
            session.mount("http://", _SafeHTTPAdapter())
            session.mount("https://", _SafeHTTPAdapter())
        for _ in range(MAX_REDIRECTS + 1):
            validate_url(url)
            with session.get(url, headers=headers, allow_redirects=False, stream=True, timeout=FETCH_TIMEOUT) as response:
                if response.is_redirect:
                    url = urljoin(response.url, response.headers["Location"])
                    continue
                response.raise_for_status()
                body = bytearray()
                # read1 returns what has arrived instead of waiting for a full 64 KiB
                while chunk := response.raw.read1(64 * 1024, decode_content=True):
                    if time.monotonic() > deadline:
                        raise ValueError(f"{url} took longer than {FETCH_DEADLINE} seconds to download.")
                    body += chunk
                    if len(body) > MAX_PAGE_BYTES:
                        raise ValueError(f"{url} is larger than {MAX_PAGE_BYTES // 1024 // 1024} MB.")
                content_type = response.headers.get("Content-Type")
                return bytes(body), content_type.split(";")[0].strip().lower() if content_type else None
        raise ValueError(f"{url} redirects more than {MAX_REDIRECTS} times.")


# 'unsafe-inline' styles: the page sets style attributes from markup and script (CSS custom properties).
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
       "font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
HEADERS = [(b"x-content-type-options", b"nosniff"), (b"referrer-policy", b"no-referrer"), (b"x-frame-options", b"DENY")]
REQUEST_ID = re.compile(r"[A-Za-z0-9._-]{1,64}")
access_log = logging.getLogger("groundwork.access")
RATE_LIMITED = {"/api/process", "/api/ask", "/api/evaluation", "/api/files", "/api/pdfs"}
_hits: dict[str, list[float]] = {}  # client address -> monotonic times of its recent limited requests
_hits_lock = Lock()


def retry_after(client):
    """Seconds until `client` may make another expensive request, or None if it may now.

    GROUNDWORK_RATE_LIMIT is requests per minute per client address (default 30, 0 turns it off)."""
    # shortcut: in-memory and per process, keyed by the socket peer; behind a proxy every user shares one key
    try:
        limit = int(os.environ.get("GROUNDWORK_RATE_LIMIT") or 30)
    except ValueError:
        logging.getLogger("groundwork").warning("GROUNDWORK_RATE_LIMIT is not a number; using 30")
        limit = 30
    if limit <= 0:
        return None
    try:
        if ipaddress.ip_address(client).version == 6:  # one IPv6 user can hold a whole /64
            client = str(ipaddress.ip_network(f"{client}/64", strict=False))
    except ValueError:
        pass
    now = time.monotonic()
    with _hits_lock:
        if len(_hits) > 10_000:  # forget idle clients so the table can't grow without bound
            for key in [k for k, times in _hits.items() if now - times[-1] >= 60]:
                del _hits[key]
        recent = [t for t in _hits.get(client, ()) if now - t < 60]
        if len(recent) >= limit:
            _hits[client] = recent
            return int(60 - (now - recent[0])) + 1
        _hits[client] = recent + [now]
        return None


LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


def _hostname(netloc):
    """Lowercase host without port or brackets, or None when malformed."""
    try:
        parts = urlsplit("//" + netloc)
        return None if "@" in netloc else parts.hostname
    except ValueError:
        return None


def refuse(method, host, origin):
    """(status, message) when a request comes through another website, or None to let it in.

    The app has no login, so the browser's own headers are what separates its page from other sites.
    Host: a foreign name means DNS rebinding, which would let that site read the library.
    Origin: browsers send it on cross-site writes, which could otherwise upload files or start paid runs.
    GROUNDWORK_ALLOWED_HOSTS adds comma-separated host names, for a reverse proxy or a LAN address."""
    extra = {h.strip().lower() for h in os.environ.get("GROUNDWORK_ALLOWED_HOSTS", "").split(",") if h.strip()}
    if _hostname(host) not in LOCAL_HOSTS | extra:
        return 400, "Unknown host. Open Groundwork at http://127.0.0.1, or add this host to GROUNDWORK_ALLOWED_HOSTS."
    if method in ("GET", "HEAD", "OPTIONS") or origin is None:  # tools such as curl send no Origin
        return None
    netloc = origin.partition("://")[2].lower()
    if netloc and (netloc == host.lower() or _hostname(netloc) in extra):
        return None
    return 403, "Requests from other websites are not allowed."


class SecurityMiddleware:
    """Host and origin checks, security headers, an X-Request-ID on every response, rate limits, and one log line per request.

    Plain ASGI rather than BaseHTTPMiddleware, so streamed responses and client disconnects
    pass through unchanged. Logs the path only: query strings can hold questions and quotes."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        received = dict(scope["headers"])
        incoming = received.get(b"x-request-id", b"").decode("latin-1")
        origin = received.get(b"origin")
        request_id = incoming if REQUEST_ID.fullmatch(incoming) else uuid4().hex
        status = 500
        start = time.perf_counter()

        async def send_with_headers(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = list(message.get("headers", []))
                present = {name.lower() for name, _ in headers}
                extra = [*HEADERS, (b"x-request-id", request_id.encode())]
                content_type = dict(headers).get(b"content-type", b"")
                # Swagger UI at /docs loads its script from a CDN and inlines its setup
                if content_type.startswith(b"text/html") and scope["path"] not in ("/docs", "/redoc"):
                    extra.append((b"content-security-policy", CSP.encode()))
                message = {**message, "headers": headers + [h for h in extra if h[0] not in present]}
            await send(message)

        try:
            refused = refuse(scope["method"], received.get(b"host", b"").decode("latin-1"),
                             None if origin is None else origin.decode("latin-1"))
            if refused:
                status_code, detail = refused
                await JSONResponse({"detail": detail}, status_code)(scope, receive, send_with_headers)
                return
            wait = None
            if scope["method"] == "POST" and scope["path"] in RATE_LIMITED:
                wait = retry_after((scope.get("client") or ("unknown",))[0])
            if wait:
                response = JSONResponse({"detail": f"Too many requests. Try again in {wait} seconds."}, 429,
                                        headers={"Retry-After": str(wait)})
                await response(scope, receive, send_with_headers)
            else:
                await self.app(scope, receive, send_with_headers)
        finally:
            access_log.info("method=%s path=%r status=%s duration_ms=%.0f request_id=%s", scope["method"], scope["path"], status,
                            (time.perf_counter() - start) * 1000, request_id)
