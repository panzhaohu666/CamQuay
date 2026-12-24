"""Only in-memory synthetic accounts. No device or external network is contacted."""

import base64
import hashlib
import io
import json
import ssl
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree as ET

import engine
from core import onvif

USER = "模拟用户<&>"
PASSWORD = " 测试口令与空格 "
ROW = {"id": 10, "ip": "192.0.2.8", "port": 443, "https": True}
INFO = b"""<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope">
<s:Body><t:GetDeviceInformationResponse xmlns:t="http://www.onvif.org/ver10/device/wsdl">
<t:Model>Test-IPC</t:Model><t:SerialNumber>0023</t:SerialNumber>
<t:FirmwareVersion>v2</t:FirmwareVersion></t:GetDeviceInformationResponse></s:Body></s:Envelope>"""


class Response:
    def __init__(self, status, body):
        self.status = status
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def read(self, limit):
        return self.body[:limit]


class AuthorizationTests(unittest.TestCase):
    def setUp(self):
        stub = patch("core.onvif.http.client.HTTPSConnection")
        self.connect = stub.start()
        self.addCleanup(stub.stop)
        self.conn = self.connect.return_value

    def login(self, status=200, body=INFO):
        self.conn.getresponse.return_value = Response(status, body)
        return onvif.read_device(ROW, username=USER, password=PASSWORD)

    def test_digest_and_nonce(self):
        ns = "http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd"
        seen = set()
        for _ in range(2):
            result = self.login()
            self.assertEqual(result["model"], "Test-IPC")
            self.assertEqual(result["serial"], "0023")
            args = self.conn.request.call_args.args
            self.assertEqual(args[:2], ("POST", "/onvif/device_service"))
            self.assertNotIn(PASSWORD.encode(), args[2])
            token = ET.fromstring(args[2]).find(
                f"./{{*}}Header/{{{ns}}}Security/{{{ns}}}UsernameToken"
            )
            self.assertEqual(token.findtext(f"{{{ns}}}Username"), USER)
            created = token.findtext("{*}Created")
            self.assertRegex(created, r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
            nonce = base64.b64decode(token.findtext("{*}Nonce"), validate=True)
            seen.add(nonce)
            digest = base64.b64encode(
                hashlib.sha1(nonce + (created + PASSWORD).encode()).digest()
            ).decode()
            self.assertEqual(token.findtext("{*}Password"), digest)
        self.assertEqual(len(seen), 2)
        self.assertEqual(self.conn.request.call_count, 2)

    def test_no_http_or_incomplete_credentials(self):
        with patch("core.onvif.http.client.HTTPConnection", side_effect=AssertionError):
            with self.assertRaises(ValueError):
                onvif.read_device(
                    dict(ROW, https=False), username=USER, password=PASSWORD
                )
            for user, pw in [
                (USER, None),
                (None, PASSWORD),
                (" ", "a"),
                (USER, ""),
                ("x" * 129, "y"),
                ("x", "y" * 257),
                ("x", "a\nb"),
            ]:
                with self.assertRaises(ValueError):
                    onvif.read_device(ROW, username=user, password=pw)
        self.connect.assert_not_called()

    def test_denials_redirects_and_no_body_echo(self):
        for status, hint in [
            (401, "401"),
            (403, "403"),
            (404, "404"),
            (307, "跳转"),
            (429, "429"),
        ]:
            result = self.login(status, (USER + PASSWORD).encode())
            self.assertEqual(result["status"], "error")
            self.assertIn(hint, result["detail"])
            self.assertNotIn(USER, str(result))
            self.assertNotIn(PASSWORD.strip(), str(result))
        self.assertEqual(self.conn.request.call_count, 5)

    def test_known_soap_faults_and_unknown_text(self):
        for code, hint in [
            ("MessageExpired", "时间"),
            ("NotAuthorized", "权限"),
            ("OtherFault", "SOAP"),
        ]:
            fault = f'<s:Envelope xmlns:s="{onvif.SOAP}"><s:Body><s:Fault><s:Code><s:Subcode><s:Value>ter:{code}</s:Value></s:Subcode></s:Code><s:Reason><s:Text>PRIVATE</s:Text></s:Reason></s:Fault></s:Body></s:Envelope>'
            for status in (200, 500):
                result = self.login(status, fault.encode())
                self.assertEqual(result["status"], "error")
                self.assertIn(hint, result["detail"])
                self.assertNotIn("PRIVATE", str(result))

    def test_reflected_secret_never_reaches_model(self):
        result = self.login(body=INFO.replace(b"Test-IPC", PASSWORD.encode()))
        self.assertEqual(result["status"], "error")
        self.assertNotIn(PASSWORD.strip(), str(result))

    def test_transport_failures_are_distinct(self):
        for failure, hint, status in [
            (ssl.SSLCertVerificationError(), "证书", "error"),
            (ssl.SSLError(), "TLS", "error"),
            (TimeoutError(), "超时", "offline"),
            (ConnectionRefusedError(), "拒绝", "offline"),
            (ConnectionResetError(), "中断", "offline"),
        ]:
            self.conn.request.side_effect = failure
            result = self.login()
            self.assertEqual(result["status"], status)
            self.assertIn(hint, result["detail"])


class EngineLoginTests(unittest.TestCase):
    def setUp(self):
        with tempfile.NamedTemporaryFile(suffix=".db") as tmp:
            self.db = Path(tmp.name)
        self.addCleanup(self.db.unlink, missing_ok=True)
        self.app = engine.Engine(self.db)
        self.addCleanup(self.app.close)
        row = self.app.handle(
            "save",
            {
                "rows": [
                    dict(
                        name="测试入口",
                        ip="192.0.2.8",
                        https=True,
                        port=443,
                        serial="原序列号",
                    )
                ]
            },
        )["devices"][0]
        self.p = dict(
            project=1,
            device=row["id"],
            ip=row["ip"],
            port=443,
            https=True,
            demo=False,
            confirmed=True,
            username=USER,
            password=PASSWORD,
        )

    def test_stale_target_mode_and_missing_fields_never_send(self):
        with patch("core.onvif.read_device", side_effect=AssertionError):
            for key, value in [
                ("project", True),
                ("project", 2),
                ("device", 0),
                ("device", True),
                ("confirmed", 1),
                ("ip", "192.0.2.9"),
                ("port", 444),
                ("https", False),
                ("demo", True),
                ("ids", [1]),
            ]:
                with self.assertRaises(ValueError):
                    self.app.handle("login", {**self.p, key: value})
            self.app.handle("save", {"rows": [dict(id=self.p["device"], https=False)]})
            with self.assertRaises(ValueError):
                self.app.handle("login", dict(self.p, https=False))
        self.assertEqual(self.app.handle("history", {}), [])

    def test_no_auth_in_history_storage_or_pipe(self):
        sources = [
            dict(id=1, action="login", payload=self.p),
            dict(id=2, action="history", payload={}),
        ]
        out = io.StringIO()

        def respond(row, *, username, password):
            self.assertEqual(username, USER)
            self.assertEqual(password, PASSWORD)
            return dict(
                id=row["id"], model="CQ", status="online", detail="授权读取成功"
            )

        with patch("core.onvif.read_device", respond):
            engine.serve(
                self.app,
                io.StringIO("".join(json.dumps(s) + "\n" for s in sources)),
                out,
            )
        result, history = map(json.loads, out.getvalue().splitlines())
        self.assertTrue(result["ok"])
        self.assertEqual(result["data"]["devices"][0]["model"], "CQ")
        self.assertEqual(history["data"][0]["results"][0]["status"], "online")
        for s in [USER, PASSWORD.strip()]:
            self.assertNotIn(s, out.getvalue())
            self.assertNotIn(s.encode(), self.db.read_bytes())

    def test_demo_requires_no_credentials_and_no_contact(self):
        state = self.app.handle("demo", {"enabled": True})
        row = state["devices"][0]
        payload = dict(
            project=state["project"],
            device=row["id"],
            demo=True,
            ip=row["ip"],
            port=row["port"],
            https=row["https"],
            confirmed=True,
        )
        with patch("core.onvif.read_device", side_effect=AssertionError):
            result = self.app.handle("login", payload)
            self.assertIn("模拟登录读取成功", result["devices"][0]["detail"])
            self.assertEqual(len(self.app.handle("history", {})[0]["results"]), 1)
            with self.assertRaises(ValueError):
                self.app.handle(
                    "login", dict(payload, username=USER, password=PASSWORD)
                )

    def test_failed_login_does_not_erase_old_information_or_use_again(self):
        def read(row, **kwargs):
            if kwargs:
                return dict(id=row["id"], status="error", detail="设备拒绝了授权")
            return dict(id=row["id"], status="online", detail="公开读取")

        with patch("core.onvif.read_device", read):
            result = self.app.handle("login", self.p.copy())["devices"][0]
            self.assertEqual(result["serial"], "原序列号")
            self.assertEqual(result["status"], "error")
            later = self.app.handle("check", dict(ids=[result["id"]], confirmed=True))
            self.assertEqual(later["devices"][0]["detail"], "公开读取")
