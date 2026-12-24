"""Media1 configuration requests against in-memory, fictitious SOAP payloads."""

import unittest
from unittest.mock import Mock
from xml.etree import ElementTree as ET

from core import media_config as media

M = "{http://www.onvif.org/ver10/media/wsdl}"
T = "{http://www.onvif.org/ver10/schema}"
OSD = """<m:OSDs token="osd1">
  <t:VideoSourceConfigurationToken>source1</t:VideoSourceConfigurationToken>
  <t:Type>Text</t:Type>
  <t:Position><t:Type>Custom</t:Type><t:Pos x="-0.4" y="0.2"/></t:Position>
  <t:TextString IsPersistentText="true"><t:Type>Plain</t:Type><t:FontSize>16</t:FontSize>
    <t:PlainText> 东门 &amp; 大厅 </t:PlainText></t:TextString>
</m:OSDs>"""
ENCODER = """<m:Configurations token="encoder1">
  <t:Name>主码流</t:Name><t:UseCount>1</t:UseCount><t:Encoding>H264</t:Encoding>
  <t:Resolution><t:Width>1920</t:Width><t:Height>1080</t:Height></t:Resolution>
  <t:Quality>6</t:Quality><t:RateControl>
    <t:FrameRateLimit>25</t:FrameRateLimit><t:EncodingInterval>1</t:EncodingInterval>
    <t:BitrateLimit>2048</t:BitrateLimit></t:RateControl>
  <t:H264><t:GovLength>50</t:GovLength><t:H264Profile>High</t:H264Profile></t:H264>
  <t:Extension><x:EncodingMode enabled="true">保留</x:EncodingMode></t:Extension>
</m:Configurations>"""


def response(operation, body=""):
    return ET.fromstring(
        f'<m:{operation}Response xmlns:m="{M[1:-1]}" xmlns:t="{T[1:-1]}" '
        f'xmlns:x="urn:example:camera">{body}</m:{operation}Response>'
    )


