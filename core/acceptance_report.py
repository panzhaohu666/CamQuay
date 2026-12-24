"""Write a printable acceptance snapshot using only report fields, never raw records."""

import re
from collections import Counter
from pathlib import Path
from tempfile import NamedTemporaryFile

from openpyxl import Workbook
from openpyxl.utils import get_column_letter

from .reports import STATES, _style


HEALTH = {"ok": "正常", "review": "待复核", "issue": "异常"}
COMPARISON = {"none": "未对比", "same": "一致", "changed": "有差异",
              "unmatched": "无匹配", "ambiguous": "匹配歧义"}
BASELINE = {"none": "未加载基准", "file": "导入文件", "demo": "演示基准"}
COLORS = {"正常": "09765A", "待复核": "985500", "异常": "B84636",
          "有差异": "985500", "匹配歧义": "B84636", "一致": "09765A"}
INVALID = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")


def _put(sheet, row, col, value, fill, color="233C50", bold=False, size=10):
    if isinstance(value, str) and (len(value) > 32767 or INVALID.search(value)):
        raise ValueError("文本包含不支持的控制字符或过长，无法导出")
    _style(sheet.cell(row, col, value), fill, color, bold, size, wrap=True)


def _layout(sheet, widths, source, *, summary=False):
    for index, width in enumerate(widths, 1):
        sheet.column_dimensions[get_column_letter(index)].width = width
    sheet.sheet_view.showGridLines = False
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.page_setup.orientation = "portrait" if summary else "landscape"
    sheet.page_setup.paperSize = sheet.PAPERSIZE_A3 if len(widths) > 8 else sheet.PAPERSIZE_A4
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 1 if summary else 0
    sheet.page_margins.left = sheet.page_margins.right = 0.35
    sheet.oddFooter.left.text = f"CamQuay 镜港   /   {source}   /   &A"
    sheet.oddFooter.right.text = "第 &P 页，共 &N 页"


def _overview(sheet, report, source):
    sheet.title = "验收概览"
    _layout(sheet, [19, 31, 19, 31], source, summary=True)
    health = Counter(row["health"] for row in report["rows"])
    comparisons = Counter(row["comparison"] for row in report["rows"])
    whole = report["whole"]
    baseline = report["baseline"]

    def band(title, heading=False):
        row = sheet.max_row + 1 if not heading else 1
        sheet.merge_cells(start_row=row, end_row=row, start_column=1, end_column=4)
        _put(sheet, row, 1, title, "17374D" if heading else "15766D",
             "FFFFFF", True, 16 if heading else 11)
        sheet.row_dimensions[row].height = 44 if heading else 27

    def line(*fields, height=32):
        row = sheet.max_row + 1
        sheet.row_dimensions[row].height = height
        if len(fields) == 2:
            sheet.merge_cells(start_row=row, end_row=row, start_column=2, end_column=4)
        for col in range(1, len(fields), 2):
            label, value = fields[col - 1:col + 1]
            _put(sheet, row, col, label, "DCEBF0", "17374D", True)
            number = isinstance(value, int)
            _put(sheet, row, col + 1, value, "F2F7F9" if value != "" else "FAFBFC",
                 COLORS.get(label, "233C50"), number, 14 if number else 10)

    band("CamQuay 镜港     /     设备验收报告", heading=True)
    line("项目名称", report["projectName"], height=48)
    line("数据来源", source, "检查范围", "全项目" if whole else "部分设备")
    line("生成时间", report["generated"], "对比基准", BASELINE[baseline])
    band("01    设备健康    /    台")
    line("设备总数", len(report["rows"]), "正常", health["ok"])
    line("待复核", health["review"], "异常", health["issue"])
    band("02    配置对比    /    按设备统计，差异字段单列")
    if baseline == "none":
        line("对比结果", "未加载基准，未进行配置对比。")
    else:
        line("一致", comparisons["same"], "有差异", comparisons["changed"])
        line("无匹配", comparisons["unmatched"], "匹配歧义", comparisons["ambiguous"])
        line("仅基准", len(report["missing"]) if whole else "部分设备不统计",
             "差异字段数", len(report["differences"]))
    band("03    检查口径")
    line("健康分类", "最近检查离线或报错，优先计为异常。未检查、记录超过 24 小时、时间异常、"
         "型号或序列号或固件缺失、序列号重复，计为待复核。其余计为正常。", height=66)
    line("使用说明", "配置差异独立统计。报告依据台账和已有检查记录生成，不能代替现场验收。"
         "请逐项核对后人工签收。", height=50)
    band("04    人工签收")
    line("现场结论及备注", "", height=78)
    line("交付人签字", "", "签收人签字", "", height=47)
    line("签收日期", "", height=35)


