"""Batch configuration uses synthetic inventory, SOAP fixtures and no real devices."""

import io
import json
import unittest
from datetime import datetime, timezone
from unittest.mock import patch
from xml.etree import ElementTree as ET

import engine
from core import onvif

D = "{http://www.onvif.org/ver10/device/wsdl}"
T = "{http://www.onvif.org/ver10/schema}"
NAME = "onvif://www.onvif.org/name/"
AREA = "onvif://www.onvif.org/location/yard"


class ConfigTests(unittest.TestCase):
    def setUp(self):
        self.app = engine.Engine(":memory:", True)
        self.addCleanup(self.app.close)
        self.request = self.target(self.app.snapshot())
        guard = patch("socket.socket", side_effect=AssertionError("unexpected network"))
        guard.start()
        self.addCleanup(guard.stop)

    def target(self, snap):
        row = snap["devices"][0]
        return dict(
            project=snap["project"],
            device=row["id"],
            demo=snap["demo"],
            ip=row["ip"],
            port=row["port"],
            https=row["https"],
            confirmed=True,
            kind="name",
            value=row["name"],
        )

    def inspect(self, **changes):
        return self.app.handle("configInspect", dict(self.request, **changes))

    def apply(self, ticket, **changes):
        return self.app.handle(
            "configApply", dict(self.request, ticket=ticket, **changes)
        )

    def test_all_demo_settings_read_confirm_readback_without_changing_inventory(self):
        before = self.app.snapshot()
        history = self.app.handle("history", {})
        for kind, value in [
            ("name", self.request["value"]),
            ("osd", "门厅 A"),
            ("bitrate", "4032"),
            ("time", "utc"),
        ]:
            p = dict(kind=kind, value=value)
            plan = self.inspect(**p)
            self.assertEqual(plan["status"], "ready")
            self.assertRegex(plan["ticket"], r"^[0-9a-f]{32}$")
            self.assertEqual(self.apply(plan["ticket"], **p)["status"], "verified")
            self.assertEqual(self.inspect(**p)["status"], "unchanged")
            self.assertEqual(self.apply(plan["ticket"], **p)["status"], "failed")
        self.assertEqual(self.app.snapshot(), before)
        self.assertEqual(self.app.handle("history", {}), history)

    def test_validate_project_values_and_authorization_before_io(self):
        for bad in [
            dict(confirmed=1),
            dict(demo=False),
            dict(device=True),
            dict(project=99),
            dict(ip="192.0.2.70"),
            dict(port=0),
            dict(username="x"),
            dict(value="other"),
            dict(kind="osd", value="a\nb"),
            dict(kind="osd", value="a\u202eb"),
            dict(kind="osd", value="a\u2028b"),
            dict(kind="osd", value="a\u2029b"),
            dict(kind="osd", value="x" * 65),
            dict(kind="time", value="other"),
            dict(kind="reset", value=""),
            *[dict(kind="bitrate", value=v) for v in ("63", "01", "65537", 184, "1e3")],
        ]:
            with self.subTest(bad=bad):
                self.assertEqual(self.inspect(**bad)["status"], "failed")

    def test_ticket_expiry_changed_plan_and_switch_invalidate(self):
        ticket = self.inspect()["ticket"]
        self.assertEqual(self.apply(ticket, kind="osd", value="新")["status"], "failed")
        self.assertEqual(self.apply(ticket)["status"], "failed")
        with patch("time.monotonic", return_value=10):
            ticket = self.inspect()["ticket"]
        with patch("time.monotonic", return_value=311):
            self.assertEqual(self.apply(ticket)["status"], "failed")
        ticket = self.inspect()["ticket"]
        self.app.handle("project", dict(name="另一项目"))
        self.app.handle("state", dict(project=self.request["project"]))
        self.assertEqual(self.apply(ticket)["status"], "failed")

    def real(self, https=True):
        self.app.handle("demo", dict(enabled=False))
        snap = self.app.handle(
            "save",
            dict(rows=[dict(ip="192.0.2.80", port=443, https=https, name="东门")]),
        )
        self.request = dict(
            self.target(snap), username="authorised", password="fictional-qa"
        )
        stub = patch("http.client.HTTPSConnection")
        self.connection = stub.start()
        self.addCleanup(stub.stop)
        self.http = self.connection.return_value
        self.http.getresponse.return_value.__enter__.return_value.status = 200
        self.body = self.http.getresponse.return_value.__enter__.return_value.read

    def reply(self, operation, xml=""):
        return (
            f'<s:Envelope xmlns:s="{onvif.SOAP}" xmlns:d="{onvif.NS}" xmlns:t="{T[1:-1]}">'
            f"<s:Body><d:{operation}Response>{xml}</d:{operation}Response></s:Body></s:Envelope>"
        ).encode()

    def scopes(self, name="original", fixed=False):
        def item(uri, mode):
            return f"<d:Scopes><t:ScopeDef>{mode}</t:ScopeDef><t:ScopeItem>{uri}</t:ScopeItem></d:Scopes>"

        return self.reply(
            "GetScopes",
            item(NAME + name, "Fixed" if fixed else "Configurable")
            + item(AREA, "Configurable")
            + item("onvif://www.onvif.org/type/video", "Fixed"),
        )

    def test_preserve_other_scopes_and_verify_on_device(self):
        self.real()
        self.body.side_effect = [
            self.scopes(),
            self.scopes(),
            self.reply("SetScopes"),
            self.scopes("%E4%B8%9C%E9%97%A8"),
        ]
        plan = self.inspect()
        self.assertEqual(plan["before"], "original")
        self.assertEqual(self.http.request.call_count, 1)
        self.assertEqual(self.apply(plan["ticket"])["status"], "verified")
        requests = self.http.request.call_args_list
        self.assertEqual(len(requests), 4)
        body = requests[2].args[2]
        self.assertNotIn(b"fictional-qa", body)
        values = ET.fromstring(body).findall(".//" + D + "SetScopes/" + D + "Scopes")
        self.assertCountEqual(
            [v.text for v in values], [AREA, NAME + "%E4%B8%9C%E9%97%A8"]
        )

    def test_refuse_http_fixed_and_stale_config(self):
        self.real(False)
        self.assertEqual(self.inspect()["status"], "failed")
        self.connection.assert_not_called()
        self.app.handle(
            "save", dict(rows=[dict(id=self.request["device"], https=True)])
        )
        self.request["https"] = True
        self.body.side_effect = [
            self.scopes(fixed=True),
            self.scopes(),
            self.scopes("changed"),
        ]
        self.assertEqual(self.inspect()["status"], "failed")
        self.assertEqual(self.apply(self.inspect()["ticket"])["status"], "failed")
        self.assertEqual(self.http.request.call_count, 3)

    def test_dropped_write_or_readback_mismatch_is_not_success(self):
        self.real()
        for tail in ([TimeoutError()], [self.reply("SetScopes"), self.scopes()]):
            self.body.side_effect = [self.scopes(), self.scopes(), *tail]
            result = self.apply(self.inspect()["ticket"])
            self.assertEqual(result["status"], "uncertain")
            self.assertNotIn("ticket", result)

    def test_rejected_or_malformed_response_does_not_expose_credentials(self):
        self.real()
        self.body.side_effect = [
            self.scopes("fictional-qa"),
            b"bad",
            b"<!DOCTYPE x><x/>",
        ]
        for _ in range(3):
            out = io.StringIO()
            engine.serve(
                self.app,
                [json.dumps(dict(id=3, action="configInspect", payload=self.request))],
                out,
            )
            self.assertNotIn("fictional-qa", out.getvalue())
            self.assertEqual(json.loads(out.getvalue())["data"]["status"], "failed")

    def test_changed_location_after_successful_rename_needs_review(self):
        self.real()
        self.body.side_effect = [
            self.scopes(),
            self.scopes(),
            self.reply("SetScopes"),
            self.scopes("%E4%B8%9C%E9%97%A8").replace(b"/yard", b"/lobby"),
        ]
        self.assertEqual(self.apply(self.inspect()["ticket"])["status"], "uncertain")

    def test_demo_time_shows_a_readable_clock_after_calibration(self):
        p = dict(kind="time", value="utc")
        plan = self.inspect(**p)
        result = self.apply(plan["ticket"], **p)
        self.assertEqual(self.inspect(**p)["before"], result["after"])

    def test_only_manual_clock_with_matching_timezone_can_be_set(self):
        self.real()
        p = dict(kind="time", value="utc")

        def clock(year, mode="Manual"):
            now = datetime.now(timezone.utc)
            return self.reply(
                "GetSystemDateAndTime",
                f"""<d:SystemDateAndTime>
            <t:DateTimeType>{mode}</t:DateTimeType><t:DaylightSavings>false</t:DaylightSavings>
            <t:TimeZone><t:TZ>CST-8</t:TZ></t:TimeZone>
            <t:UTCDateTime><t:Time><t:Hour>{now.hour}</t:Hour><t:Minute>{now.minute}</t:Minute><t:Second>{now.second}</t:Second></t:Time>
            <t:Date><t:Year>{year}</t:Year><t:Month>{now.month}</t:Month><t:Day>{now.day}</t:Day></t:Date>
            </t:UTCDateTime></d:SystemDateAndTime>""",
            )

        self.body.side_effect = [
            clock(2020, "NTP"),
            clock(2020),
            clock(2020),
            self.reply("SetSystemDateAndTime"),
            clock(datetime.now(timezone.utc).year),
        ]
        self.assertEqual(self.inspect(**p)["status"], "failed")
        self.assertEqual(
            self.apply(self.inspect(**p)["ticket"], **p)["status"], "verified"
        )
        sent = ET.fromstring(self.http.request.call_args_list[3].args[2])
        self.assertEqual(sent.findtext(".//" + D + "TimeZone/" + T + "TZ"), "CST-8")
        self.assertEqual(sent.findtext(".//" + D + "DateTimeType"), "Manual")