class MediaTests(unittest.TestCase):
    def test_osd_only_changes_unique_plain_text_and_retains_other_settings(self):
        date = OSD.replace("osd1", "date1").replace(">Plain<", ">DateAndTime<")
        reply = response("GetOSDs", date + OSD)
        original = ET.tostring(reply)
        call = Mock(side_effect=[reply, response("SetOSD")])
        display, state = media.inspect_media(call, "osd")
        call.assert_called_once_with("GetOSDs", [])
        self.assertEqual(display, " 东门 & 大厅 ")
        before = media.fingerprint(state)
        media.write_media(call, "osd", state, "车库 <01> & 西门")
        operation, children = call.call_args.args
        self.assertEqual(operation, "SetOSD")
        self.assertEqual(len(children), 1)
        sent = ET.fromstring(ET.tostring(children[0]))
        self.assertEqual(sent.tag, M + "OSD")
        text = sent.find(T + "TextString/" + T + "PlainText")
        self.assertEqual(text.text, "车库 <01> & 西门")
        text.text = display
        sent.tag = M + "OSDs"
        self.assertEqual(ET.tostring(sent), ET.tostring(reply[1]))
        self.assertEqual(ET.tostring(reply), original)
        self.assertEqual(media.fingerprint(state), before)

    def test_encoder_preserves_codec_profile_rate_settings_and_extensions(self):
        reply = response("GetVideoEncoderConfigurations", ENCODER)
        call = Mock(side_effect=[reply, response("SetVideoEncoderConfiguration")])
        display, state = media.inspect_media(call, "bitrate")
        call.assert_called_once_with("GetVideoEncoderConfigurations", [])
        self.assertEqual(display, "2048")
        media.write_media(call, "bitrate", state, "4096")
        operation, children = call.call_args.args
        self.assertEqual(operation, "SetVideoEncoderConfiguration")
        config, persist = children
        self.assertEqual((persist.tag, persist.text), (M + "ForcePersistence", "true"))
        self.assertEqual(config.tag, M + "Configuration")
        bitrate = config.find(T + "RateControl/" + T + "BitrateLimit")
        self.assertEqual(bitrate.text, "4096")
        config.tag = M + "Configurations"
        bitrate.text = display
        self.assertEqual(ET.tostring(config), ET.tostring(reply[0]))

    def test_missing_ambiguous_or_invalid_configurations_rejected_without_write(self):
        for kind, operation, bodies in [
            (
                "osd",
                "GetOSDs",
                [
                    "",
                    OSD + OSD.replace("osd1", "osd2"),
                    OSD + OSD.replace(">Plain<", ">Date<"),
                    OSD.replace(">Plain<", ">Time<"),
                    OSD.replace(">Text<", ">Image<"),
                    OSD.replace("PlainText", "Other"),
                    OSD.replace("osd1", ""),
                    OSD.replace("<t:PlainText>", "<t:PlainText/><t:PlainText>"),
                    OSD.replace("source1", ""),
                ],
            ),
            (
                "bitrate",
                "GetVideoEncoderConfigurations",
                [
                    "",
                    ENCODER * 2,
                    ENCODER.replace("RateControl", "Other"),
                    ENCODER.replace("encoder1", " "),
                    ENCODER.replace("2048", "-1"),
                    ENCODER.replace("2048", "0"),
                    ENCODER.replace("2048", "1.2"),
                    ENCODER.replace("2048", "sensitive"),
                    ENCODER.replace("2048", "1</t:BitrateLimit><t:BitrateLimit>2"),
                    ENCODER.replace("t:BitrateLimit", "x:BitrateLimit"),
                ],
            ),
        ]:
            for body in bodies:
                with self.subTest(kind=kind, body=body):
                    call = Mock(return_value=response(operation, body))
                    with self.assertRaises(ValueError) as error:
                        media.inspect_media(call, kind)
                    self.assertNotIn("sensitive", str(error.exception))
                    call.assert_called_once_with(operation, [])

    def test_wrong_operation_and_malformed_ack_are_not_success(self):
        call = Mock(return_value=response("SetOSD", OSD))
        with self.assertRaises(ValueError):
            media.inspect_media(call, "osd")
        _, state = media.inspect_media(
            Mock(return_value=response("GetOSDs", OSD)), "osd"
        )
        for bad in [None, response("GetOSDs"), response("SetOSD", "<x:Error/>")]:
            call = Mock(return_value=bad)
            with self.assertRaises(ValueError):
                media.write_media(call, "osd", state, "新内容")
            self.assertEqual(call.call_count, 1)

    def test_wrong_kind_invalid_values_or_crossed_state_never_sent(self):
        _, state = media.inspect_media(
            Mock(return_value=response("GetOSDs", OSD)), "osd"
        )
        _, video = media.inspect_media(
            Mock(return_value=response("GetVideoEncoderConfigurations", ENCODER)),
            "bitrate",
        )
        call = Mock()
        with self.assertRaises(ValueError):
            media.inspect_media(call, "unsupported")
        for kind, snapshot, value in [
            ("osd", video, "文字"),
            ("bitrate", state, "2048"),
            ("bitrate", video, "0"),
            ("bitrate", video, "1.0"),
            ("osd", state, "abc\0"),
            ("osd", None, "abc"),
        ]:
            with self.subTest(kind=kind, value=value), self.assertRaises(ValueError):
                media.write_media(call, kind, snapshot, value)
        call.assert_not_called()

    def test_fingerprint_detects_token_and_non_target_change_ignores_indentation(self):
        def digest(body):
            _, state = media.inspect_media(
                Mock(return_value=response("GetVideoEncoderConfigurations", body)),
                "bitrate",
            )
            return media.fingerprint(state)

        current = digest(ENCODER)
        self.assertEqual(len(current), 64)
        self.assertEqual(digest(ENCODER.replace("\n  ", "")), current)
        self.assertNotEqual(digest(ENCODER.replace("encoder1", "encoder2")), current)
        self.assertNotEqual(digest(ENCODER.replace("High", "Main")), current)
        self.assertNotEqual(digest(ENCODER.replace("2048", "4096")), current)
        self.assertNotEqual(digest(ENCODER.replace("true", "false")), current)
