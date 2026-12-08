"""What the hosted service asks of the internet (apps/hosted/aws/service/cad_fun/auth/settings.py, ``Fetcher``): an
app's client metadata document and the sign-in providers' endpoints, each held to https, to a public address, to no
redirect and to one deadline for the whole exchange. Over a server on this machine, the address check and TLS
replaced where the test says so."""

from __future__ import annotations

import socket
import threading
import time
import unittest
from typing import Any
from unittest import mock

import tests.python.hosted.aws_service  # noqa: F401 -- puts the service's package on the path

from cad_fun.auth import settings
from cad_fun.auth.settings import Fetcher, public


class Server:
    """A plain HTTP server on the loopback address that answers each connection by ``answer`` (given the socket and
    the request's bytes), its requests counted."""

    def __init__(self, answer: Any) -> None:
        self.answer, self.requests = answer, []
        self.listening = socket.create_server(("127.0.0.1", 0))
        self.port = self.listening.getsockname()[1]
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def _serve(self) -> None:
        while True:
            try:
                connection, _ = self.listening.accept()
            except OSError:
                return
            with connection:
                connection.settimeout(5)
                asked = b""
                while b"\r\n\r\n" not in asked:
                    more = connection.recv(4096)
                    if not more:
                        break
                    asked += more
                self.requests.append(asked)
                try:
                    self.answer(connection, asked)
                except OSError:
                    pass

    def close(self) -> None:
        self.listening.close()


def resolving_to(*addresses: str) -> Any:
    """``getaddrinfo`` as a name that resolves to ``addresses`` answers it."""
    def getaddrinfo(host: str, port: int, *args: Any, **kwargs: Any) -> list:
        return [(socket.AF_INET6 if ":" in each else socket.AF_INET, socket.SOCK_STREAM, 6, "", (each, port))
                for each in addresses]
    return getaddrinfo


class FetcherTest(unittest.TestCase):
    def local(self, answer: Any) -> tuple[Server, Fetcher, str]:
        server = Server(answer)
        self.addCleanup(server.close)
        # This machine's server, so the address check lets the loopback address through, and no TLS.
        return server, Fetcher(allowed=lambda address: True, wrap=lambda raw, host: raw), \
            f"https://127.0.0.1:{server.port}/client.json"

    def test_one_deadline_holds_the_whole_exchange_however_slowly_it_is_answered(self) -> None:
        def drip(connection: socket.socket, _asked: bytes) -> None:
            connection.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 100\r\n\r\n")
            for _ in range(100):  # a byte every 0.2 seconds: each read is answered well within any socket timeout
                connection.sendall(b"x")
                time.sleep(0.2)

        _server, fetcher, url = self.local(drip)
        began = time.monotonic()
        with self.assertRaises(OSError):
            fetcher.request("GET", url, {}, timeout=1.0)
        self.assertLess(time.monotonic() - began, 2.5)

    def test_a_slow_header_is_held_to_the_deadline_too(self) -> None:
        def drip(connection: socket.socket, _asked: bytes) -> None:
            for byte in b"HTTP/1.1 200 OK\r\nX-Slow: " + b"y" * 100:
                connection.sendall(bytes([byte]))
                time.sleep(0.2)

        _server, fetcher, url = self.local(drip)
        began = time.monotonic()
        with self.assertRaises(OSError):
            fetcher.request("GET", url, {}, timeout=1.0)
        self.assertLess(time.monotonic() - began, 2.5)

    def test_a_redirect_is_answered_as_it_came_never_followed(self) -> None:
        def moved(connection: socket.socket, _asked: bytes) -> None:
            connection.sendall(b"HTTP/1.1 302 Found\r\nLocation: http://169.254.169.254/latest/meta-data/\r\n"
                               b"Content-Length: 0\r\n\r\n")

        server, fetcher, url = self.local(moved)
        status, headers, _body = fetcher.request("GET", url, {"Accept": "application/json"}, timeout=3)
        self.assertEqual((status, headers["location"]), (302, "http://169.254.169.254/latest/meta-data/"))
        self.assertEqual(len(server.requests), 1)
        self.assertTrue(server.requests[0].startswith(b"GET /client.json HTTP/1.1\r\n"))

    def test_an_answer_within_the_deadline_and_its_limit(self) -> None:
        def answered(connection: socket.socket, _asked: bytes) -> None:
            connection.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 2\r\n\r\n{}")

        _server, fetcher, url = self.local(answered)
        self.assertEqual(fetcher.request("GET", url, {}, timeout=3), (200, {"content-type": "application/json",
                                                                             "content-length": "2"}, b"{}"))
        self.assertEqual(fetcher.request("GET", url, {}, timeout=3, limit=1)[2], None)

    def test_only_https_is_asked(self) -> None:
        with mock.patch.object(settings.socket, "create_connection", side_effect=AssertionError("connected")):
            for url in ("http://app.example/client.json", "ftp://app.example/x", "file:///etc/passwd", "https:///x"):
                with self.subTest(url=url), self.assertRaises(OSError):
                    Fetcher().request("GET", url, {})

    def test_a_name_with_any_address_off_the_public_internet_is_not_asked(self) -> None:
        for addresses in (("127.0.0.1",), ("169.254.169.254",), ("10.1.2.3",), ("192.168.0.1",), ("100.64.0.1",),
                          ("::1",), ("::ffff:127.0.0.1",), ("fd00::1",), ("fe80::1",), ("0.0.0.0",),
                          ("93.184.215.14", "127.0.0.1")):
            with self.subTest(addresses=addresses), \
                    mock.patch.object(settings.socket, "getaddrinfo", resolving_to(*addresses)), \
                    mock.patch.object(settings.socket, "create_connection", side_effect=AssertionError("connected")), \
                    self.assertRaisesRegex(OSError, "not on the public internet"):
                Fetcher().request("GET", "https://app.example/client.json", {})

    def test_the_address_checked_is_the_one_connected_to(self) -> None:
        connected = []

        def create_connection(address: tuple, timeout: float) -> Any:
            connected.append(address)
            raise ConnectionRefusedError("refused")

        with mock.patch.object(settings.socket, "getaddrinfo", resolving_to("93.184.215.14")), \
                mock.patch.object(settings.socket, "create_connection", create_connection), \
                self.assertRaises(OSError):
            Fetcher().request("GET", "https://app.example:8443/client.json", {})
        self.assertEqual(connected, [("93.184.215.14", 8443)])

    def test_public(self) -> None:
        self.assertTrue(all(map(public, ("93.184.215.14", "2606:2800:220:1:248:1893:25c8:1946", "1.1.1.1"))))
        self.assertFalse(any(map(public, ("127.0.0.1", "10.0.0.1", "172.16.0.1", "192.168.1.1", "169.254.169.254",
                                          "100.64.0.1", "224.0.0.1", "0.0.0.0", "::1", "::", "fe80::1%eth0",
                                          "fc00::1", "::ffff:10.0.0.1", "nonsense"))))


if __name__ == "__main__":
    unittest.main()
