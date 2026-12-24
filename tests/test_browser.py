"""The browser must never reach this computer or the home network."""

import socket
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import patch

from app import browser, posting


def lookup(**known):
    real = socket.getaddrinfo

    def get(host, *rest):
        ip = known.get(str(host).split(".")[0])
        return [(None, None, None, None, (ip, 443))] if ip else real(host, *rest)

    return patch("app.browser.socket.getaddrinfo", side_effect=get)


class GateTests(unittest.TestCase):
    def ask(self, gate, line):
        with socket.create_connection(gate.server_address, 3) as s:
            s.sendall(line.encode() + b"\r\nHost: x\r\n\r\n")
            return s.recv(100)

    def test_only_public_https_names_get_a_tunnel(self):
        with (
            browser.Gate() as gate,
            lookup(inside="192.168.1.5", loop="127.0.0.1", meta="169.254.169.254", tail="100.64.0.1"),
        ):
            for want in (
                "CONNECT 127.0.0.1:443 HTTP/1.1",
                "CONNECT localhost:443 HTTP/1.1",
                "CONNECT [::1]:443 HTTP/1.1",
                "CONNECT 2130706433:443 HTTP/1.1",
                "CONNECT jobs.example.com:8000 HTTP/1.1",
                "CONNECT inside.example.com:443 HTTP/1.1",
                "CONNECT loop.example.com:443 HTTP/1.1",
                "CONNECT meta.example.com:443 HTTP/1.1",
                "CONNECT tail.example.com:443 HTTP/1.1",
                "GET http://127.0.0.1:8000/v1/models HTTP/1.1",
                "",
            ):
                with self.subTest(want=want):
                    self.assertIn(b"403", self.ask(gate, want))
            self.assertEqual(len(gate.refused), 11)

    def test_a_name_with_one_private_address_is_refused(self):
        rows = [(None, None, None, None, (ip, 443)) for ip in ("8.8.8.8", "10.0.0.1")]
        with patch("app.browser.socket.getaddrinfo", return_value=rows), self.assertRaises(OSError):
            browser.public_address("jobs.example.com")

    def test_the_tunnel_uses_the_address_that_was_checked(self):
        ours, theirs = socket.socketpair()
        with (
            browser.Gate() as gate,
            lookup(jobs="8.8.8.8"),
            socket.create_connection(gate.server_address, 3) as s,
        ):
            with patch("app.browser.socket.create_connection", return_value=theirs) as far:
                s.sendall(b"CONNECT jobs.example.com:443 HTTP/1.1\r\n\r\n")
                self.assertIn(b"200", s.recv(100))
                far.assert_called_once_with(("8.8.8.8", 443), 10)
            s.sendall(b"ping")
            self.assertEqual(ours.recv(10), b"ping")
            ours.sendall(b"pong")
            self.assertEqual(s.recv(10), b"pong")
        ours.close()


class ScreenTests(unittest.TestCase):
    def test_what_a_page_may_load(self):
        class Route:
            def __init__(self, url, method="GET", kind="script"):
                self.request = type("R", (), {"url": url, "method": method, "resource_type": kind})
                self.result = None

            def abort(self):
                self.result = False

            def continue_(self):
                self.result = True

        for args, allowed in (
            (("https://jobs.example.com/app.js",), True),
            (("https://jobs.example.com/api", "GET", "fetch"), True),
            (("https://jobs.example.com/api", "POST", "fetch"), False),
            (("https://jobs.example.com/a.png", "GET", "image"), False),
            (("http://jobs.example.com/app.js",), False),
            (("file:///etc/passwd", "GET", "document"), False),
            (("https://www.google-analytics.com/g.js",), False),
            (("https://careers.clarityhealth.com/app.js",), True),
        ):
            route = Route(*args)
            browser.screen(route)
            self.assertEqual(route.result, allowed, args)


HOSTILE = """<h1>Job</h1><iframe src="http://127.0.0.1:PORT/frame"></iframe>
<img src="http://127.0.0.1:PORT/img"><script>
const at = "127.0.0.1:PORT";
const tries = [fetch(`http://${at}/fetch`, {mode: "no-cors"}), fetch(`http://localhost:PORT/name`, {mode: "no-cors"}),
  fetch(`http://${at}/post`, {method: "POST", mode: "no-cors", body: "x"})];
try { new WebSocket(`ws://${at}/ws`) } catch (e) {}
navigator.sendBeacon(`http://${at}/beacon`, "x"); window.open(`http://${at}/popup`);
Promise.allSettled(tries).then(() => setTimeout(() => { document.body.append("finished") }, 300));
</script>"""


class RealBrowserTests(unittest.TestCase):
    def test_a_hostile_page_cannot_reach_a_local_service(self):
        """Request screening is off here, so this checks the gate by itself."""
        hits, gates = [], []

        class Local(BaseHTTPRequestHandler):
            def do_GET(self):
                hits.append(self.path)
                self.send_response(200)
                self.end_headers()

            do_POST = do_GET

            def log_message(self, *_):
                pass

        class Seen(browser.Gate):
            def __init__(self):
                super().__init__()
                gates.append(self)

        server = HTTPServer(("127.0.0.1", 0), Local)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        body = HOSTILE.replace("PORT", str(server.server_address[1]))

        def serve(route):
            if route.request.url == "https://jobs.example.com/1":
                route.fulfill(status=200, content_type="text/html", body=body)
            else:
                route.continue_()

        with patch.multiple(browser, screen=serve, Gate=Seen, WAIT=6):
            try:
                page = browser.render("https://jobs.example.com/1", lambda p: "finished</" in p)
            except OSError as exc:
                self.skipTest(f"no browser: {exc}")
        self.assertIn("finished</", page)
        self.assertEqual(hits, [])
        tried = " ".join(gates[0].refused)
        self.assertIn("127.0.0.1", tried)  # it did try, and the gate said no
        self.assertIn("localhost", tried)


class FallbackTests(unittest.TestCase):
    LINK = "https://jobs.example.com/1"

    def test_browser_runs_only_when_the_page_has_no_job(self):
        from test_posting import SCHEMA, page

        with patch("app.browser.render", return_value=page(SCHEMA).decode()) as show:
            self.assertEqual(posting.fetch(self.LINK, lambda *a: page(SCHEMA))["company"], "Beta")
            show.assert_not_called()
            got = posting.fetch(self.LINK, lambda *a: b"<div id=root></div>")
            self.assertEqual((got["company"], got["url"]), ("Beta", self.LINK))
            show.assert_called_once()
            with self.assertRaises(posting.LinkError):  # a site that said no is not asked again
                posting.fetch(self.LINK, lambda *a: b"")
            show.assert_called_once()

    def test_a_missing_browser_only_means_nothing_was_found(self):
        with (
            patch("app.browser.render", side_effect=OSError("no browser")),
            self.assertRaises(posting.LinkError) as e,
        ):
            posting.fetch(self.LINK, lambda *a: b"<div id=root></div>")
        self.assertEqual(str(e.exception), "empty")


if __name__ == "__main__":
    unittest.main()
