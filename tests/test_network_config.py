"""Device-service XML fixtures. No sockets or external camera required."""

import unittest
from dataclasses import FrozenInstanceError
from unittest.mock import Mock
from xml.etree import ElementTree as ET

from core.configuration import Rejected
from core import network_config as network

D = "{http://www.onvif.org/ver10/device/wsdl}"
T = "{http://www.onvif.org/ver10/schema}"
READ = "GetNetworkInterfaces"
WRITE = "SetNetworkInterfaces"
MANUAL = """<t:Manual><t:Address>192.0.2.9</t:Address>
<t:PrefixLength>24</t:PrefixLength></t:Manual>"""
NIC = f"""<d:NetworkInterfaces token="port&amp;1">
<t:Enabled>true</t:Enabled>
<t:Info><t:Name>eth0</t:Name><t:HwAddress>02-ab-CD-12-34-56</t:HwAddress>
<t:MTU>1500</t:MTU></t:Info>
<t:IPv4><t:Enabled>1</t:Enabled>
<t:Config>{MANUAL}<t:DHCP>false</t:DHCP></t:Config></t:IPv4>
<t:IPv6><t:Enabled>true</t:Enabled></t:IPv6>
<t:Extension><v:Extra>untouched</v:Extra></t:Extension>
</d:NetworkInterfaces>"""


def response(action, contents):
    return ET.fromstring(
        f'<d:{action}Response xmlns:d="{D[1:-1]}" xmlns:t="{T[1:-1]}" '
        f'xmlns:v="urn:example:vendor" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
        f"{contents}</d:{action}Response>"
    )


def read(body=NIC):
    call = Mock(return_value=response(READ, body))
    state = network.inspect_interface(call, "192.0.2.9", 24)
    call.assert_called_once_with(READ, [])
    return state


