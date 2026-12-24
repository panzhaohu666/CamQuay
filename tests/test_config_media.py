"""Exercise live-mode Media1 requests through the engine with no sockets."""

import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

from engine import Engine

S = "{http://www.w3.org/2003/05/soap-envelope}"
M = "{http://www.onvif.org/ver10/media/wsdl}"
T = "{http://www.onvif.org/ver10/schema}"
OSD = """<m:OSDs token="label-1">
<t:VideoSourceConfigurationToken>source-2</t:VideoSourceConfigurationToken>
<t:Type>Text</t:Type>
<t:Position><t:Type>Custom</t:Type><t:Pos x="0.3" y="0.5"/></t:Position>
<t:TextString><t:Type>Plain</t:Type><t:PlainText>门卫室</t:PlainText></t:TextString>
</m:OSDs>"""
ENCODER = """<m:Configurations token="enc-1">
<t:Name>Main</t:Name><t:UseCount>1</t:UseCount><t:Encoding>H264</t:Encoding>
<t:Resolution><t:Width>1920</t:Width><t:Height>1080</t:Height></t:Resolution>
<t:Quality>5</t:Quality>
<t:RateControl><t:FrameRateLimit>25</t:FrameRateLimit>
<t:EncodingInterval>1</t:EncodingInterval><t:BitrateLimit>2048</t:BitrateLimit></t:RateControl>
<t:H264><t:GovLength>50</t:GovLength><t:H264Profile>Main</t:H264Profile></t:H264>
</m:Configurations>"""
GET_OSD = "GetOSDs"
GET_RATE = "GetVideoEncoderConfigurations"
SET_RATE = "SetVideoEncoderConfiguration"


def reply(operation, body=""):
    return (
        f'<s:Envelope xmlns:s="{S[1:-1]}" xmlns:m="{M[1:-1]}" xmlns:t="{T[1:-1]}">'
        f"<s:Body><m:{operation}Response>{body}</m:{operation}Response></s:Body></s:Envelope>"
    ).encode()


