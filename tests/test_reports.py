import csv
import tempfile
import unittest
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from openpyxl import Workbook, load_workbook

from core.reports import read_rows, write_rows


DEVICE = dict(name="主楼,东门", ip="192.0.2.18", group="一层", port=443, https=True,
              model="CQ01", serial="001234567890123456", firmware="v2.0")


class ReportsTest(unittest.TestCase):
    def file(self, ext):
        with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as f:
            path = Path(f.name)
        self.addCleanup(path.unlink, missing_ok=True)
        return path

    def test_exports_are_importable_not_trusted_results(self):
        for ext in (".xlsx", ".csv"):
            with self.subTest(ext=ext):
                path = self.file(ext)
                write_rows(path, [dict(DEVICE, id=7, status="online", checked="2026-12-24")],
                           "项目一", demo=True)
                self.assertTrue(path.stat().st_size)
                self.assertEqual(read_rows(path), [DEVICE])
                if ext == ".xlsx":
                    book = load_workbook(path)
                    names, values = list(book.worksheets[0].values)
                    self.assertIn("演示", dict(zip(names, values))["数据来源"])
                    self.assertEqual(dict(zip(names, values))["检查状态"], "在线")
                    self.assertIn("项目一", [v for row in book.worksheets[1].values for v in row])
                    book.close()
                else:
                    with path.open(encoding="utf-8-sig", newline="") as f:
                        row = next(csv.DictReader(f))
                    self.assertIn("演示", row["数据来源"])
                    self.assertEqual(row["检查状态"], "在线")

    def test_empty_template_and_manual_entry(self):
        path = self.file(".xlsx")
        write_rows(path, [], "默认项目")
        self.assertTrue(path.stat().st_size)
        with self.assertRaisesRegex(ValueError, "没有"):
            read_rows(path)
        book = load_workbook(path)
        book.active.append(["摄像机", "192.0.2.7"])
        book.save(path)
        book.close()
        row = read_rows(path)[0]
        self.assertEqual((row["name"], row["ip"], row["port"], row["https"]),
                         ("摄像机", "192.0.2.7", 80, False))

    def test_gb18030_with_columns_reordered(self):
        path = self.file(".csv")
        path.write_bytes("IP 地址,设备名称,HTTPS\n192.0.2.2,南门,是\n".encode("gb18030"))
        self.assertEqual([r["name"] for r in read_rows(path) if r["https"]], ["南门"])

    def test_no_partial_import_on_invalid_row(self):
        path = self.file(".csv")
        for bad in (" ,192.0.2.4,80,否", "a,,,是", "a,192.0.2.4,80,？", "a,192.0.2.4,65536,否",
                    "a,192.0.2.4,1.5,否", "=1+1,192.0.2.4,80,否", "a,192.0.2.4,80,否,额外"):
            with self.subTest(bad=bad):
                path.write_text(f"设备名称,IP地址,端口,HTTPS\n北,192.0.2.1,80,否\n{bad}",
                                encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "3"):
                    read_rows(path)

    def test_unknown_or_duplicate_columns_rejected(self):
        path = self.file(".csv")
        for header in ("设备名称,IP地址,密码", "设备名称,IP地址,IP地址", "设备名称,型号,分组"):
            with self.subTest(header=header):
                path.write_text(header + "\n南门,192.0.2.2,敏感信息", encoding="utf-8")
                with self.assertRaises(ValueError) as ctx:
                    read_rows(path)
                self.assertNotIn("敏感信息", str(ctx.exception))

    def test_formula_cell_in_any_column_is_rejected(self):
        path = self.file(".xlsx")
        book = Workbook()
        book.active.append(["设备名称", "IP地址", "检查详情"])
        book.active.append(["南门", "192.0.2.3", "=A2"])
        book.save(path)
        book.close()
        with self.assertRaisesRegex(ValueError, "公式"):
            read_rows(path)

    def test_spreadsheet_output_cannot_become_a_formula(self):
        dangerous = dict(DEVICE, group="+001", name="=1+1", serial="'-1", detail="\t@CMD")
        for ext in (".csv", ".xlsx"):
            with self.subTest(ext=ext):
                path = self.file(ext)
                write_rows(path, [dangerous], "=1+1")
                self.assertTrue(path.stat().st_size)
                if ext == ".csv":
                    with path.open(encoding="utf-8-sig", newline="") as f:
                        for value in next(csv.DictReader(f)).values():
                            self.assertFalse(value.lstrip().startswith(("=", "+", "-", "@")))
                else:
                    book = load_workbook(path)
                    for sheet in book:
                        self.assertFalse(any(cell.data_type == "f" for row in sheet for cell in row))
                    book.close()
                imported = read_rows(path)[0]
                for key in ("name", "serial", "group"):
                    self.assertEqual(imported[key], dangerous[key])

    def test_oversized_and_invalid_files(self):
        for ext, content in ((".xlsx", b"not a zip"), (".csv", b"a" * (8 * 1024 * 1024 + 1)),
                             (".csv", b"name,ip\n" + b"camera,192.0.2.1\n" * 1001),
                             (".txt", b"name,ip\ncamera,192.0.2.1\n")):
            path = self.file(ext)
            path.write_bytes(content)
            with self.assertRaises(ValueError):
                read_rows(path)

    def test_zip_expansion_limit(self):
        path = self.file(".xlsx")
        with ZipFile(path, "w", ZIP_DEFLATED) as archive:
            archive.writestr("xl/sharedStrings.xml", b"0" * (17 * 1024 * 1024))
        with self.assertRaisesRegex(ValueError, "展开|解压"):
            read_rows(path)

    def test_exactly_one_thousand_rows_and_status_summary(self):
        path = self.file(".xlsx")
        rows = [dict(DEVICE, ip=f"192.0.{i // 250}.{i % 250 + 1}",
                     status="offline" if i < 9 else "online") for i in range(1000)]
        write_rows(path, rows, "示例项目")
        self.assertEqual(len(read_rows(path)), 1000)
        book = load_workbook(path, read_only=True)
        try:
            totals = dict(book.worksheets[1].values)
            self.assertEqual((totals["在线"], totals["离线"], totals["异常"]), (991, 9, 0))
        finally:
            book.close()

    def test_unexpectedly_wide_table_is_rejected_early(self):
        path = self.file(".xlsx")
        book = Workbook()
        book.active.append(["设备名称", "IP地址"])
        book.active.append(["南门", "192.0.2.3"])
        book.active["XFD2"] = "多余列"
        book.active["A3"] = "=1+1"
        book.save(path)
        book.close()
        with self.assertRaisesRegex(ValueError, "2"):
            read_rows(path)

    def test_export_error_does_not_replace_existing_file(self):
        for ext in (".xlsx", ".csv"):
            path = self.file(ext)
            path.write_bytes(b"previous contents")
            with self.assertRaises(ValueError):
                write_rows(path, [DEVICE, dict(DEVICE, name="bad\x00name")], "演示")
            self.assertEqual(path.read_bytes(), b"previous contents")
