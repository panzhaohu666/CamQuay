"""Capacity examples use decimal units and fictitious group names."""

import json
import unittest
from copy import deepcopy
from unittest.mock import patch

from core.storage import calculate


ROW = dict(id=1, group="")
GROUP = dict(group="", count=1, channels=1, kbps=1000, hours=24)
PARAMS = dict(days=30, margin=20, diskTB=3, groups=[GROUP])


class StorageTests(unittest.TestCase):
    def test_mixed_groups_keep_parameter_order_and_only_public_fields(self):
        gate = dict(group="北门", count=2, channels=4, kbps=2000, hours=12)
        rows = [dict(id=2, group="北门", name="private"), ROW, dict(id=3, group="北门")]
        params = dict(PARAMS, groups=[GROUP, gate])
        before = deepcopy((rows, params))
        with patch("socket.socket", side_effect=AssertionError("unexpected socket")):
            result = calculate(rows, params)
        self.assertEqual((rows, params), before)
        self.assertEqual(
            json.loads(json.dumps(result, allow_nan=False)),
            dict(
                days=30,
                margin=20,
                diskTB=3,
                count=3,
                streams=9,
                dailyGB=97.2,
                rawTB=2.916,
                requiredTB=3.4992,
                disks=2,
                groups=[
                    dict(GROUP, streams=1, dailyGB=10.8, rawTB=0.324),
                    dict(gate, streams=8, dailyGB=86.4, rawTB=2.592),
                ],
            ),
        )

    def test_disk_ceiling_uses_unrounded_integer_totals(self):
        # 90 TB plus 10% exactly fits 99 TB, even though 90 * 1.1 > 99 in binary floats.
        for kbps, disks in ((62499, 1), (62500, 1), (62501, 2)):
            with self.subTest(kbps=kbps):
                group = dict(GROUP, kbps=kbps, hours=16)
                result = calculate(
                    [ROW], dict(days=200, margin=10, diskTB=99, groups=[group])
                )
                self.assertIs(type(result["disks"]), int)
                self.assertEqual(result["disks"], disks)
                if kbps == 62500:
                    self.assertEqual((result["rawTB"], result["requiredTB"]), (90, 99))

    def test_smallest_recording_does_not_round_to_zero(self):
        group = dict(GROUP, kbps=64, hours=1)
        result = calculate([ROW], dict(days=1, margin=0, diskTB=1, groups=[group]))
        self.assertEqual(result["dailyGB"], 0.0288)
        self.assertEqual(result["rawTB"], 0.0000288)
        self.assertEqual(result["requiredTB"], result["rawTB"])
        self.assertEqual(result["disks"], 1)

    def test_large_totals_and_upper_bounds(self):
        rows = [dict(ROW, id=i + 1) for i in range(10000)]
        group = dict(GROUP, count=len(rows), channels=64, kbps=65536)
        result = calculate(rows, dict(days=365, margin=50, diskTB=100, groups=[group]))
        self.assertEqual(result["streams"], 640000)
        self.assertEqual(result["dailyGB"], 452984832)
        self.assertEqual(result["rawTB"], 165339463.68)
        self.assertEqual(result["requiredTB"], 248009195.52)
        self.assertEqual(result["disks"], 2480092)

    def test_invalid_or_duplicate_device_selection(self):
        for rows in (
            None,
            [],
            {},
            (ROW,),
            [None],
            [{}],
            [ROW, ROW],
            [dict(ROW, group=None)],
            [dict(ROW, group=[])],
            [dict(ROW, id=True)],
            [dict(ROW, id=0)],
            [dict(ROW, id="1")],
        ):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                calculate(rows, PARAMS)

    def test_schema_is_exact(self):
        for params in (
            None,
            [],
            {},
            dict(PARAMS, token="unexpected"),
            dict(PARAMS, groups={}),
            dict(PARAMS, groups=[None]),
            dict(PARAMS, groups=[dict(GROUP, dailyGB=99)]),
        ):
            with self.subTest(params=params), self.assertRaises(ValueError):
                calculate([ROW], params)
        for data in [PARAMS, GROUP]:
            for key in data:
                subset = data.copy()
                del subset[key]
                with self.subTest(key=key), self.assertRaises(ValueError):
                    calculate(
                        [ROW],
                        subset if data is PARAMS else dict(PARAMS, groups=[subset]),
                    )

    def test_each_original_group_must_match_exactly_once(self):
        rows = [ROW, dict(id=2, group="未分组")]
        other = dict(GROUP, group="未分组")
        for groups in (
            [],
            [GROUP],
            [GROUP, GROUP],
            [GROUP, other, other],
            [GROUP, dict(other, count=2)],
            [GROUP, dict(other, group="未分组 ")],
            [GROUP, dict(other, group=["未分组"])],
            [GROUP, dict(other, group="新组")],
        ):
            with self.subTest(groups=groups), self.assertRaises(ValueError):
                calculate(rows, dict(PARAMS, groups=groups))
        result = calculate(rows, dict(PARAMS, groups=[other, GROUP]))
        self.assertEqual([g["group"] for g in result["groups"]], ["未分组", ""])

    def test_integer_fields_reject_invalid_bounds_and_coercion(self):
        limits = {
            "days": (1, 365),
            "margin": (0, 50),
            "diskTB": (1, 100),
            "count": (1, 1),
            "channels": (1, 64),
            "kbps": (64, 65536),
            "hours": (1, 24),
        }
        for key, (low, high) in limits.items():
            for value in (
                low - 1,
                high + 1,
                True,
                False,
                float(low),
                str(low),
                None,
                [],
            ):
                with (
                    self.subTest(field=key, value=value),
                    self.assertRaises(ValueError),
                ):
                    change = {key: value}
                    params = (
                        PARAMS | change
                        if key in PARAMS
                        else dict(PARAMS, groups=[GROUP | change])
                    )
                    calculate([ROW], params)