class InterfaceTests(unittest.TestCase):
    def test_gateway_read_preserves_ipv4_and_ignores_ipv6(self):
        operation = "GetNetworkDefaultGateway"
        for values, expected in [
            ("", ()),
            ("<t:IPv6Address>2001:db8::1</t:IPv6Address>", ()),
            (
                "<t:IPv4Address>192.0.2.1</t:IPv4Address>"
                "<t:IPv4Address>192.0.2.254</t:IPv4Address>"
                "<t:IPv6Address>2001:db8::1</t:IPv6Address>",
                ("192.0.2.1", "192.0.2.254"),
            ),
        ]:
            with self.subTest(values=values):
                body = f"<d:NetworkGateway>{values}</d:NetworkGateway>"
                call = Mock(return_value=response(operation, body))
                self.assertEqual(network.ipv4_gateways(call), expected)
                call.assert_called_once_with(operation, [])

    def test_gateway_missing_ambiguous_or_malformed_is_not_an_empty_list(self):
        operation = "GetNetworkDefaultGateway"
        empty = "<d:NetworkGateway/>"
        for body in [
            "",
            empty * 2,
            "<t:NetworkGateway/>",
            "<d:NetworkGateway><t:IPv4Address/></d:NetworkGateway>",
            "<d:NetworkGateway><t:IPv4Address>bad</t:IPv4Address></d:NetworkGateway>",
            "<d:NetworkGateway><v:IPv4Address>192.0.2.1</v:IPv4Address></d:NetworkGateway>",
            "<d:NetworkGateway><t:IPv4Address>192.0.2.1/24</t:IPv4Address></d:NetworkGateway>",
            "<d:NetworkGateway><t:IPv6Address>192.0.2.1</t:IPv6Address></d:NetworkGateway>",
        ]:
            call = Mock(return_value=response(operation, body))
            with self.subTest(body=body), self.assertRaises(Rejected):
                network.ipv4_gateways(call)
            call.assert_called_once_with(operation, [])

    def test_snapshot_comparison_normalizes_mac_and_xml_booleans(self):
        state = read()
        other = read(
            NIC.replace("02-ab-CD-12-34-56", "02:AB:cd:12:34:56").replace(
                ">false<", ">0<"
            )
        )
        self.assertEqual(state, other)
        self.assertEqual(
            (state.token, state.mac, state.ip, state.prefix),
            ("port&1", "02:AB:CD:12:34:56", "192.0.2.9", 24),
        )
        self.assertNotEqual(state, read(NIC.replace("port&amp;1", "second")))
        self.assertNotEqual(state, read(NIC.replace("-56", "-57")))
        with self.assertRaises(FrozenInstanceError):
            state.ip = "192.0.2.10"

    def test_invalid_missing_or_ambiguous_interface_refused_before_write(self):
        disabled = NIC.replace("<t:Enabled>true", "<t:Enabled>0", 1)
        for body in [
            "",
            NIC + disabled.replace("port&amp;1", "other"),
            disabled,
            NIC.replace("<t:Enabled>1", "<t:Enabled>false"),
            NIC.replace("<t:Enabled>1", "<t:Enabled>yes"),
            NIC.replace("<t:Enabled>1</t:Enabled>", ""),
            NIC.replace("port&amp;1", " "),
            NIC.replace("port&amp;1", "X" * 65),
            NIC.replace(' token="port&amp;1"', ""),
            NIC.replace("02-ab-CD-12-34-56", "01:00:5E:00:01:01"),
            NIC.replace("02-ab-CD-12-34-56", "00:00:00:00:00:00"),
            NIC.replace("02-ab-CD-12-34-56", "FF:FF:FF:FF:FF:FF"),
            NIC.replace("02-ab-CD-12-34-56", "02:01:AB-CD:aa:55"),
            NIC.replace("02-ab-CD-12-34-56", "private-data"),
            NIC.replace("HwAddress", "Name"),
            NIC.replace("t:IPv4", "v:IPv4"),
            NIC.replace("t:Manual", "v:Manual"),
            NIC.replace(MANUAL, ""),
            NIC.replace(MANUAL, MANUAL * 2),
            NIC.replace(MANUAL, MANUAL + MANUAL.replace("Manual", "FromDHCP")),
            NIC.replace(MANUAL, MANUAL + MANUAL.replace("Manual", "LinkLocal")),
            NIC.replace("192.0.2.9", "192.0.2.8"),
            NIC.replace(">24<", ">25<"),
            NIC.replace(">24<", ">24.0<"),
            NIC.replace("<t:Manual>", '<t:Manual xsi:nil="true">'),
            NIC.replace("<t:Address>", "<t:Address/><t:Address>"),
            NIC.replace("false", "true"),
            NIC.replace("false", "False"),
            NIC.replace("<t:DHCP>false</t:DHCP>", ""),
            NIC.replace("<t:DHCP>", "<t:DHCP>0</t:DHCP><t:DHCP>"),
        ]:
            with self.subTest(body=body):
                call = Mock(return_value=response(READ, body))
                with self.assertRaises(Rejected) as error:
                    network.inspect_interface(call, "192.0.2.9", 24)
                self.assertNotIn("private-data", str(error.exception))
                call.assert_called_once_with(READ, [])

    def test_wrong_or_missing_device_service_response_is_not_a_snapshot(self):
        for reply in (
            None,
            response(WRITE, NIC),
            ET.fromstring("<GetNetworkInterfacesResponse/>"),
        ):
            with self.subTest(reply=reply), self.assertRaises(Rejected):
                network.inspect_interface(Mock(return_value=reply), "192.0.2.9", 24)

    def test_set_only_updates_static_address_returns_reboot_flag_without_restarting(
        self,
    ):
        state = read()
        for flag, expected in [
            ("1", True),
            ("true", True),
            ("0", False),
            ("false", False),
        ]:
            with self.subTest(flag=flag):
                ack = response(WRITE, f"<d:RebootNeeded>{flag}</d:RebootNeeded>")
                call = Mock(return_value=ack)
                self.assertIs(
                    network.write_interface(call, state, "192.0.2.10"), expected
                )
                self.assertEqual(call.call_count, 1)
                action, children = call.call_args.args
                self.assertEqual(action, WRITE)
                token, config = children
                self.assertEqual(
                    (token.tag, token.text), (D + "InterfaceToken", "port&1")
                )
                self.assertEqual(config.tag, D + "NetworkInterface")
                self.assertEqual(
                    [node.tag for node in config.iter()],
                    [
                        D + "NetworkInterface",
                        T + "IPv4",
                        T + "Manual",
                        T + "Address",
                        T + "PrefixLength",
                    ],
                )
                ipv4 = config.find(T + "IPv4")
                self.assertEqual(ipv4.findtext(f"{T}Manual/{T}Address"), "192.0.2.10")
                self.assertEqual(ipv4.findtext(f"{T}Manual/{T}PrefixLength"), "24")
                self.assertFalse(any(node.attrib for node in config.iter()))
                self.assertEqual(state.ip, "192.0.2.9")

    def test_missing_or_wrong_ack_does_not_retry_or_guess_reboot(self):
        state = read()
        flag = "<d:RebootNeeded>false</d:RebootNeeded>"
        for ack in [
            None,
            response(READ, flag),
            response(WRITE, ""),
            response(WRITE, flag * 2),
            response(WRITE, flag.replace("d:", "t:")),
            response(WRITE, flag.replace("false", "unknown")),
            response(WRITE, flag + "<v:Error/>"),
        ]:
            call = Mock(return_value=ack)
            with self.subTest(ack=ack), self.assertRaises(Rejected):
                network.write_interface(call, state, "192.0.2.10")
            self.assertEqual(call.call_count, 1)

    def test_no_call_for_invalid_snapshot_or_xml_value(self):
        call = Mock()
        with self.assertRaises(Rejected):
            network.write_interface(call, None, "192.0.2.10")
        for value in [None, "192.0.2.10/path", "192.0.2.10<xml>", "::1"]:
            with self.subTest(value=value), self.assertRaises(Rejected):
                network.write_interface(call, read(), value)
        call.assert_not_called()
