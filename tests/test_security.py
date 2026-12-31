"""Offline checks for URL validation, safe fetching, rate limits, security headers, request IDs and health endpoints."""
import os
import socket
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import MagicMock, patch

import requests

from fastapi.testclient import TestClient

from groundwork import app
from groundwork import rag
from groundwork import research
from groundwork import security


def resolves_to(*addresses):
    return patch("socket.getaddrinfo", return_value=[(socket.AF_INET, socket.SOCK_STREAM, 6, "", (a, 0)) for a in addresses])


class ValidateUrlTests(TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {"GROUNDWORK_ALLOW_PRIVATE_URLS": ""}))

    def test_public_address_passes(self):
        with resolves_to("93.184.215.14"):
            security.validate_url("https://example.com/page?q=1")

    def test_blocked_addresses(self):
        for address in ("127.0.0.1", "10.1.2.3", "172.16.0.1", "192.168.1.1", "169.254.169.254", "0.0.0.0",
                        "100.64.0.1", "224.0.0.1", "240.0.0.1", "::1", "fe80::1%eth0", "fc00::1", "ff02::1",
                        "::", "::ffff:127.0.0.1", "::ffff:10.0.0.1"):
            with self.subTest(address), resolves_to(address), self.assertRaisesRegex(ValueError, "private or local"):
                security.validate_url("http://somewhere.test/")

    def test_any_private_answer_blocks(self):
        with resolves_to("93.184.215.14", "127.0.0.1"), self.assertRaises(ValueError):
            security.validate_url("https://example.com/")

    def test_numeric_hosts_are_resolved(self):
        # the real resolver turns these spellings into 127.0.0.1
        for url in ("http://127.0.0.1:8000/", "http://2130706433/", "http://[::1]/", "http://localhost/"):
            with self.subTest(url), self.assertRaises(ValueError):
                security.validate_url(url)

    def test_rejected_forms(self):
        for url, message in (("file:///etc/passwd", "not a web address"), ("ftp://example.com/", "not a web address"),
                             ("https://user:pw@example.com/", "user name or password"), ("https://@example.com/", "user name"),
                             ("https://example.com/" + "a" * 2100, "2048 characters"), ("http://[::1/", "not a valid")):
            with self.subTest(url[:40]), self.assertRaisesRegex(ValueError, message):
                security.validate_url(url)

    def test_spaces_and_control_characters_are_rejected(self):
        for url in ("http://example.com/a b", "http://example.com/\r\nHost: internal", "http://exa\tmple.com"):
            with self.subTest(url=url), self.assertRaisesRegex(ValueError, "spaces or control characters"):
                security.validate_url(url)

    def test_unresolvable_host_is_left_to_the_fetch(self):
        with patch("socket.getaddrinfo", side_effect=socket.gaierror):
            security.validate_url("https://nothing.invalid/")

    def test_override_allows_private(self):
        with patch.dict(os.environ, {"GROUNDWORK_ALLOW_PRIVATE_URLS": "1"}), resolves_to("127.0.0.1"):
            security.validate_url("http://127.0.0.1/")

    def test_fetch_site_checks_again(self):
        with resolves_to("127.0.0.1"), patch.object(requests.Session, "get") as get, self.assertRaises(ValueError):
            rag.source_texts(None, "http://internal.test/")
        get.assert_not_called()


def response(status=200, location=None, chunks=(b"<p>Hello</p>",), content_type="text/html; charset=utf-8"):
    res = MagicMock(status_code=status, is_redirect=location is not None, url="https://example.com/")
    res.headers = {"Location": location, "Content-Type": content_type} if location else {"Content-Type": content_type}
    res.raw.read1.side_effect = [*chunks, b""]
    res.__enter__.return_value = res
    return res


def lookup(host, *args, **kwargs):
    address = "127.0.0.1" if host.endswith("internal.test") else "93.184.215.14"
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 0))]


