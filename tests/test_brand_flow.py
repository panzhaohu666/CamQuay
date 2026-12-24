"""Brand evidence comes from one normal read. These tests never contact cameras."""

import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from openpyxl import load_workbook

from core import onvif
from engine import Engine


def envelope(maker="HIKVISION", model="CQ01", extra=""):
    manufacturer = (
        f"<t:Manufacturer>{maker}</t:Manufacturer>" if maker is not None else ""
    )
    return f"""<s:Envelope xmlns:s="{onvif.SOAP}"><s:Body>
    <t:GetDeviceInformationResponse xmlns:t="{onvif.NS}">
      {manufacturer}{extra}<t:Model>{model}</t:Model><t:SerialNumber>S-001</t:SerialNumber>
    </t:GetDeviceInformationResponse></s:Body></s:Envelope>""".encode()


class BrandFlow(unittest.TestCase):
    def setUp(self):
        self.enterContext(
            patch("socket.socket", side_effect=AssertionError("unexpected connection"))
        )
        self.app = Engine(":memory:", True)
        self.credentials = dict(
            username="mock-user", password="mock-secret-please-hide"
        )

    def tearDown(self):
        self.app.close()

    def temp(self, extension):
        with tempfile.NamedTemporaryFile(suffix=extension, delete=False) as f:
            path = Path(f.name)
        self.addCleanup(path.unlink, missing_ok=True)
        return path

    def read(self):
        return self.app.handle(
            "adapters", dict(project=self.app.project, demo=self.app.demo)
        )

    def toggle(self, enabled=False, key="hikvision"):
        return self.app.handle(
            "setAdapter",
            dict(
                project=self.app.project, demo=self.app.demo, key=key, enabled=enabled
            ),
        )

    def real(self, **changes):
        self.app.handle("demo", dict(enabled=False))
        snap = self.app.handle(
            "save",
            dict(
                rows=[dict(name="A", ip="192.0.2.70", port=443, https=True) | changes]
            ),
        )
        self.target = snap["devices"][0]
        self.https = self.enterContext(patch("http.client.HTTPSConnection"))
        self.http = self.https.return_value
        self.reply = self.http.getresponse.return_value.__enter__.return_value
        self.reply.status = 200

    def login(self, maker="HIKVISION", model="CQ01", extra=""):
        self.reply.read.return_value = envelope(maker, model, extra)
        row = self.target
        return self.app.handle(
            "login",
            dict(
                project=self.app.project,
                demo=False,
                device=row["id"],
                ip=row["ip"],
                port=row["port"],
                https=row["https"],
                confirmed=True,
                **self.credentials,
            ),
        )

    def test_demo_profiles_are_offline_switchable_and_project_scoped(self):
        snap = self.app.snapshot()
        history = self.app.handle("history", {})
        report = self.read()
        self.assertEqual(
            [p["key"] for p in report["profiles"]],
            ["hikvision", "dahua", "uniview", "generic"],
        )
        self.assertEqual(
            Counter(r["key"] for r in report["rows"]),
            dict(hikvision=25, dahua=25, uniview=25, generic=25),
        )
        self.assertEqual(report["rows"][0]["source"], "demo")
        disabled = self.toggle()
        self.assertEqual(disabled["rows"][0]["source"], "disabled")
        self.assertEqual(disabled["rows"][0]["key"], "generic")
        self.assertEqual(disabled["snapshot"], snap)
        self.assertEqual(self.app.handle("history", {}), history)
        self.app.handle("project", dict(name="隔离项目"))
        self.assertTrue(self.read()["profiles"][0]["enabled"])
        self.app.handle("state", dict(project=snap["project"]))
        self.assertFalse(self.read()["profiles"][0]["enabled"])
        self.assertEqual(self.toggle(True)["rows"], report["rows"])

    def test_new_demo_rows_do_not_inherit_seed_brands(self):
        self.app.handle("save", dict(rows=[dict(ip="192.0.2.200", name="新增")]))
        row = self.read()["rows"][-1]
        self.assertEqual((row["source"], row["key"]), ("unknown", "generic"))
        self.toggle()
        self.app.handle("demo", dict(enabled=False))
        self.app.handle("demo", dict(enabled=True))
        self.assertTrue(self.read()["profiles"][0]["enabled"])

    def test_bad_scope_and_unknown_rules_rejected(self):
        base = dict(project=self.app.project, demo=True, key="hikvision", enabled=False)
        for delta in (
            dict(project=True),
            dict(project=29),
            dict(enabled=0),
            dict(demo=1),
            dict(key="generic"),
            dict(key="unverified"),
            dict(key=[]),
            dict(path="bad"),
            dict(rows=[]),
        ):
            with self.subTest(delta=delta), self.assertRaises(ValueError):
                self.app.handle("setAdapter", base | delta)
        with self.assertRaises(ValueError):
            self.app.handle("adapters", base)
        self.assertTrue(self.read()["profiles"][0]["enabled"])

    def test_self_report_only_native_suggestion_and_no_extra_requests(self):
        self.real()
        for maker, key in (
            ("Hikvision", "hikvision"),
            ("DaHua", "dahua"),
            ("UNIVIEW", "uniview"),
        ):
            result = self.login(maker)
            self.assertEqual(result["devices"][0]["adapter"], key)
            evidence = self.read()["rows"][0]
            self.assertEqual((evidence["key"], evidence["source"]), (key, "reported"))
            self.assertNotIn(
                "adapter", self.toggle(False, key)["snapshot"]["devices"][0]
            )
            self.assertEqual(
                self.toggle(True, key)["snapshot"]["devices"][0]["adapter"], key
            )
        self.assertEqual(self.http.request.call_count, 3)
        self.assertNotIn("mock-secret", json.dumps(self.app.handle("history", {})))
        self.assertNotIn("mock-user", json.dumps(self.read()))

    def test_unknown_conflict_missing_and_duplicate_do_not_create_suggestions(self):
        self.real()
        for maker, model, extra in [
            ("OtherVendor", "DS-2CD2143G2-I", ""),
            ("Dahua", "DS-2CD2143G2-I", ""),
            (None, "DS-2CD2143G2-I", ""),
            ("HIKVISION", "CQ01", "<t:Manufacturer>Dahua</t:Manufacturer>"),
            ("mock-secret-please-hide", "CQ01", ""),
            ("HIKVISION", "CQ01", "<t:Model>another</t:Model>"),
        ]:
            with self.subTest(maker=maker):
                snapshot = self.login(maker, model, extra)
                self.assertNotIn("adapter", snapshot["devices"][0])
                evidence = self.read()["rows"][0]
                self.assertNotEqual(evidence["source"], "reported")
                self.assertNotIn("OtherVendor", str(self.app.handle("history", {})))
                self.assertNotIn("mock-secret", str(self.app.handle("history", {})))
                if maker is None:
                    self.assertEqual(evidence["source"], "model")

    def test_history_keeps_its_original_public_fields(self):
        self.real()
        self.login("Uniview")
        entry = self.app.handle("history", {})[0]["results"][0]
        self.assertEqual(set(entry), {"id", "name", "ip", "status", "detail"})
        self.assertEqual(self.read()["rows"][0]["source"], "reported")

    def test_ambiguous_soap_body_never_enables_a_template(self):
        self.real()
        self.reply.read.return_value = envelope().replace(
            b"</s:Envelope>", b"<s:Body/></s:Envelope>"
        )
        snap = self.app.handle("check", dict(ids=[self.target["id"]], confirmed=True))
        self.assertNotIn("adapter", snap["devices"][0])
        self.assertEqual(snap["devices"][0]["status"], "error")

    def test_old_results_do_not_survive_new_observation_or_identity_edits(self):
        self.real()
        self.login()
        self.login(None)
        self.assertNotIn("adapter", self.app.snapshot()["devices"][0])
        self.login()
        self.reply.status = 403
        self.assertNotIn("adapter", self.login()["devices"][0])
        self.reply.status = 200
        self.login()

        def edit(**changes):
            return self.app.handle(
                "save", dict(rows=[dict(id=self.target["id"], **changes)])
            )["devices"][0]

        self.assertIn("adapter", edit(name="改名"))
        self.assertNotIn("adapter", edit(serial="S-002"))
        self.login()
        self.assertNotIn("adapter", edit(model="other"))
        self.login()
        self.assertNotIn("adapter", edit(port=8443))
        self.assertNotIn("adapter", edit(adapter="uniview", manufacturer="uniview"))

    def test_regular_read_and_periodic_check_feed_the_same_rules(self):
        self.real()
        self.reply.read.return_value = envelope("Dahua")
        self.app.handle("check", dict(ids=[self.target["id"]], confirmed=True))
        self.assertEqual(self.read()["rows"][0]["key"], "dahua")
        self.reply.read.return_value = envelope("Uniview")
        self.app.handle(
            "refresh",
            dict(
                confirmed=True,
                demo=False,
                project=self.app.project,
                targets=[{k: self.target[k] for k in ("id", "ip", "port", "https")}],
            ),
        )
        self.assertEqual(self.read()["rows"][0]["key"], "uniview")
        self.assertEqual(self.http.request.call_count, 2)

    def test_http_or_user_model_does_not_enable_native_templates(self):
        self.real(https=False, model="DH-IPC-HFW1230S")
        self.assertEqual(self.read()["rows"][0]["source"], "model")
        with patch("http.client.HTTPConnection", return_value=self.http):
            self.reply.read.return_value = envelope("Dahua")
            self.app.handle("check", dict(ids=[self.target["id"]], confirmed=True))
        self.assertEqual(self.read()["rows"][0]["key"], "dahua")
        self.assertNotIn("adapter", self.app.snapshot()["devices"][0])

    def test_history_retention_and_real_preferences_in_demo(self):
        path = self.temp(".sqlite3")
        self.app.close()
        self.app = Engine(path, False)
        self.real()
        self.login()
        self.toggle()
        self.app.handle("demo", dict(enabled=True))
        self.assertTrue(self.read()["profiles"][0]["enabled"])
        self.app.handle("demo", dict(enabled=False))
        self.assertFalse(self.read()["profiles"][0]["enabled"])
        self.app.close()
        self.app = Engine(path, False)
        self.assertEqual(self.read()["rows"][0]["source"], "reported")
        self.assertTrue(self.read()["profiles"][0]["enabled"])
        row = self.app.handle("save", dict(rows=[dict(ip="192.0.2.71", name="B")]))[
            "devices"
        ][1]
        for _ in range(30):
            self.app.db.record(
                self.app.project, [dict(id=row["id"], status="offline", detail="test")]
            )
        self.assertNotIn("adapter", self.app.snapshot()["devices"][0])

    def test_report_contains_source_and_rule_change_invalidates_preview(self):
        self.real()
        self.login()
        context = dict(project=self.app.project, demo=False)
        report = self.app.handle(
            "acceptance", dict(context, ids=[self.target["id"]], baseline="none")
        )
        path = self.temp(".xlsx")
        payload = dict(context, path=str(path), token=report["token"])
        self.assertEqual(self.app.handle("acceptanceExport", payload), 1)
        workbook = load_workbook(path)
        try:
            headers, values = workbook["健康明细"].values
            row = dict(zip(headers, values))
            self.assertEqual(row["品牌参考"], "海康威视")
            self.assertEqual(row["识别依据"], "设备自报")
        finally:
            workbook.close()
        self.toggle()
        with self.assertRaises(ValueError):
            self.app.handle("acceptanceExport", payload)
