"""Protocol fixtures use only fabricated messages and a fake UDP transport."""

import socket
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

from core import onvif

SOAP = "http://www.w3.org/2003/05/soap-envelope"
NS = "http://schemas.xmlsoap.org/ws/2005/04/discovery"
ADDR = "http://schemas.xmlsoap.org/ws/2004/08/addressing"


def message(token, sender="192.0.2.14", address=None):
    address = address or f"https://{sender}:8443/onvif/device_service"
    body = f"<d:XAddrs>{address}</d:XAddrs>"
    if token:
        body = f"<d:ProbeMatches><d:ProbeMatch>{body}</d:ProbeMatch></d:ProbeMatches>"
    else:
        body = f"<d:Hello>{body}</d:Hello>"
    return (
        f"""<s:Envelope xmlns:s="{SOAP}" xmlns:d="{NS}" xmlns:a="{ADDR}">
    <s:Header><a:RelatesTo>{token or ""}</a:RelatesTo></s:Header><s:Body>{body}</s:Body>
    </s:Envelope>""".encode(),
        (sender, 3702),
    )


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.assertTrue(hasattr(onvif, "discover"))
        stub = patch("core.onvif.socket.socket")
        self.sock = stub.start().return_value.__enter__.return_value
        self.addCleanup(stub.stop)

    def test_one_scoped_standard_probe_only_matching_replies(self):
        tokens = set()

        def send(payload, destination):
            self.assertEqual(destination, ("239.255.255.250", 3702))
            root = ET.fromstring(payload)
            key = root.findtext(f"{{{SOAP}}}Header/{{{ADDR}}}MessageID")
            self.assertTrue(key.startswith("urn:uuid:"))
            tokens.add(key)
            types = root.findtext(f"{{{SOAP}}}Body/{{{NS}}}Probe/{{{NS}}}Types")
            self.assertTrue(types.endswith(":NetworkVideoTransmitter"))
            self.sock.recvfrom.side_effect = [
                message("stale", "192.0.2.15"),
                message(None, "192.0.2.16"),
                message(key, "198.51.100.22"),
                message(key, "192.0.2.21", "https://192.0.2.14/onvif/device_service"),
                message(
                    key, "192.0.2.22", "https://user@192.0.2.22/onvif/device_service"
                ),
                message(key, "192.0.2.1"),
                message(key, "192.0.2.255"),
                message(key),
                message(key),
                (b"<invalid", ("192.0.2.6", 3702)),
                TimeoutError(),
            ]

        self.sock.sendto.side_effect = send
        for _ in range(2):
            rows = onvif.discover("192.0.2.1", 24, "probe")
            self.assertEqual(rows, [{"ip": "192.0.2.14", "https": True, "port": 8443}])
        self.assertEqual(len(tokens), 2)
        self.assertEqual(self.sock.sendto.call_count, 2)
        self.sock.bind.assert_called_with(("192.0.2.1", 0))
        self.sock.setsockopt.assert_any_call(
            socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 1
        )
        self.sock.setsockopt.assert_any_call(
            socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton("192.0.2.1")
        )

    def test_hello_does_not_send_and_filters_foreign_network(self):
        self.sock.recvfrom.side_effect = [
            message(None, "198.51.100.40"),
            message(None),
            TimeoutError(),
        ]
        self.assertEqual(
            onvif.discover("192.0.2.2", 24, "hello"),
            [dict(ip="192.0.2.14", https=True, port=8443)],
        )
        self.sock.sendto.assert_not_called()
        self.sock.setsockopt.assert_any_call(
            socket.IPPROTO_IP,
            socket.IP_ADD_MEMBERSHIP,
            socket.inet_aton("239.255.255.250") + socket.inet_aton("192.0.2.2"),
        )

    def test_no_adapter_or_unknown_mode_no_packets(self):
        for values in [
            ("0.0.0.0", 24, "probe"),
            ("127.0.0.1", 24, "probe"),
            ("192.0.2.1", 0, "probe"),
            ("192.0.2.1", True, "probe"),
            ("192.0.2.1", 24, "other"),
            ("192.0.2.1", 32, "probe"),
        ]:
            with self.assertRaises(ValueError):
                onvif.discover(*values)
        self.sock.sendto.assert_not_called()
        self.sock.bind.assert_not_called()

    def test_timeout_no_results_and_bind_error(self):
        self.sock.recvfrom.side_effect = TimeoutError()
        self.assertEqual(onvif.discover("192.0.2.2", 24, "hello"), [])
        self.sock.bind.side_effect = OSError("fake")
        with self.assertRaisesRegex(ValueError, "网卡"):
            onvif.discover("192.0.2.2", 24, "probe")
