"""Single-device network changes, with synthetic devices and no external network."""

import json
import sqlite3
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

from engine import Engine
from core.configuration import D, T
from core.onvif import SOAP

OLD = "192.0.2.11"
NEW = "192.0.2.150"
MAC = "02:AA:BB:CC:DD:11"


def soap(operation, body):
    return (
        f'<s:Envelope xmlns:s="{SOAP}" xmlns:d="{D[1:-1]}" xmlns:t="{T[1:-1]}">'
        f"<s:Body><d:{operation}Response>{body}</d:{operation}Response></s:Body></s:Envelope>"
    ).encode()


def nic(ip, mac=MAC):
    return soap(
        "GetNetworkInterfaces",
        f"""
    <d:NetworkInterfaces token="eth0"><t:Enabled>true</t:Enabled>
    <t:Info><t:Name>eth0</t:Name><t:HwAddress>{mac}</t:HwAddress><t:MTU>1500</t:MTU></t:Info>
    <t:IPv4><t:Enabled>true</t:Enabled><t:Config>
    <t:Manual><t:Address>{ip}</t:Address><t:PrefixLength>24</t:PrefixLength></t:Manual>
    <t:DHCP>false</t:DHCP></t:Config></t:IPv4></d:NetworkInterfaces>""",
    )


def gateway(ip="192.0.2.1"):
    return soap(
        "GetNetworkDefaultGateway",
        f"<d:NetworkGateway><t:IPv4Address>{ip}</t:IPv4Address></d:NetworkGateway>",
    )


def ack(reboot="false"):
    return soap("SetNetworkInterfaces", f"<d:RebootNeeded>{reboot}</d:RebootNeeded>")


