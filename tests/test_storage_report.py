"""Read back the two-sheet recording estimate without touching a real project."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4
from zipfile import ZipFile

from openpyxl import load_workbook

from core.storage import calculate
from core.storage_report import write_storage


def example():
    gate = dict(group="入口", count=2, channels=4, kbps=2000, hours=12)
    other = dict(group="", count=1, channels=1, kbps=1000, hours=24)
    rows = [dict(id=1, group="入口"), dict(id=2, group="入口"), dict(id=3, group="")]
    data = calculate(rows, dict(days=30, margin=20, diskTB=3, groups=[gate, other]))
    return dict(
        data,
        project=1,
        projectName="交付项目",
        generated="2026-12-24 10:00:00",
        demo=False,
        whole=True,
        token="private-token",
    )


def contents(sheet):
    return "\n".join(
        str(value) for row in sheet.values for value in row if value is not None
    )


class StorageExportTests(unittest.TestCase):
    def setUp(self):
        directory = Path(tempfile.gettempdir()) / f"camquay-{uuid4().hex}"
        directory.mkdir()
        self.addCleanup(directory.rmdir)
        self.path = directory / "录像容量.xlsx"
        self.addCleanup(self.path.unlink, missing_ok=True)
        self.report = example()

    def export(self):
        write_storage(self.path, self.report)
        book = load_workbook(self.path)
        self.addCleanup(book.close)
        self.assertEqual(book.sheetnames, ["容量概览", "分组明细"])
        return book.worksheets

    def test_totals_assumptions_and_print_layout(self):
        overview, details = self.export()
        text = contents(overview)
        for term in (
            "交付项目",
            "2026-12-24 10:00:00",
            "正式项目",
            "全项目",
            "十进制",
            "向上取整",
            "RAID",
            "文件系统",
            "余量",
            "标称",
            "kbps",
            "留存",
            "每日",
            "原始容量",
        ):
            self.assertIn(term, text)
        for ref, expected in {
            "B6": 3.4992,
            "D6": 2,
            "B7": 97.2,
            "D7": 2.916,
            "B8": 3,
            "D8": 9,
            "B10": 30,
            "D10": 0.2,
            "B11": 3,
            "D11": 6,
        }.items():
            self.assertEqual(overview[ref].value, expected)
            self.assertEqual(overview[ref].data_type, "n")
        self.assertEqual(overview["D10"].number_format, "0%")
        self.assertEqual(
            list(details.values)[1:],
            [
                ("入口", 2, 4, 2000, 12, 8, 86.4, 2.592),
                (None, 1, 1, 1000, 24, 1, 10.8, 0.324),
            ],
        )
        for sheet in (overview, details):
            self.assertTrue(sheet.sheet_properties.pageSetUpPr.fitToPage)
            self.assertEqual(sheet.page_setup.fitToWidth, 1)
            self.assertIn("正式项目", sheet.oddFooter.left.text)
        self.assertEqual(overview.page_setup.fitToHeight, 1)
        self.assertEqual(details.page_setup.fitToHeight, 0)
        self.assertEqual(details.auto_filter.ref, details.dimensions)
        self.assertTrue(details.freeze_panes)
        self.assertTrue(details.print_title_rows)

    def test_demo_literal_names_and_only_selected_fields(self):
        self.report.update(
            projectName="=A1", demo=True, whole=False, username="private-user"
        )
        self.report["groups"][0].update(group="=1+1", password="private-password")
        self.report["groups"][1].update(group="未分组")
        overview, details = self.export()
        self.assertIn("部分设备", contents(overview))
        self.assertIn("演示数据", contents(overview))
        self.assertEqual(overview["B2"].value, "=A1")
        self.assertEqual(details["A2"].value, "=1+1")
        self.assertEqual(details["A3"].value, "未分组")
        for sheet in (overview, details):
            self.assertIn("演示数据", sheet.oddFooter.left.text)
            self.assertFalse(
                any(
                    c.data_type in ("f", "e") or c.hyperlink
                    for row in sheet
                    for c in row
                )
            )
        with ZipFile(self.path) as archive:
            for part in archive.namelist():
                self.assertNotIn(b"private-", archive.read(part))

    def test_small_results_retain_precision_and_long_names_wrap(self):
        rows = [dict(id=1, group="甲" * 80)]
        group = dict(group=rows[0]["group"], count=1, channels=1, kbps=64, hours=1)
        self.report.update(
            calculate(rows, dict(days=1, margin=1, diskTB=1, groups=[group]))
        )
        overview, details = self.export()
        self.assertEqual(overview["B6"].value, 0.000029088)
        self.assertEqual(details["H2"].value, 0.0000288)
        self.assertTrue(details["A2"].alignment.wrap_text)
        self.assertGreater(details.row_dimensions[2].height, 48)

    def test_rejected_extension_and_invalid_text_preserve_file(self):
        self.path.write_bytes(b"previous")
        with self.assertRaisesRegex(ValueError, "xlsx"):
            write_storage(self.path.with_suffix(".xls"), self.report)
        for bad in ("bad\x00name", "x" * 32768):
            self.report["groups"][0]["group"] = bad
            with self.assertRaises(ValueError):
                write_storage(self.path, self.report)
        self.assertEqual(self.path.read_bytes(), b"previous")
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_failed_commit_leaves_no_temp_file_and_keeps_existing_report(self):
        self.path.write_bytes(b"previous")
        with patch.object(Path, "replace", side_effect=PermissionError(str(self.path))):
            with self.assertRaises(ValueError) as failure:
                write_storage(self.path, self.report)
        self.assertNotIn(str(self.path), str(failure.exception))
        self.assertEqual(self.path.read_bytes(), b"previous")
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])
        self.export()