class FetchTests(TestCase):
    def setUp(self):
        # DO_NOT_TRACK stops unstructured's per-document telemetry request
        self.enterContext(patch.dict(os.environ, {"GROUNDWORK_ALLOW_PRIVATE_URLS": "", "DO_NOT_TRACK": "1"}))
        self.enterContext(patch("socket.getaddrinfo", side_effect=lookup))
        self.get = self.enterContext(patch.object(requests.Session, "get"))

    def test_follows_public_redirects_and_extracts_text(self):
        self.get.side_effect = [response(301, "/moved"), response()]
        self.assertEqual(rag.load_page("https://example.com/")[0].page_content, "Hello")
        self.assertEqual(self.get.call_args_list[1].args[0], "https://example.com/moved")
        self.assertFalse(self.get.call_args.kwargs["allow_redirects"])
        self.assertEqual(self.get.call_count, 2)
        self.assertEqual(self.get.call_args.kwargs["headers"]["User-Agent"], "GroundworkRAG/1.0 (educational RAG demo)")

    def test_redirect_to_private_address_is_refused(self):
        self.get.side_effect = [response(302, "http://metadata.internal.test/latest")]
        with self.assertRaisesRegex(ValueError, "private or local"):
            security.fetch("https://example.com/", {})
        self.assertEqual(self.get.call_count, 1)

    def test_redirect_limit(self):
        self.get.side_effect = [response(302, f"/r{i}") for i in range(security.MAX_REDIRECTS + 1)]
        with self.assertRaisesRegex(ValueError, "redirects more than"):
            security.fetch("https://example.com/", {})

    def test_size_cap(self):
        chunk = b"x" * (1024 * 1024)
        self.get.side_effect = [response(chunks=[chunk] * (security.MAX_PAGE_BYTES // len(chunk) + 1))]
        with self.assertRaisesRegex(ValueError, "larger than 10 MB"):
            security.fetch("https://example.com/", {})

    def test_slow_download_deadline(self):
        self.get.side_effect = [response(chunks=[b"x"] * 3)]
        with patch.object(security.time, "monotonic", side_effect=[0, 1, security.FETCH_DEADLINE + 1]), \
                self.assertRaisesRegex(ValueError, "took longer than"):
            security.fetch("https://example.com/", {})

    def test_http_error_fails_the_source(self):
        failing = response(404)
        failing.raise_for_status.side_effect = requests.HTTPError("404")
        self.get.side_effect = [failing]
        with self.assertRaises(requests.HTTPError):
            security.fetch("https://example.com/", {})



class RebindingTests(TestCase):
    def test_connect_time_answer_is_checked_again(self):
        # DNS rebinding: the check sees a public address, the connection would see a private one
        answers = iter(["93.184.215.14", "127.0.0.1"])
        def lookup(host, *args, **kwargs):
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (next(answers), 80))]
        with patch.dict(os.environ, {"GROUNDWORK_ALLOW_PRIVATE_URLS": ""}), patch("socket.getaddrinfo", side_effect=lookup), \
                patch("socket.socket") as sock, self.assertRaisesRegex(ValueError, "blocked address 127.0.0.1"):
            security.fetch("http://rebind.test/", {})
        sock.assert_not_called()


class ApiTests(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.enterContext(patch.object(research, "DB", Path(directory.name) / "research.db"))
        self.enterContext(patch.dict(os.environ, {"GROUNDWORK_ALLOW_PRIVATE_URLS": ""}))
        self.client = TestClient(app.app, base_url="http://127.0.0.1:8000")

    def test_health(self):
        res = self.client.get("/api/health")
        self.assertEqual(res.json(), {"status": "ok", "version": app.VERSION})

    def test_ready_reports_key_presence_only(self):
        with patch.dict(os.environ, {"GROQ_API_KEY": "secret-value"}):
            res = self.client.get("/api/ready")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json(), {"ready": True, "database": True, "groq_key_configured": True})
        self.assertNotIn("secret-value", res.text)
        with patch.dict(os.environ, {"GROQ_API_KEY": ""}):
            self.assertFalse(self.client.get("/api/ready").json()["groq_key_configured"])

    def test_ready_fails_without_database(self):
        with patch.object(research, "DB", Path("/proc/no-such-dir/research.db")), self.assertLogs("groundwork", "ERROR"):
            res = self.client.get("/api/ready")
        self.assertEqual(res.status_code, 503)
        self.assertFalse(res.json()["ready"])

    def test_security_headers(self):
        page = self.client.get("/")
        self.assertIn("frame-ancestors 'none'", page.headers["content-security-policy"])
        api = self.client.get("/api/health")
        self.assertEqual(api.headers["x-content-type-options"], "nosniff")
        self.assertEqual(api.headers["x-frame-options"], "DENY")
        self.assertEqual(api.headers["referrer-policy"], "no-referrer")
        self.assertNotIn("content-security-policy", api.headers)  # HTML only
        self.assertNotIn("content-security-policy", self.client.get("/docs").headers)  # Swagger needs its CDN

    def test_request_id(self):
        self.assertEqual(self.client.get("/api/health", headers={"X-Request-ID": "abc-123"}).headers["x-request-id"], "abc-123")
        generated = self.client.get("/api/health", headers={"X-Request-ID": "bad id\twith spaces"}).headers["x-request-id"]
        self.assertRegex(generated, r"^[0-9a-f]{32}$")

    def test_request_log_omits_query(self):
        with self.assertLogs("groundwork.access", "INFO") as logs:
            self.client.get("/api/library", params={"q": "private question"}, headers={"X-Request-ID": "r1"})
        self.assertRegex(logs.output[0], r"method=GET path='/api/library' status=200 duration_ms=\d+ request_id=r1")
        self.assertNotIn("private question", logs.output[0])

    def test_foreign_hosts_are_refused(self):
        # DNS rebinding: a website's own name resolves to this machine
        for host in ("evil.example", "evil.example:8000", "127.0.0.1.evil.example", "localhost@evil.example", "[::1", ""):
            with self.subTest(host=host):
                response = self.client.get("/api/library", headers={"Host": host})
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.headers["x-content-type-options"], "nosniff")
        for host in ("localhost:8000", "127.0.0.1", "[::1]:8000", "LOCALHOST"):
            with self.subTest(host=host):
                self.assertEqual(self.client.get("/api/health", headers={"Host": host}).status_code, 200)

    def test_foreign_origins_cannot_write(self):
        with patch("groundwork.evaluation.benchmark") as benchmark, patch.object(research, "upload") as upload:
            for origin in ("https://evil.example", "null", "http://127.0.0.1:3000", "http://localhost:8000", "https://127.0.0.1:8000.evil.example"):
                with self.subTest(origin=origin):
                    headers = {"Origin": origin}
                    self.assertEqual(self.client.post("/api/evaluation?generate=true", headers=headers).status_code, 403)
                    self.assertEqual(self.client.post("/api/files?name=a.txt", content=b"x", headers=headers).status_code, 403)
                    self.assertEqual(self.client.delete("/api/cache", headers=headers).status_code, 403)
            benchmark.assert_not_called()
            upload.assert_not_called()
        self.assertEqual(self.client.delete("/api/cache", headers={"Origin": "http://127.0.0.1:8000"}).status_code, 204)
        self.assertEqual(self.client.delete("/api/cache").status_code, 204)  # curl and scripts send no Origin

    def test_configured_host_works_behind_a_proxy(self):
        with patch.dict(os.environ, {"GROUNDWORK_ALLOWED_HOSTS": "research.example, 10.0.0.5"}):
            for headers in ({"Host": "research.example", "Origin": "https://research.example"},
                            {"Host": "127.0.0.1:8000", "Origin": "https://research.example"},  # the proxy rewrote Host
                            {"Host": "10.0.0.5:8000", "Origin": "http://10.0.0.5:8000"}):
                with self.subTest(headers=headers):
                    self.assertEqual(self.client.delete("/api/cache", headers=headers).status_code, 204)
            self.assertEqual(self.client.delete("/api/cache", headers={"Origin": "https://evil.example"}).status_code, 403)

    def test_rate_limit(self):
        self.addCleanup(security._hits.clear)
        security._hits.clear()
        with patch.dict(os.environ, {"GROUNDWORK_RATE_LIMIT": "2"}):
            codes = [self.client.post("/api/process", json={"urls": ["file:///x"]}).status_code for _ in range(3)]
            self.assertEqual(codes, [422, 422, 429])
            limited = self.client.post("/api/ask", json={"question": "Why?"})
            self.assertEqual(limited.status_code, 429)
            self.assertTrue(1 <= int(limited.headers["retry-after"]) <= 61)
            self.assertIn("Too many requests", limited.json()["detail"])
            self.assertEqual(limited.headers["x-content-type-options"], "nosniff")
            self.assertEqual(self.client.get("/api/health").status_code, 200)  # cheap endpoints are not limited
        with patch.dict(os.environ, {"GROUNDWORK_RATE_LIMIT": "1"}):
            security._hits.clear()
            self.assertIsNone(security.retry_after("2001:db8::1"))
            self.assertIsNotNone(security.retry_after("2001:db8::2"))  # same /64, same bucket
        with patch.dict(os.environ, {"GROUNDWORK_RATE_LIMIT": "many"}):
            security._hits.clear()
            self.assertIsNone(security.retry_after("203.0.113.9"))  # a bad setting falls back to 30, not a 500
        with patch.dict(os.environ, {"GROUNDWORK_RATE_LIMIT": "0"}):
            self.assertEqual(self.client.post("/api/process", json={"urls": ["file:///x"]}).status_code, 422)

    def test_process_rejects_unsafe_urls_before_fetching(self):
        with patch.object(rag, "process_urls") as work:
            local = self.client.post("/api/process", json={"urls": ["http://127.0.0.1:8000/admin"]})
            self.assertEqual(local.status_code, 422)
            self.assertIn("private or local", local.json()["detail"])
            self.assertEqual(self.client.post("/api/process", json={"urls": ["file:///etc/passwd"]}).status_code, 422)
            work.assert_not_called()
