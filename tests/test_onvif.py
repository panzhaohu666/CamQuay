"""Exercise only a loopback simulator and recorded, fictitious input."""

import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from core import onvif

INFO = b"""<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope">
<s:Body><t:GetDeviceInformationResponse xmlns:t="http://www.onvif.org/ver10/device/wsdl">
<t:Model>CQ-012</t:Model><t:FirmwareVersion>2.5</t:FirmwareVersion>
<t:SerialNumber>0023</t:SerialNumber></t:GetDeviceInformationResponse></s:Body></s:Envelope>"""


class Camera(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        message = self.rfile.read(int(self.headers["Content-Length"]))
        if (
            self.path != "/onvif/device_service"
            or b"GetDeviceInformation" not in message
        ):
            return self.send_error(400)
        self.send_response(self.server.status)
        self.send_header("Location", "http://127.0.0.1/")
        self.end_headers()
        self.wfile.write(self.server.body)


class DeviceTests(unittest.TestCase):
    def setUp(self):
        self.server = HTTPServer(("127.0.0.1", 0), Camera)
        self.server.status = 200
        self.server.body = INFO
        worker = threading.Thread(
            target=self.server.serve_forever, args=(0.01,), daemon=True
        )
        worker.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def check(self):
        return onvif.read_device(
            dict(id=42, ip="127.0.0.1", port=self.server.server_port, https=False)
        )

    def test_get_info(self):
        self.assertTrue(hasattr(onvif, "read_device"))
        result = self.check()
        self.assertEqual(
            [result[k] for k in ("id", "status", "model", "serial", "firmware")],
            [42, "online", "CQ-012", "0023", "2.5"],
        )

    def test_no_follow_or_false_success(self):
        self.assertTrue(hasattr(onvif, "read_device"))
        for status, body in [
            (302, INFO),
            (401, INFO),
            (200, b"<html/>"),
            (200, b"x" * 280000),
            (200, b"<bad"),
        ]:
            self.server.status, self.server.body = status, body
            result = self.check()
            self.assertEqual(result["status"], "error")
            self.assertNotIn("model", result)

    def test_hello_uses_sender_address(self):
        self.assertTrue(hasattr(onvif, "parse_hello"))
        message = b"""<Envelope xmlns:d="http://schemas.xmlsoap.org/ws/2005/04/discovery">
        <Body><d:Hello><d:Types>dn:NetworkVideoTransmitter</d:Types>
        <d:XAddrs>https://192.168.4.9:8443/onvif/device_service</d:XAddrs></d:Hello></Body></Envelope>"""
        self.assertIsNone(onvif.parse_hello(message, "192.168.4.8"))
        self.assertEqual(
            onvif.parse_hello(message, "192.168.4.9"),
            dict(ip="192.168.4.9", port=8443, https=True),
        )
        self.assertIsNone(onvif.parse_hello(b"<bad", "192.168.4.9"))
        self.assertIsNone(
            onvif.parse_hello(message.replace(b"Hello", b"Bye"), "192.168.4.9")
        )
