"""Open one public page in a headless browser and return its HTML after scripts ran.

Used only when a plain request finds no job on the page. The page's own scripts are
untrusted, so the browser gets a new empty profile, keeps Chromium's sandbox on, and
reaches the network only through Gate, which refuses anything but public HTTPS
addresses. It never clicks, types or sends a form.
"""

import ipaddress
import re
import select
import socket
import socketserver
import threading
import time
from urllib.parse import urlsplit

ONE = threading.Lock()  # one browser at a time; the model needs the memory
SKIP = {"image", "media", "font", "websocket", "eventsource", "manifest", "ping"}
TRACKERS = re.compile(
    r"(?:^|[./-])(?:google-analytics|googletagmanager|doubleclick|facebook|linkedin|licdn|hotjar|"
    r"segment|mixpanel|amplitude|fullstory|clarity|newrelic|nr-data|datadoghq|adsrvr|bing|tiktok)\."
)
WAIT, LOAD = 12, 20  # seconds to wait for the job to appear, and for the first page
LIMIT = 6_000_000
ARGS = [
    "--proxy-bypass-list=<-loopback>",  # even localhost must ask Gate
    "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
    "--disable-quic",
]


def public_address(host):
    """One checked IPv4 address. Connecting to it directly leaves no second lookup to fool."""
    found = {r[4][0] for r in socket.getaddrinfo(host, 443, socket.AF_INET, socket.SOCK_STREAM)}
    ips = [ipaddress.ip_address(a) for a in found]
    if not ips or any(not ip.is_global or ip.is_multicast for ip in ips):
        raise OSError("not a public address")
    return str(ips[0])


class Tunnel(socketserver.StreamRequestHandler):
    timeout = 20

    def handle(self):
        first = ""
        try:
            first = self.rfile.readline(2000).decode("ascii", "replace")
            while self.rfile.readline(8000).strip():
                pass
            want = re.fullmatch(r"CONNECT ((?:[a-zA-Z0-9_-]+\.)+[a-zA-Z]{2,24}):443 HTTP/1\.[01]\s*", first)
            if not want:
                raise OSError("only public https")
            far = socket.create_connection((public_address(want[1]), 443), 10)
        except OSError:
            self.server.refused.append(first.split(" HTTP/")[0][:200])
            try:
                self.wfile.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n")
            except OSError:
                pass
            return
        with far:
            try:
                self.wfile.write(b"HTTP/1.1 200 OK\r\n\r\n")
                pair = {self.connection: far, far: self.connection}
                while True:
                    ready = select.select(list(pair), [], [], 30)[0]
                    if not ready:
                        return
                    for s in ready:
                        data = s.recv(65536)
                        if not data:
                            return
                        pair[s].sendall(data)
            except (OSError, ValueError):
                return


class Gate(socketserver.ThreadingTCPServer):
    """A local proxy that only opens tunnels to public addresses on port 443."""

    daemon_threads = True
    block_on_close = False

    def __init__(self):
        super().__init__(("127.0.0.1", 0), Tunnel)
        self.refused = []

    def __enter__(self):
        threading.Thread(target=self.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *_):
        self.shutdown()
        self.server_close()


def screen(route):
    r = route.request
    u = urlsplit(r.url)
    if r.method != "GET" or r.resource_type in SKIP or u.scheme != "https" or TRACKERS.search(u.hostname or ""):
        route.abort()
    else:
        route.continue_()


def render(url, ready):
    """HTML of the page once ready(html) is true, or as it stands after WAIT seconds.

    Returns "" if the site refuses. Raises OSError if no browser can be started.
    """
    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError as exc:
        raise OSError("playwright is not installed") from exc
    with ONE, Gate() as gate:
        try:
            with sync_playwright() as p:
                app = p.chromium.launch(
                    chromium_sandbox=True,
                    args=ARGS,
                    proxy={"server": f"http://127.0.0.1:{gate.server_address[1]}"},
                )
                try:
                    tab = app.new_context(accept_downloads=False, service_workers="block", locale="en-US").new_page()
                    tab.route("**/*", screen)
                    seen = tab.goto(url, wait_until="domcontentloaded", timeout=LOAD * 1000)
                    if not seen or seen.status != 200:
                        return ""
                    end = time.monotonic() + WAIT
                    while True:
                        page = tab.content()
                        if len(page) > LIMIT:
                            return ""
                        if ready(page) or time.monotonic() > end:
                            return page
                        tab.wait_for_timeout(400)
                finally:
                    app.close()
        except Error as exc:
            raise OSError(str(exc).splitlines()[0][:200]) from exc