class ConfigMediaTests(unittest.TestCase):
    def setUp(self):
        guard = patch("socket.socket", side_effect=AssertionError("unexpected network"))
        guard.start()
        self.addCleanup(guard.stop)
        self.app = Engine(":memory:", False)
        self.addCleanup(self.app.close)
        row = dict(ip="192.0.2.80", port=8443, https=True, name="北门")
        snap = self.app.handle("save", {"rows": [row]})
        self.target = dict(
            project=snap["project"],
            demo=False,
            device=snap["devices"][0]["id"],
            ip=row["ip"],
            port=8443,
            https=True,
            confirmed=True,
            username="qa-operator",
            password="fictional-preview",
        )
        stub = patch("http.client.HTTPSConnection")
        self.connection = stub.start()
        self.addCleanup(stub.stop)
        self.http = self.connection.return_value
        response = self.http.getresponse.return_value.__enter__.return_value
        response.status = 200
        self.read = response.read

    def inspect(self, kind, goal, *bodies):
        self.payload = dict(self.target, kind=kind, value=goal)
        self.read.side_effect = list(bodies)
        return self.app.handle("configInspect", self.payload.copy())

    def apply(self, plan):
        return self.app.handle("configApply", dict(self.payload, ticket=plan["ticket"]))

    def operations(self, *expected):
        self.assertEqual(self.connection.call_count, len(expected))
        self.assertEqual(self.http.close.call_count, len(expected))
        self.assertEqual(self.http.request.call_count, len(expected))
        actions = []
        for connection, request, name in zip(
            self.connection.call_args_list, self.http.request.call_args_list, expected
        ):
            self.assertEqual(connection.args, ("192.0.2.80", 8443))
            verb, path, data, headers = request.args
            self.assertEqual((verb, path), ("POST", "/onvif/media_service"))
            self.assertIn(f'action="{M[1:-1]}/{name}"', headers["Content-Type"])
            self.assertNotIn(self.target["password"].encode(), data)
            envelope = ET.fromstring(data)
            self.assertEqual(envelope.tag, S + "Envelope")
            self.assertIsNotNone(envelope.find(f"{S}Header/.//{{*}}UsernameToken"))
            body = envelope.find(S + "Body")
            self.assertEqual(len(body), 1)
            self.assertEqual(body[0].tag, M + name)
            if name.startswith("Get"):
                self.assertEqual(len(body[0]), 0)
            actions.append(body[0])
        return actions

    def test_plain_osd_writes_only_once_between_recheck_and_readback(self):
        old = reply(GET_OSD, OSD)
        new = reply(GET_OSD, OSD.replace("门卫室", "北门 &amp; &lt;A&gt;"))
        plan = self.inspect("osd", "北门 & <A>", old, old, reply("SetOSD"), new)
        self.assertEqual((plan["status"], plan["before"]), ("ready", "门卫室"))
        self.operations(GET_OSD)
        result = self.apply(plan)
        self.assertEqual(
            (result["status"], result["after"]), ("verified", "北门 & <A>")
        )
        self.assertEqual(self.apply(plan)["status"], "failed")
        action = self.operations(GET_OSD, GET_OSD, "SetOSD", GET_OSD)[2]
        self.assertEqual(len(action), 1)
        osd = action.find(M + "OSD")
        self.assertEqual(osd.get("token"), "label-1")
        self.assertEqual(osd.findtext(f"{T}TextString/{T}PlainText"), "北门 & <A>")
        self.assertEqual(
            osd.find(f"{T}Position/{T}Pos").attrib, {"x": "0.3", "y": "0.5"}
        )

    def test_bitrate_persistent_write_preserves_codec_and_profile(self):
        old = reply(GET_RATE, ENCODER)
        new = reply(GET_RATE, ENCODER.replace("2048", "4096"))
        plan = self.inspect("bitrate", "4096", old, old, reply(SET_RATE), new)
        self.assertEqual((plan["status"], plan["before"]), ("ready", "2048"))
        self.operations(GET_RATE)
        result = self.apply(plan)
        self.assertEqual((result["status"], result["after"]), ("verified", "4096"))
        action = self.operations(GET_RATE, GET_RATE, SET_RATE, GET_RATE)[2]
        config, persist = action
        self.assertEqual(
            (config.tag, config.get("token")), (M + "Configuration", "enc-1")
        )
        self.assertEqual((persist.tag, persist.text), (M + "ForcePersistence", "true"))
        self.assertEqual(config.findtext(f"{T}RateControl/{T}BitrateLimit"), "4096")
        self.assertEqual(config.findtext(f"{T}H264/{T}H264Profile"), "Main")
        self.assertEqual(config.findtext(f"{T}Resolution/{T}Width"), "1920")

    def test_osd_position_changed_after_preflight_blocks_write(self):
        old = reply(GET_OSD, OSD)
        moved = reply(GET_OSD, OSD.replace('x="0.3"', 'x="0.4"'))
        plan = self.inspect("osd", "北门", old, moved)
        self.assertEqual(self.apply(plan)["status"], "failed")
        self.operations(GET_OSD, GET_OSD)

    def test_second_encoder_appearing_before_write_blocks_apply(self):
        old = reply(GET_RATE, ENCODER)
        two = reply(GET_RATE, ENCODER + ENCODER.replace("enc-1", "enc-2"))
        plan = self.inspect("bitrate", "4096", old, two)
        self.assertEqual(self.apply(plan)["status"], "failed")
        self.operations(GET_RATE, GET_RATE)

    def test_same_value_on_another_token_does_not_confirm_write(self):
        old = reply(GET_OSD, OSD)
        replaced = reply(
            GET_OSD, OSD.replace("门卫室", "北门").replace("label-1", "label-2")
        )
        plan = self.inspect("osd", "北门", old, old, reply("SetOSD"), replaced)
        self.assertEqual(self.apply(plan)["status"], "uncertain")
        self.operations(GET_OSD, GET_OSD, "SetOSD", GET_OSD)

    def test_readback_mismatch_does_not_retry(self):
        old = reply(GET_RATE, ENCODER)
        plan = self.inspect("bitrate", "4096", old, old, reply(SET_RATE), old)
        result = self.apply(plan)
        self.assertEqual((result["status"], result["after"]), ("uncertain", "2048"))
        self.assertEqual(self.apply(plan)["status"], "failed")
        self.operations(GET_RATE, GET_RATE, SET_RATE, GET_RATE)

    def test_unchanged_encoder_has_no_write_ticket(self):
        plan = self.inspect("bitrate", "2048", reply(GET_RATE, ENCODER))
        self.assertEqual(plan["status"], "unchanged")
        self.assertNotIn("ticket", plan)
        self.operations(GET_RATE)

    def test_matching_osd_text_does_not_mask_a_shifted_position(self):
        old = reply(GET_OSD, OSD)
        moved = reply(
            GET_OSD, OSD.replace("门卫室", "北门").replace('x="0.3"', 'x="0.8"')
        )
        plan = self.inspect("osd", "北门", old, old, reply("SetOSD"), moved)
        self.assertEqual(self.apply(plan)["status"], "uncertain")
        self.operations(GET_OSD, GET_OSD, "SetOSD", GET_OSD)

    def test_matching_rate_does_not_mask_an_unexpected_profile_change(self):
        old = reply(GET_RATE, ENCODER)
        changed = reply(
            GET_RATE,
            ENCODER.replace("2048", "4096").replace(
                "Main</t:H264Profile>", "High</t:H264Profile>"
            ),
        )
        plan = self.inspect("bitrate", "4096", old, old, reply(SET_RATE), changed)
        self.assertEqual(self.apply(plan)["status"], "uncertain")
        self.operations(GET_RATE, GET_RATE, SET_RATE, GET_RATE)
