"""Safe fetch of a job URL (SSRF guard). Never loosen these checks.

1. http/https only, no credentials, ports 80/443 only.
2. Every resolved address must be public (blocks private, loopback, link-local
   incl. 169.254.169.254, reserved, multicast, unspecified).
3. No automatic redirects: at most 3, each re-checked.
4. Byte cap, text/html or text/plain only, timeout.
"""
from __future__ import annotations

import ipaddress
import re
import socket
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

import requests
from bs4 import BeautifulSoup

from copilot.config import settings

MAX_REDIRECTS = 3
USER_AGENT = "Mozilla/5.0 (compatible; TailorJobFetcher/1.0)"
ALLOWED_TYPES = ("text/html", "text/plain", "application/xhtml+xml")


@dataclass
class FetchResult:
    text: str
    title: str | None
    ok: bool
    reason: str | None = None


def _ip_blocked(ip: ipaddress._BaseAddress) -> bool:
    mapped = getattr(ip, "ipv4_mapped", None)
    if mapped is not None:
        ip = mapped
    return (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved
            or ip.is_multicast or ip.is_unspecified or not ip.is_global)


def check_url(url: str) -> str | None:
    """Return a reason the URL is not allowed, or None if it is safe to request."""
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return "invalid URL"
    if parts.scheme not in ("http", "https"):
        return "only http and https links are allowed"
    if parts.username or parts.password:
        return "links with credentials are not allowed"
    try:
        port = parts.port
    except ValueError:
        return "invalid port"
    if port not in (None, 80, 443):
        return "only ports 80 and 443 are allowed"
    host = parts.hostname
    if not host:
        return "missing host"
    try:
        infos = socket.getaddrinfo(host, port or (443 if parts.scheme == "https" else 80),
                                   proto=socket.IPPROTO_TCP)
    except (socket.gaierror, UnicodeError):
        return "could not resolve host"
    if not infos:
        return "could not resolve host"
    for info in infos:
        addr = info[4][0].split("%", 1)[0]
        try:
            ip = ipaddress.ip_address(addr)
        except ValueError:
            return "bad address"
        if _ip_blocked(ip):
            return "host resolves to a private or reserved address"
    return None


def html_to_text(html: str) -> tuple[str, str | None]:
    soup = BeautifulSoup(html, "html.parser")
    title = soup.title.get_text(strip=True) if soup.title else None
    for tag in soup(["script", "style", "nav", "footer", "header", "noscript", "svg", "template"]):
        tag.decompose()
    root = soup.find("main") or soup.find("article") or soup.body or soup
    return clean_text(root.get_text("\n")), title


def clean_text(text: str) -> str:
    lines = [re.sub(r"[ \t ]+", " ", ln).strip() for ln in text.splitlines()]
    out = "\n".join(ln for ln in lines if ln)
    return out[: settings.max_jd_chars]


def safe_fetch(url: str) -> FetchResult:
    current = url.strip()
    resp = None
    for _ in range(MAX_REDIRECTS + 1):
        reason = check_url(current)
        if reason:
            return FetchResult("", None, False, reason)
        try:
            resp = requests.get(current, allow_redirects=False, stream=True,
                                timeout=settings.fetch_timeout_s,
                                headers={"User-Agent": USER_AGENT,
                                         "Accept": "text/html,text/plain"})
        except requests.RequestException:
            return FetchResult("", None, False, "could not reach the page")
        if resp.is_redirect or resp.status_code in (301, 302, 303, 307, 308):
            loc = resp.headers.get("Location")
            resp.close()
            if not loc:
                return FetchResult("", None, False, "redirect without a location")
            current = urljoin(current, loc)
            continue
        break
    else:
        return FetchResult("", None, False, "too many redirects")

    try:
        if resp.status_code != 200:
            return FetchResult("", None, False, f"page returned HTTP {resp.status_code}")
        ctype = resp.headers.get("Content-Type", "").split(";")[0].strip().lower()
        if ctype not in ALLOWED_TYPES:
            return FetchResult("", None, False, "page is not HTML or text")
        body = bytearray()
        for chunk in resp.iter_content(chunk_size=16384):
            body.extend(chunk)
            if len(body) >= settings.fetch_max_bytes:
                del body[settings.fetch_max_bytes:]
                break
    except requests.RequestException:
        return FetchResult("", None, False, "could not read the page")
    finally:
        resp.close()

    raw = bytes(body).decode(resp.encoding or "utf-8", errors="replace")
    if ctype == "text/plain":
        text, title = clean_text(raw), None
    else:
        text, title = html_to_text(raw)
    if len(text) < settings.min_jd_chars:
        return FetchResult(text, title, False, "page text too short (site may block fetching)")
    return FetchResult(text, title, True, None)
