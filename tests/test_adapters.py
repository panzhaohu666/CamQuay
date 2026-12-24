"""Offline ONVIF identity classification with fictitious inventory records."""

import unittest

from core import adapters

DEVICE = dict(id=17, model="CQ-B420", status="online", detail="", https=True)


class AdapterTests(unittest.TestCase):
    def test_known_manufacturer_names_ignore_case_and_company_punctuation(self):
        cases = {
            "hikvision": (
                "HiKVISION",
                " 海康威视 ",
                "杭州海康威视数字技术股份有限公司",
                "Hangzhou Hikvision Digital Technology Co., Ltd.",
            ),
            "dahua": (
                "DaHua",
                "大华",
                "大华股份",
                "浙江大华技术股份有限公司",
                "Zhejiang Dahua Technology CO.,LTD",
                "Dahua   Technology",
            ),
            "uniview": (
                "UNV",
                "Uniview",
                "宇视",
                "宇视科技",
                "浙江宇视科技有限公司",
                "Zhejiang Uniview Technologies Co.， Ltd.",
            ),
        }
        for key, names in cases.items():
            for name in names:
                with self.subTest(name=name):
                    self.assertEqual(adapters.manufacturer(name), key)

    def test_missing_manufacturer_is_distinct_from_unsupported_or_malformed(self):
        for name in ("", "  ", None):
            self.assertEqual(adapters.manufacturer(name), "")
        for name in (
            "Other",
            "Hikvision compatible",
            "UNV OEM",
            "大华摄像机",
            "Dahua / Hikvision",
            "Hikvision\nDahua",
            "Dah.ua",
            "Da hua",
            "UNV@qa",
            "Uniview\u200b",
            "大华" + " " * 150,
        ):
            with self.subTest(name=name):
                self.assertEqual(adapters.manufacturer(name), "generic")

    def test_only_specific_model_signatures_are_used_for_inference(self):
        for model, key in (
            (" DS-2CD2143G2-I ", "hikvision"),
            ("iDS-2CD7A46G0/P-IZHS", "hikvision"),
            ("DS-7608NI-K2/8P", "hikvision"),
            ("dh-ipc-hfw1230s", "dahua"),
            ("DHI-NVR5216-16P-4KS2", "dahua"),
            ("UNV-IPC2124SR3-DPF28", "uniview"),
            ("UNV-NVR301-08S3", "uniview"),
        ):
            with self.subTest(model=model):
                self.assertEqual(adapters.model_vendor(model), key)
        for model in (
            "",
            None,
            "IPC",
            "IPC2124SR3-DPF28",
            "NVR301-08S3",
            "NVR",
            "DS-2CD",
            "DS-X000",
            "CQ-B420",
            "XDS-2CD2043",
            "DH-IPC-",
            "UNV-IPC",
            "DS-2CD2143\nUNV",
            "UNV-IPC22 http://example",
        ):
            with self.subTest(model=model):
                self.assertEqual(adapters.model_vendor(model), "")

    def test_profiles_are_independent_and_generic_is_always_enabled(self):
        altered = adapters.profiles({"hikvision", "generic"})
        self.assertEqual(
            [(p["key"], p["name"], p["enabled"]) for p in altered],
            [
                ("hikvision", "海康威视", False),
                ("dahua", "大华", True),
                ("uniview", "宇视", True),
                ("generic", "通用 ONVIF", True),
            ],
        )
        self.assertTrue(all(p["description"] for p in altered))
        altered[1]["enabled"] = False
        self.assertTrue(all(p["enabled"] for p in adapters.profiles(set())))

    def test_reported_and_inferred_identities_have_different_sources(self):
        row = dict(DEVICE, model="DS-2CD2143G2-I")
        for key, source in [("hikvision", "reported"), ("", "model")]:
            result = adapters.identify(row, key, set())
            self.assertEqual(
                (result["id"], result["key"], result["source"], result["brand"]),
                (17, "hikvision", source, "海康威视"),
            )
        self.assertEqual(adapters.identify(DEVICE, "dahua", set())["key"], "dahua")

    def test_contradictory_or_unknown_evidence_never_selects_specific_profile(self):
        row = dict(DEVICE, model="DH-IPC-HFW1230S")
        for reported in ["hikvision", "generic", "unexpected"]:
            result = adapters.identify(row, reported, set())
            self.assertEqual(
                (result["key"], result["source"], result["brand"]),
                ("generic", "conflict", "通用 ONVIF"),
            )
            self.assertIn("核对", result["advice"])
        for reported in ["", "generic"]:
            result = adapters.identify(DEVICE, reported, set())
            self.assertEqual((result["key"], result["source"]), ("generic", "unknown"))

    def test_disabled_profile_keeps_identity_but_does_not_override_conflict(self):
        row = dict(DEVICE, model="UNV-IPC2124SR3-DPF28")
        for reported in ("uniview", ""):
            result = adapters.identify(row, reported, {"uniview"})
            self.assertEqual(
                (result["key"], result["brand"], result["source"]),
                ("generic", "宇视", "disabled"),
            )
        result = adapters.identify(row, "dahua", {"dahua", "uniview"})
        self.assertEqual(result["source"], "conflict")

    def test_demo_never_assigns_a_vendor_from_the_row_number(self):
        self.assertEqual(
            adapters.identify(DEVICE, "", set(), demo=True)["source"], "unknown"
        )
        result = adapters.identify(DEVICE, "dahua", set(), demo=True)
        self.assertEqual((result["key"], result["source"]), ("dahua", "demo"))
        result = adapters.identify(DEVICE, "dahua", {"dahua"}, demo=True)
        self.assertEqual((result["key"], result["source"]), ("generic", "disabled"))

    def test_advice_is_local_and_preserves_the_untrusted_input_boundary(self):
        advice = [
            adapters.identify(DEVICE, key, set())["advice"]
            for key in ("hikvision", "dahua", "uniview", "generic")
        ]
        self.assertEqual(len(set(advice)), 4)
        for patch, expected in [
            (dict(status="error", detail="HTTPS 证书验证失败"), "证书"),
            (dict(status="error", detail="HTTP 401 · 设备要求授权"), "账号"),
            (dict(https=False), "HTTPS"),
            (dict(status="offline"), "网络"),
        ]:
            row = dict(DEVICE | patch, password="DO_NOT_EXPOSE", model="DO_NOT_EXPOSE")
            row["detail"] += " DO_NOT_EXPOSE"
            before = row.copy()
            out = adapters.identify(row, "dahua", set())
            self.assertEqual(set(out), {"id", "key", "source", "brand", "advice"})
            self.assertIn(expected, out["advice"])
            self.assertNotIn("DO_NOT_EXPOSE", str(out))
            self.assertEqual(row, before)
