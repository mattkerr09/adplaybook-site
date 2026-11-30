#!/usr/bin/env python3
"""Test the launch commands with local HTTP responses and no external network."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
from http.client import HTTPConnection, HTTPSConnection
from http.server import BaseHTTPRequestHandler
import io
import json
import os
from pathlib import Path
import re
from runpy import run_path
import secrets
import socket
from tempfile import TemporaryDirectory
from threading import Lock
from time import monotonic, sleep
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit
from xml.etree import ElementTree


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SITE = ROOT / "site"
SITEMAP = SITE / "sitemap.xml"
INDEXNOW = run_path(str(HERE / "indexnow.py"))["main"]
VERIFY = run_path(str(HERE / "verify_live.py"))["main"]
HOST = "adplaybook.app"
BASE = f"https://{HOST}"
KEY = secrets.token_hex(16)


def cli(main, *args):
    output, errors = io.StringIO(), io.StringIO()
    with redirect_stdout(output), redirect_stderr(errors):
        status = main(args)
    return status, output.getvalue(), errors.getvalue()


def urls(path):
    return [entry.text for entry in ElementTree.parse(path).findall("{*}url/{*}loc")]


def repo_metadata():
    snapshot = {}
    for root, folders, files in os.walk(ROOT):
        folders[:] = sorted(name for name in folders if not name.startswith("."))
        for path in [Path(root), *(Path(root) / name for name in files if not name.startswith("."))]:
            stat = path.lstat()
            snapshot[path] = (stat.st_size, stat.st_mtime_ns)
    return snapshot


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def handle_request(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        status, headers, reply = self.server.route(
            self.command, self.server.scheme, self.headers["Host"], self.path, body,
        )
        self.send_response(status)
        for name, value in headers.items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(reply)))
        self.end_headers()
        self.wfile.write(reply)

    do_GET = do_POST = handle_request


class LocalServer:
    """Use connected local sockets so the server works even when bind is blocked."""

    def __init__(self, route):
        self.route = route
        self.connections = []
        self.lock = Lock()
        self.active = self.peak = 0

    def __enter__(self):
        def connect(connection):
            self.connect(connection)

        self.pool = ThreadPoolExecutor()
        self.http = patch.object(HTTPConnection, "connect", connect)
        self.https = patch.object(HTTPSConnection, "connect", connect)
        self.http.start()
        self.https.start()
        return self

    def __exit__(self, *args):
        self.https.stop()
        self.http.stop()
        self.pool.shutdown()
        for _, _, future in self.connections:
            future.result()

    def connect(self, connection):
        if connection.host not in {HOST, f"www.{HOST}", "api.indexnow.org"}:
            raise AssertionError(f"Unexpected host {connection.host}")
        if connection.timeout != 15:
            raise AssertionError(f"Unexpected timeout {connection.timeout}")
        scheme = "https" if isinstance(connection, HTTPSConnection) else "http"
        connection.sock, endpoint = socket.socketpair()
        connection.sock.settimeout(connection.timeout)
        with self.lock:
            self.connections.append((monotonic(), scheme, self.pool.submit(self.serve, endpoint, scheme)))

    def serve(self, endpoint, scheme):
        with self.lock:
            self.active += 1
            self.peak = max(self.peak, self.active)
        try:
            with endpoint:
                Handler(endpoint, ("127.0.0.1", 0), SimpleNamespace(scheme=scheme, route=self.route))
        finally:
            with self.lock:
                self.active -= 1


def redirect(code, target):
    return code, {"Location": target}, b""


def site_route(method, scheme, host, path, body, *, sitemap=SITEMAP):
    if method != "GET":
        raise AssertionError(f"Unexpected method {method}")
    if host == f"www.{HOST}" and scheme == "http":
        return redirect(301, f"https://www.{HOST}{path}")
    if host != HOST or scheme != "https":
        return redirect(301, BASE + path)
    file = SITE / path.lstrip("/")
    if path.endswith("/"):
        file /= "index.html"
    if path == "/sitemap.xml":
        file = sitemap
    if not file.is_file():
        file = SITE / "404.html"
        status = 404
    else:
        status = 200
    content_types = {".html": "text/html", ".xml": "application/xml", ".txt": "text/plain"}
    return status, {
        "Content-Type": content_types[file.suffix] + "; charset=utf-8",
        "Cache-Control": "max-age=300",
    }, file.read_bytes()


class IndexNowTests(unittest.TestCase):
    def test_make_key(self):
        status, output, errors = cli(INDEXNOW, "make-key")
        self.assertEqual((status, errors), (0, ""))
        match = re.fullmatch(r"Key ([a-f0-9]{32})\nFile \1\.txt\n", output)
        self.assertIsNotNone(match)
        self.assertNotEqual(cli(INDEXNOW, "make-key")[1], output)

    def test_payload_uses_the_whole_new_sitemap(self):
        status, output, errors = cli(INDEXNOW, "payload", "--key", KEY, "--sitemap", str(SITEMAP))
        self.assertEqual((status, errors), (0, ""))
        self.assertEqual(json.loads(output), {
            "host": HOST, "key": KEY, "keyLocation": f"{BASE}/{KEY}.txt", "urlList": urls(SITEMAP),
        })

    def test_payload_rejects_foreign_host_and_large_lists(self):
        def sitemap_for(locations):
            root = ElementTree.Element("urlset")
            for location in locations:
                ElementTree.SubElement(ElementTree.SubElement(root, "url"), "loc").text = location
            ElementTree.ElementTree(root).write(path)
            return cli(INDEXNOW, "payload", "--key", KEY, "--sitemap", str(path))

        with TemporaryDirectory() as folder:
            path = Path(folder) / "sitemap.xml"
            for host in ("foreign.example", f"{HOST}.example", f"{HOST}@foreign.example"):
                with self.subTest(host=host):
                    status, output, errors = sitemap_for([BASE + "/", f"https://{host}/"])
                    self.assertEqual((status, output), (1, ""))
                    self.assertIn("Expected a URL on", errors)
            locations = [f"{BASE}/{i}/" for i in range(10_001)]
            self.assertEqual(sitemap_for(locations[:-1])[0], 0)
            status, output, errors = sitemap_for(locations)
            self.assertEqual((status, output), (1, ""))
            self.assertIn("at most 10,000", errors)

    def test_send_checks_key_and_posts_once(self):
        requests = []

        def route(method, scheme, host, path, body):
            requests.append((method, scheme, host, path, body))
            if method == "GET":
                return proof
            return submit_status, submit_headers, b""

        with TemporaryDirectory() as folder, LocalServer(route):
            status, output, errors = cli(INDEXNOW, "payload", "--key", KEY)
            self.assertEqual((status, errors), (0, ""))
            payload = Path(folder) / "payload.json"
            payload.write_text(output, encoding="utf-8")
            args = ("send", "--payload", str(payload))
            status, _, errors = cli(INDEXNOW, *args)
            self.assertEqual(status, 1)
            self.assertIn("--i-mean-it", errors)
            self.assertEqual(requests, [])

            allowed = (*args, "--i-mean-it")
            for item in (
                (404, {}, b""),
                (200, {}, b"wrong key"),
                (200, {}, KEY.encode() + b"\nextra"),
                redirect(301, f"{BASE}/moved-key.txt"),
            ):
                with self.subTest(proof=item[0]):
                    proof = item
                    requests.clear()
                    status, _, errors = cli(INDEXNOW, *allowed)
                    self.assertEqual(status, 1)
                    self.assertIn("key file", errors)
                    self.assertEqual([request[0] for request in requests], ["GET"])

            tampered = json.loads(output)
            tampered["keyLocation"] = f"https://foreign.example/{KEY}.txt"
            payload.write_text(json.dumps(tampered), encoding="utf-8")
            requests.clear()
            self.assertEqual(cli(INDEXNOW, *allowed)[0], 1)
            self.assertEqual(requests, [])
            payload.write_text(output, encoding="utf-8")

            proof = (200, {}, (KEY + "\n").encode())
            for submit_status in (200, 202, 307, 503):
                with self.subTest(submit_status=submit_status):
                    requests.clear()
                    submit_headers = {"Location": "https://api.indexnow.org/retry"} if submit_status == 307 else {}
                    status, reply, errors = cli(INDEXNOW, *allowed)
                    self.assertEqual(status, int(submit_status >= 300))
                    self.assertIn(f"HTTP {submit_status}", reply)
                    self.assertEqual(errors, "")
                    self.assertEqual(requests[0], ("GET", "https", HOST, f"/{KEY}.txt", b""))
                    self.assertEqual(len(requests), 2)
                    self.assertEqual(requests[1][:4], ("POST", "https", "api.indexnow.org", "/indexnow"))
                    self.assertEqual(json.loads(requests[1][4]), json.loads(output))

    def test_tools_have_no_embedded_secret(self):
        for file in ("indexnow.py", "verify_live.py", "launch_support.py"):
            source = (HERE / file).read_text(encoding="utf-8")
            self.assertNotRegex(source, r"(?i)\b[0-9a-f]{32,128}\b")
            self.assertNotRegex(source, r"-----BEGIN [A-Z ]*PRIVATE KEY-----")


class VerifyTests(unittest.TestCase):
    def test_healthy_site_and_saved_url_moved_by_301(self):
        with TemporaryDirectory() as folder:
            sitemap = Path(folder) / "sitemap.xml"
            old_path = BASE + "/terms/"
            src = ElementTree.parse(SITEMAP)
            for item in src.findall("{*}url"):
                if item.findtext("{*}loc") == old_path:
                    src.getroot().remove(item)
            src.write(sitemap, encoding="utf-8")

            def route(method, scheme, host, path, body):
                if path == "/terms/":
                    return redirect(301, "/privacy/")
                if path in {"/", "/about/", "/check/", "/contact/", "/download/"}:
                    sleep(0.41)
                return site_route(method, scheme, host, path, body, sitemap=sitemap)

            before = repo_metadata()
            with LocalServer(route) as server:
                status, report, errors = cli(VERIFY, "--base", BASE, "--sitemap", str(sitemap))
            self.assertEqual(repo_metadata(), before)
        self.assertEqual((status, errors), (0, ""), report)
        saved_count = len(urls(ROOT / "site-tools" / "live-sitemap.xml"))
        self.assertIn(f"{len(urls(SITEMAP)) - 1} sitemap URLs, {saved_count} saved URLs, 0 failed checks.", report)
        self.assertIn(f"| Saved sitemap | {old_path} | 301 → 200 | {BASE}/privacy/ |", report)
        self.assertIn(f"| Missing page | {BASE}/launchday-missing-page-check/ | 404 |", report)
        self.assertIn(f"| Host redirect | http://www.{HOST}/ | 301 → 301 → 200 | {BASE}/ |", report)
        self.assertIn("Cache-Control | X-Robots-Tag", report)
        self.assertIn("max-age=300", report)
        self.assertLessEqual(server.peak, 4)
        started = [time for time, _, _ in server.connections]
        self.assertGreaterEqual(started[-1] - started[0], 0.099 * (len(started) - 1))

    def test_faults_are_reported_together(self):
        def route(method, scheme, host, path, body):
            if host == f"www.{HOST}" and scheme == "https":
                return redirect(302, "https://foreign.example/")
            if path == "/check/":
                return 500, {}, b""
            if path == "/contact/":
                return redirect(301, "/contact/")
            if path == "/for/":
                return redirect(302, "/pricing/")
            if path == "/for/agencies/":
                return redirect(301, "/redirect-a/")
            if path in {"/redirect-a/", "/redirect-b/", "/redirect-c/"}:
                next_path = {"/redirect-a/": "/redirect-b/", "/redirect-b/": "/redirect-c/",
                             "/redirect-c/": "/pricing/"}
                return redirect(301, next_path[path])
            if path == "/download/":
                return site_route(method, scheme, host, "/missing-download/", body)
            status, headers, reply = site_route(method, scheme, host, path, body)
            if path == "/about/":
                reply = reply.replace(f'{BASE}/about/"'.encode(), f'{BASE}/wrong/"'.encode(), 1)
                reply = reply.replace(b"<title>", b"<title>Wrong ").replace(b"<h1", b"<h2", 1)
            if path == "/privacy/":
                headers["X-Robots-Tag"] = "googlebot: noindex"
            if path == "/support/":
                reply = reply.replace(b'content="index,follow"', b'content="noindex,follow"')
            if path == "/llms.txt":
                reply = b"Stale text"
            if path == "/launchday-missing-page-check/":
                return 200, headers, reply
            return status, headers, reply

        with LocalServer(route):
            status, report, errors = cli(VERIFY, "--base", BASE)
        self.assertEqual((status, errors), (1, ""))
        for path, want in (
            ("/about/", "Canonical should be"),
            ("/about/", "Title differs"),
            ("/about/", "Expected one H1"),
            ("/check/", "Expected HTTP 200, got 500"),
            ("/contact/", "Redirect loop"),
            ("/download/", "Expected HTTP 200, got 404"),
            ("/for/", "Saved URL must return 200 or start with a 301"),
            ("/for/agencies/", "More than 3 redirects"),
            ("/privacy/", "X-Robots-Tag blocks indexing"),
            ("/support/", "robots noindex setting differs"),
            ("/llms.txt", "differs from the local llms.txt"),
            ("/launchday-missing-page-check/", "Expected HTTP 404, got 200"),
            (f"https://www.{HOST}/", "Redirect leaves the allowed HTTPS site"),
        ):
            with self.subTest(path=path, want=want):
                url = BASE + path if path.startswith("/") else path
                row = next(line for line in report.splitlines() if f"| {url} |" in line)
                self.assertIn("FAIL", row)
                self.assertIn(want, row)


if __name__ == "__main__":
    unittest.main(verbosity=2)
