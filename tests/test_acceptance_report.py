import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

from openpyxl import load_workbook

from core.acceptance_report import write_acceptance


DEVICE = dict(id=1, name="北门", ip="192.0.2.1", group="一楼", status="online",
              checked="2026-12-24 08:00:00", model="CQ01", serial="000001234567890123",
              firmware="v2", https=True, port=443, health="ok", reasons=[], advice=[],
              comparison="same")
REPORT = dict(project=1, projectName="交付项目", demo=False, generated="2026-12-24 09:12:34",
              baseline="file", whole=True, rows=[DEVICE], differences=[], missing=[])


def contents(sheet):
    return "\n".join(str(value) for row in sheet.values for value in row if value is not None)


class AcceptanceReportTest(unittest.TestCase):
    def setUp(self):
        directory = Path(tempfile.gettempdir()) / f"camquay-{uuid4().hex}"
        directory.mkdir()
        self.addCleanup(directory.rmdir)
        self.path = directory / "验收.xlsx"
        self.addCleanup(self.remove_export)

    def remove_export(self):
        if self.path.is_dir():
            self.path.rmdir()
        else:
            self.path.unlink(missing_ok=True)

    def export(self, **changes):
        write_acceptance(self.path, dict(REPORT, **changes))
        self.assertTrue(self.path.is_file())
        book = load_workbook(self.path)
        self.addCleanup(book.close)
        self.assertEqual(book.sheetnames, ["验收概览", "健康明细", "配置差异"])
        return book.worksheets

    def test_health_counts_are_independent_of_field_changes_and_unmatched_devices(self):
        rows = [
            DEVICE,
            dict(DEVICE, id=2, name="南门", ip="192.0.2.2", comparison="changed"),
            dict(DEVICE, id=3, name="仓库", ip="192.0.2.3", comparison="unmatched",
                 health="review", status="unknown", checked="", serial="",
                 reasons=["未检查", "缺少序列号"], advice=["补全台账", "重新检查"]),
            dict(DEVICE, id=4, name="出口", ip="192.0.2.4", comparison="ambiguous",
                 health="issue", status="offline", reasons=["设备离线"], advice=["检查供电"]),
        ]
        change = dict(name="南门", ip="192.0.2.2", field="固件版本", before="v1", after="v2")
        summary, details, diff = self.export(
            rows=rows, differences=[change, dict(change, field="分组", before="", after="一楼")],
            missing=[dict(name="旧机", ip="192.0.2.5")])
        values = {key: val for row in summary.values for key, val in zip(row[::2], row[1::2]) if key}
        self.assertEqual((values["设备总数"], values["正常"], values["待复核"], values["异常"]),
                         (4, 2, 1, 1))
        self.assertEqual((values["一致"], values["有差异"], values["差异字段数"]), (1, 1, 2))
        self.assertEqual((values["无匹配"], values["匹配歧义"], values["仅基准"]), (1, 1, 1))
        self.assertEqual(values.get("生成时间"), "2026-12-24 09:12:34")
        for text in ("交付项目", "正式", "全项目", "24 小时", "现场", "签收"):
            self.assertIn(text, contents(summary))
        self.assertEqual(details.max_row, 5)
        self.assertIn("000001234567890123", list(details.values)[1])
        headers, first, *_ = details.values
        self.assertEqual(dict(zip(headers, first))["最近检查时间"], "2026-12-24 08:00:00")
        self.assertIn("离线", list(details.values)[4])
        for text in ("未检查", "缺少序列号", "补全台账", "重新检查"):
            self.assertIn(text, contents(details))
        self.assertEqual(list(diff.values)[1:], [
            ("有差异", "南门", "192.0.2.2", "固件版本", "v1", "v2"),
            ("有差异", "南门", "192.0.2.2", "分组", "（空）", "一楼"),
            ("无匹配", "仓库", "192.0.2.3", None, None, None),
            ("匹配歧义", "出口", "192.0.2.4", None, None, None),
            ("仅基准", "旧机", "192.0.2.5", None, None, None),
        ])
        for sheet in (summary, details, diff):
            self.assertTrue(sheet.sheet_properties.pageSetUpPr.fitToPage)
            self.assertEqual(sheet.page_setup.fitToWidth, 1)
        for sheet in (details, diff):
            self.assertEqual(sheet.auto_filter.ref, sheet.dimensions)
            self.assertTrue(sheet.freeze_panes)
            self.assertTrue(sheet.print_title_rows)

    def test_no_baseline_is_distinct_from_a_completed_comparison(self):
        summary, details, diff = self.export(baseline="none", rows=[dict(DEVICE, comparison="none")])
        for sheet in summary, diff:
            self.assertIn("未加载基准", contents(sheet))
            self.assertNotIn("无差异", contents(sheet))
        self.assertIn("未对比", contents(details))
        summary, _, diff = self.export(baseline="demo", demo=True, whole=False)
        for text in ("演示", "部分设备", "不统计"):
            self.assertIn(text, contents(summary))
        self.assertIn("无差异", contents(diff))

    def test_only_report_fields_written_and_untrusted_values_remain_text(self):
        row = dict(DEVICE, name="=A1", comparison="changed", username="private-user",
                   password="private-pass", detail="private-detail")
        diff = dict(name="=A1", ip=row["ip"], field="设备名称", before="=B2", after="=A1")
        sheets = self.export(projectName="=C3", rows=[row], differences=[diff],
                             baselinePath=r"C:\private-file.xlsx")
        for sheet, literal in zip(sheets, ["=C3", "=A1", "=B2"]):
            self.assertIn(literal, contents(sheet))
            self.assertNotIn("private-", contents(sheet))
            self.assertFalse(any(cell.data_type == "f" for row in sheet for cell in row))

    def test_rejected_formats_and_text_preserve_existing_file(self):
        self.path.write_bytes(b"previous")
        for bad in ("bad\x00name", "x" * 32768):
            with self.assertRaises(ValueError):
                write_acceptance(self.path, dict(REPORT, rows=[dict(DEVICE, name=bad)]))
            self.assertEqual(self.path.read_bytes(), b"previous")
        with self.assertRaisesRegex(ValueError, "xlsx"):
            write_acceptance(self.path.with_suffix(".csv"), REPORT)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_failed_replace_leaves_no_partial_file_or_path_in_message(self):
        self.path.mkdir()
        with self.assertRaises(ValueError) as error:
            write_acceptance(self.path, REPORT)
        self.assertNotIn(str(self.path), str(error.exception))
        self.assertTrue(self.path.is_dir())
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])