def _lines(value, width):
    # A full-width Chinese character takes roughly two Excel column units.
    total = 0
    for line in str(value).splitlines():
        units = sum(1 if char.isascii() else 2 for char in line)
        total += 1 + units // (width - 4)
    return total


def _table(sheet, headers, widths, records, source, highlights, empty=""):
    _layout(sheet, widths, source)
    sheet.freeze_panes = "C2"
    sheet.print_title_rows = "1:1"
    sheet.row_dimensions[1].height = 32
    for col, title in enumerate(headers, 1):
        _put(sheet, 1, col, title, "17374D", "FFFFFF", True, 11)
    for index, record in enumerate(records, 2):
        fill = "EFF6F8" if index % 2 == 0 else "FFFFFF"
        lines = 1
        for col, value in enumerate(record, 1):
            bold = col in highlights
            color = COLORS.get(value, "233C50") if bold else "233C50"
            _put(sheet, index, col, value, fill, color, bold)
            lines = max(lines, _lines(value, widths[col - 1]))
        sheet.row_dimensions[index].height = min(409, max(32, 16 * lines + 8))
    sheet.auto_filter.ref = sheet.dimensions
    if sheet.max_row == 1 and empty:
        sheet.merge_cells(start_row=2, end_row=2, start_column=1, end_column=len(headers))
        _put(sheet, 2, 1, empty, "EFF6F8", "52687B", True, 11)
        sheet.row_dimensions[2].height = 42


def _devices(rows):
    for row in rows:
        yield (row["name"], row["ip"], row["group"], HEALTH[row["health"]],
               STATES[row["status"]], row["checked"], COMPARISON[row["comparison"]],
               "\n".join(row["reasons"]), "\n".join(row["advice"]),
               row["model"], row["serial"], row["firmware"],
               "是" if row["https"] else "否", row["port"],
               row.get("brand", "通用 ONVIF"), row.get("brandSource", "未识别"))


def _differences(report):
    if report["baseline"] == "none":
        return
    for change in report["differences"]:
        yield ("有差异", change["name"], change["ip"], change["field"],
               change["before"] or "（空）", change["after"] or "（空）")
    for row in report["rows"]:
        if row["comparison"] in ("unmatched", "ambiguous"):
            yield COMPARISON[row["comparison"]], row["name"], row["ip"]
    if report["whole"]:
        for row in report["missing"]:
            yield "仅基准", row["name"], row["ip"]


def write_acceptance(path, report):
    """Atomically export the reviewed snapshot without repeating checks."""
    path = Path(path)
    if path.suffix.lower() != ".xlsx":
        raise ValueError("验收报告请选择 .xlsx 文件")
    source = "演示数据" if report["demo"] else "正式项目"
    book = Workbook()
    book.properties.creator = "CamQuay"
    temp = None
    try:
        _overview(book.active, report, source)
        _table(book.create_sheet("健康明细"),
               ["设备名称", "IP 地址", "分组", "健康", "检查状态", "最近检查时间", "配置对比",
                "判定依据", "处理建议", "型号", "序列号", "固件版本", "HTTPS", "端口",
                "品牌参考", "识别依据"],
               [19, 19, 14, 12, 14, 23, 14, 28, 30, 17, 23, 17, 12, 10, 16, 15],
               _devices(report["rows"]), source, (4, 7))
        _table(book.create_sheet("配置差异"),
               ["对比结果", "设备名称", "IP 地址", "字段", "基准值", "当前值"],
               [17, 25, 20, 17, 34, 34], _differences(report), source, (1,),
               "未加载基准，未进行配置对比。" if report["baseline"] == "none"
               else "本次对比范围内无差异。")
        with NamedTemporaryFile(dir=path.parent, delete=False) as target:
            temp = Path(target.name)
            book.save(target)
        temp.replace(path)
    except OSError as exc:
        raise ValueError("导出失败，请关闭占用文件的程序，并检查目录权限与可用空间") from exc
    finally:
        book.close()
        if temp:
            temp.unlink(missing_ok=True)
