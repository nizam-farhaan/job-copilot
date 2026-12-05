"""SSRF guard. DNS and HTTP are mocked: no network."""
import dataclasses
import ipaddress
import socket

import pytest
import requests

from copilot.services import fetch
from copilot.services.fetch import check_url, html_to_text, safe_fetch

PUBLIC_IP = "93.184.216.34"
JD_HTML = ("<html><head><title>Backend Engineer - Acme</title><script>evil()</script></head>"
           "<body><nav>Home Jobs</nav><main><h1>Backend Engineer</h1><p>"
           + "We need Python, Kafka and PostgreSQL experience. " * 20 +
           "</p></main><footer>Footer links</footer></body></html>")


def fake_dns(mapping_):
    def getaddrinfo(host, port, *a, **k):
        try:
            ipaddress.ip_address(host)          # literals resolve to themselves
            mapping = {**mapping_, host: host}
        except ValueError:
            mapping = mapping_
        if host not in mapping:
            raise socket.gaierror("no such host")
        ip = mapping[host]
        fam = socket.AF_INET6 if ":" in ip else socket.AF_INET
        return [(fam, socket.SOCK_STREAM, 6, "", (ip, port))]
    return getaddrinfo


class FakeResp:
    def __init__(self, status=200, headers=None, body=b"", encoding="utf-8"):
        self.status_code = status
        self.headers = headers or {"Content-Type": "text/html; charset=utf-8"}
        self._body = body
        self.encoding = encoding
        self.closed = False

    @property
    def is_redirect(self):
        return self.status_code in (301, 302, 303, 307, 308) and "Location" in self.headers

    def iter_content(self, chunk_size=1):
        for i in range(0, len(self._body), chunk_size):
            yield self._body[i:i + chunk_size]

    def close(self):
        self.closed = True


@pytest.fixture
def net(monkeypatch):
    """Install fake DNS + HTTP. Returns (dns_map, routes, calls)."""
    dns = {"jobs.example.com": PUBLIC_IP, "localhost": "127.0.0.1",
           "internal.example.com": "10.0.0.5", "metadata.google.internal": "169.254.169.254",
           "v6local.example.com": "::1", "mapped.example.com": "::ffff:127.0.0.1"}
    routes: dict[str, FakeResp] = {}
    calls: list[str] = []
    monkeypatch.setattr(socket, "getaddrinfo", fake_dns(dns))

    def fake_get(url, **kwargs):
        assert kwargs.get("allow_redirects") is False
        assert kwargs.get("timeout")
        calls.append(url)
        if url not in routes:
            raise requests.ConnectionError("unrouted")
        return routes[url]
    monkeypatch.setattr(fetch.requests, "get", fake_get)
    return dns, routes, calls


@pytest.mark.parametrize("url", [
    "http://localhost/admin",
    "http://127.0.0.1/",
    "http://10.0.0.1/",
    "http://169.254.169.254/computeMetadata/v1/",
    "http://metadata.google.internal/",
    "http://internal.example.com/",
    "http://[::1]/",
    "http://v6local.example.com/",
    "http://mapped.example.com/",
    "http://0.0.0.0/",
    "http://192.168.1.1/",
    "http://100.64.0.1/",
])
def test_blocks_private_and_internal(net, url):
    _, _, calls = net
    res = safe_fetch(url)
    assert not res.ok and "private" in res.reason
    assert calls == []          # never even requested


@pytest.mark.parametrize("url,why", [
    ("file:///etc/passwd", "http"),
    ("ftp://jobs.example.com/x", "http"),
    ("gopher://jobs.example.com/", "http"),
    ("http://user:pass@jobs.example.com/", "credentials"),
    ("http://jobs.example.com:8080/", "port"),
    ("https://nosuchhost.invalid/", "resolve"),
])
def test_rejects_bad_urls(net, url, why):
    reason = check_url(url)
    assert reason and why in reason


def test_redirect_to_private_ip_blocked(net):
    _, routes, calls = net
    routes["https://jobs.example.com/job/1"] = FakeResp(
        302, {"Location": "http://169.254.169.254/latest/meta-data"})
    res = safe_fetch("https://jobs.example.com/job/1")
    assert not res.ok and "private" in res.reason
    assert calls == ["https://jobs.example.com/job/1"]


def test_relative_redirect_followed_and_rechecked(net):
    _, routes, calls = net
    routes["https://jobs.example.com/a"] = FakeResp(301, {"Location": "/b"})
    routes["https://jobs.example.com/b"] = FakeResp(200, body=JD_HTML.encode())
    res = safe_fetch("https://jobs.example.com/a")
    assert res.ok and calls == ["https://jobs.example.com/a", "https://jobs.example.com/b"]


def test_too_many_redirects(net):
    _, routes, _ = net
    for i in range(6):
        routes[f"https://jobs.example.com/{i}"] = FakeResp(302, {"Location": f"/{i + 1}"})
    res = safe_fetch("https://jobs.example.com/0")
    assert not res.ok and "redirects" in res.reason


def test_successful_fetch_strips_chrome(net):
    _, routes, _ = net
    routes["https://jobs.example.com/job"] = FakeResp(200, body=JD_HTML.encode())
    res = safe_fetch("https://jobs.example.com/job")
    assert res.ok and res.title == "Backend Engineer - Acme"
    assert "Kafka" in res.text
    assert "evil" not in res.text and "Home Jobs" not in res.text and "Footer" not in res.text


def test_rejects_non_text_content(net):
    _, routes, _ = net
    routes["https://jobs.example.com/f.pdf"] = FakeResp(
        200, {"Content-Type": "application/pdf"}, body=b"%PDF" * 200)
    res = safe_fetch("https://jobs.example.com/f.pdf")
    assert not res.ok and "HTML" in res.reason


def test_byte_cap(net, monkeypatch):
    monkeypatch.setattr(fetch, "settings", dataclasses.replace(fetch.settings, fetch_max_bytes=1000))
    _, routes, _ = net
    big = ("<html><body><main>" + "x " * 100000 + "</main></body></html>").encode()
    routes["https://jobs.example.com/big"] = FakeResp(200, body=big)
    res = safe_fetch("https://jobs.example.com/big")
    assert len(res.text) <= 1000


def test_short_page_not_ok(net):
    _, routes, _ = net
    routes["https://jobs.example.com/login"] = FakeResp(200, body=b"<html><body>Sign in</body></html>")
    res = safe_fetch("https://jobs.example.com/login")
    assert not res.ok and "too short" in res.reason


def test_http_error_status(net):
    _, routes, _ = net
    routes["https://jobs.example.com/x"] = FakeResp(403)
    assert safe_fetch("https://jobs.example.com/x").reason == "page returned HTTP 403"


def test_html_to_text_prefers_article():
    text, title = html_to_text("<html><title>T</title><body><div>menu</div>"
                               "<article>Real job text</article></body></html>")
    assert text == "Real job text" and title == "T"