class NetworkFlowTests(unittest.TestCase):
    def setUp(self):
        self.app = Engine(":memory:", True)
        self.addCleanup(self.app.close)
        snap = self.app.snapshot()
        self.target = dict(
            project=snap["project"],
            device=snap["devices"][0]["id"],
            demo=True,
            ip=OLD,
            port=80,
            https=False,
            confirmed=True,
            next=NEW,
            prefix=24,
        )
        self.enterContext(
            patch("socket.socket", side_effect=AssertionError("unexpected network"))
        )
        self.enterContext(patch("time.sleep"))

    def inspect(self, **changes):
        return self.app.handle("networkInspect", dict(self.target, **changes))

    def apply(self, plan, **changes):
        return self.app.handle(
            "networkApply",
            dict(self.target | dict(ticket=plan["ticket"], reserved=True), **changes),
        )

    def test_demo_updates_one_row_and_preserves_history(self):
        before = self.app.snapshot()
        history = self.app.handle("history", {})
        plan = self.inspect()
        self.assertEqual(plan["status"], "ready")
        self.assertEqual((plan["before"], plan["after"]), (OLD, NEW))
        self.assertRegex(plan["ticket"], r"^[a-f0-9]{32}$")
        self.assertEqual(self.app.snapshot(), before)
        done = self.apply(plan)
        self.assertEqual(done["status"], "verified")
        self.assertEqual(done["snapshot"], self.app.snapshot())
        before["devices"][0].update(ip=NEW, status="unknown", checked="", detail="")
        self.assertEqual(self.app.snapshot(), before)
        self.assertEqual(self.app.handle("history", {}), history)
        self.assertEqual(self.apply(plan)["status"], "failed")
        self.app.handle("demo", dict(enabled=False))
        self.assertEqual(self.app.snapshot()["devices"], [])

    def test_refuse_invalid_or_occupied_addresses_and_context(self):
        for fields in (
            [
                {"next": v}
                for v in (
                    OLD,
                    "192.0.2.12",
                    "192.0.2.255",
                    "192.0.2.0",
                    "192.0.3.1",
                    "192.0.2.015",
                    "127.0.0.1",
                    "",
                    True,
                    123,
                    None,
                )
            ]
            + [dict(prefix=v) for v in (True, 24.0, "24", 7, 31, 32)]
            + [
                dict(confirmed=1),
                dict(project=True),
                dict(port=443),
                dict(https=0),
                dict(device=True),
                dict(username="unknown"),
                dict(demo=False),
                dict(ip="192.0.2.12"),
            ]
        ):
            with self.subTest(fields=fields):
                self.assertEqual(self.inspect(**fields)["status"], "failed")

    def test_confirmation_ticket_expiry_and_fresh_preview(self):
        for invalid in (
            dict(reserved=1),
            dict(next="192.0.2.200"),
            dict(prefix=23),
            dict(ticket=""),
        ):
            plan = self.inspect()
            self.assertEqual(self.apply(plan, **invalid)["status"], "failed")
            self.assertEqual(self.apply(plan)["status"], "failed")
        with patch("time.monotonic", return_value=5):
            plan = self.inspect()
        with patch("time.monotonic", return_value=305):
            self.assertEqual(self.apply(plan)["status"], "failed")
        old = self.inspect()
        self.inspect()
        self.assertEqual(self.apply(old)["status"], "failed")
        plan = self.inspect()
        self.app.handle(
            "save", dict(rows=[dict(id=self.target["device"], name="变更")])
        )
        self.assertEqual(self.apply(plan)["status"], "failed")

    def real(self, *replies, https=True):
        self.app.handle("demo", dict(enabled=True))
        self.app.handle("demo", dict(enabled=False))
        snapshot = self.app.handle(
            "save", dict(rows=[dict(name="虚拟设备", ip=OLD, port=443, https=https)])
        )
        self.target.update(
            project=snapshot["project"],
            device=snapshot["devices"][0]["id"],
            demo=False,
            port=443,
            https=https,
            username="test-admin",
            password="test-secret",
        )
        self.conn = self.enterContext(patch("http.client.HTTPSConnection"))
        self.http = self.conn.return_value
        self.cert = self.http.sock.getpeercert
        self.identity = b"test-device-leaf"
        self.sans = [OLD, NEW]
        self.cert.side_effect = lambda binary_form=False: (
            self.identity
            if binary_form
            else {"subjectAltName": [("IP Address", v) for v in self.sans]}
        )
        response = self.http.getresponse.return_value.__enter__.return_value
        response.status = 200
        response.read.side_effect = list(replies)

    def operations(self):
        return [
            ET.fromstring(c.args[2]).find(f"{{{SOAP}}}Body")[0].tag.removeprefix(D)
            for c in self.http.request.call_args_list
        ]

    def test_trusted_peer_checked_before_every_request_and_verified_readback(self):
        self.real(nic(OLD), gateway(), nic(OLD), gateway(), ack(), nic(NEW), gateway())
        plan = self.inspect()
        self.assertEqual(
            self.operations(), ["GetNetworkInterfaces", "GetNetworkDefaultGateway"]
        )
        result = self.apply(plan)
        self.assertEqual(result["status"], "verified")
        self.assertEqual(
            [c.args[0] for c in self.conn.call_args_list], [OLD] * 5 + [NEW] * 2
        )
        self.assertEqual(self.operations().count("SetNetworkInterfaces"), 1)
        self.assertEqual(result["snapshot"]["devices"][0]["ip"], NEW)
        self.assertNotIn("test-secret", json.dumps([plan, result]))
        self.assertNotIn(MAC, json.dumps([plan, result]))

    def test_http_or_incomplete_certificate_coverage_never_sends_auth(self):
        self.real(https=False)
        self.assertEqual(self.inspect()["status"], "failed")
        self.conn.assert_not_called()
        self.app.handle("save", dict(rows=[dict(id=self.target["device"], https=True)]))
        self.target["https"] = True
        self.sans = [OLD]
        self.assertEqual(self.inspect()["status"], "failed")
        self.http.request.assert_not_called()

    def test_new_peer_rejected_before_credentials_even_with_matching_sans(self):
        self.real(nic(OLD), gateway(), nic(OLD), gateway(), ack(), nic(NEW), gateway())
        plan = self.inspect()

        def peer(binary_form=False):
            if not binary_form:
                return {"subjectAltName": [("IP Address", v) for v in self.sans]}
            return (
                self.identity if self.conn.call_args.args[0] == OLD else b"other-leaf"
            )

        self.cert.side_effect = peer
        self.assertEqual(self.apply(plan)["status"], "uncertain")
        self.assertEqual(self.http.request.call_count, 5)
        self.assertEqual(self.app.snapshot()["devices"][0]["ip"], OLD)

    def test_gateway_conflict_and_changed_interface_stop_before_write(self):
        self.real(
            nic(OLD),
            gateway(NEW),
            nic(OLD),
            gateway(),
            nic(OLD, "02:AA:BB:CC:DD:12"),
            gateway(),
        )
        self.assertEqual(self.inspect()["status"], "failed")
        self.assertEqual(self.apply(self.inspect())["status"], "failed")
        self.assertNotIn("SetNetworkInterfaces", self.operations())

    def test_ambiguous_write_or_mismatch_never_changes_inventory_or_retries(self):
        for tail in (
            [ack("true")],
            [TimeoutError()],
            [ack(), nic(OLD)],
            [ack(), nic(NEW, "02:AA:BB:CC:DD:12"), gateway()],
            [ack(), nic(NEW), gateway("192.0.2.9")],
        ):
            with self.subTest(tail=tail):
                self.real(nic(OLD), gateway(), nic(OLD), gateway(), *tail)
                plan = self.inspect()
                result = self.apply(plan)
                self.assertEqual(result["status"], "uncertain")
                self.assertNotIn("snapshot", result)
                self.assertEqual(self.app.snapshot()["devices"][0]["ip"], OLD)
                self.assertEqual(self.apply(plan)["status"], "failed")
                self.assertEqual(self.operations().count("SetNetworkInterfaces"), 1)

    def test_expiry_during_write_handshake_blocks_the_request(self):
        self.real(nic(OLD), gateway(), nic(OLD), gateway(), ack(), nic(NEW), gateway())
        with patch("time.monotonic", return_value=10) as clock:
            plan = self.inspect()

            def advance_time():
                if self.conn.call_count == 5:
                    clock.return_value = 311

            self.http.connect.side_effect = advance_time
            self.assertEqual(self.apply(plan)["status"], "failed")
        self.assertNotIn("SetNetworkInterfaces", self.operations())
        self.assertEqual(self.app.snapshot()["devices"][0]["ip"], OLD)

    def test_sync_does_not_overwrite_a_newer_endpoint_or_another_row(self):
        db, project = self.app.db, self.app.project
        row = self.app.snapshot()["devices"][0]
        with self.assertRaises(sqlite3.IntegrityError):
            db.change_ip(project, row, "192.0.2.12")
        db.save(project, [dict(id=row["id"], port=443)])
        with self.assertRaises(ValueError):
            db.change_ip(project, row, NEW)
        self.assertEqual(self.app.snapshot()["devices"][0]["ip"], OLD)

    def test_storage_error_after_readback_is_reported_without_retry(self):
        self.real(nic(OLD), gateway(), nic(OLD), gateway(), ack(), nic(NEW), gateway())
        plan = self.inspect()
        with patch.object(
            self.app.db, "change_ip", side_effect=sqlite3.OperationalError("private")
        ):
            result = self.apply(plan)
        self.assertEqual(result["status"], "uncertain")
        self.assertNotIn("private", result["detail"])
        self.assertEqual(self.operations().count("SetNetworkInterfaces"), 1)
        self.assertEqual(self.app.snapshot()["devices"][0]["ip"], OLD)
