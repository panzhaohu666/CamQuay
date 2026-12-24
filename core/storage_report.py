"""Printable recording estimate. Only export the reviewed totals and group assumptions."""

from pathlib import Path
from tempfile import NamedTemporaryFile

from openpyxl import Workbook
from openpyxl.styles import Alignment

from .acceptance_report import _layout, _put, _table

INTEGER = "#,##0"
CAPACITY = "#,##0.00########"
NUMBER = Alignment(horizontal="right", vertical="center", indent=1, shrink_to_fit=True)
HEADER = Alignment(horizontal="center", vertical="center", wrap_text=True)


def _overview(sheet, report, source):
    sheet.title = "容量概览"
    _layout(sheet, [22, 29, 22, 29], source, summary=True)

    def band(row, title):
        sheet.merge_cells(start_row=row, end_row=row, start_column=1, end_column=4)
        _put(
            sheet,
            row,
            1,
            title,
            "17374D" if row == 1 else "15766D",
            "FFFFFF",
            True,
            16 if row == 1 else 11,
        )
        sheet.row_dimensions[row].height = 44 if row == 1 else 28

    def note(row, label, text, *, warning=False):
        sheet.merge_cells(start_row=row, end_row=row, start_column=2, end_column=4)
        _put(sheet, row, 1, label, "F9E6C2" if warning else "DCEBF0", "17374D", True)
        _put(
            sheet,
            row,
            2,
            text,
            "FFF6E8" if warning else "F2F7F9",
            "814D12" if warning else "233C50",
        )
        sheet.row_dimensions[row].height = 50

    def pair(row, left, right):
        highlight = row == 6
        sheet.row_dimensions[row].height = 44 if highlight else 32
        for col, (label, value, fmt) in ((1, left), (3, right)):
            _put(sheet, row, col, label, "DCEBF0", "17374D", True)
            _put(
                sheet,
                row,
                col + 1,
                value,
                "E4F6F2" if highlight else "F2F7F9",
                "09685F" if highlight else "233C50",
                bool(fmt),
                14 if highlight else 10,
            )
            if fmt:
                cell = sheet.cell(row, col + 1)
                cell.number_format = fmt
                cell.alignment = NUMBER

    band(1, "CamQuay 镜港     /     录像存储容量估算")
    note(2, "项目名称", report["projectName"])
    pair(
        3,
        ("数据来源", source, None),
        ("估算范围", "全项目" if report["whole"] else "部分设备", None),
    )
    pair(
        4,
        ("生成时间", report["generated"], None),
        ("分组数", len(report["groups"]), INTEGER),
    )

    band(5, "01    容量及盘数")
    pair(
        6,
        ("所需容量（TB）", report["requiredTB"], CAPACITY),
        ("标称盘数（块）", report["disks"], INTEGER),
    )
    pair(
        7,
        ("每日写入量（GB）", report["dailyGB"], CAPACITY),
        ("原始容量（TB）", report["rawTB"], CAPACITY),
    )
    pair(
        8,
        ("设备数量（台）", report["count"], INTEGER),
        ("录像总路数", report["streams"], INTEGER),
    )

    band(9, "02    留存与硬盘")
    pair(
        10,
        ("留存天数", report["days"], INTEGER),
        ("加算余量", report["margin"] / 100, "0%"),
    )
    pair(
        11,
        ("单盘标称（TB）", report["diskTB"], INTEGER),
        ("标称总量（TB）", report["disks"] * report["diskTB"], INTEGER),
    )

    band(12, "03    计算口径")
    note(
        13,
        "每日写入量",
        "每组路数 = 设备数 × 每台通道数。下式按组计算后相加。\n"
        "每日 GB = 路数 × 单路 kbps × 每日录像小时数 × 3,600 ÷ 8 ÷ 1,000,000。",
    )
    note(
        14,
        "留存与余量",
        "原始容量（TB）= 每日写入量（GB）× 留存天数 ÷ 1,000。\n"
        "所需容量 = 原始容量 ×（1 + 加算余量）。",
    )
    note(
        15,
        "标称盘数",
        "所需容量除以单盘标称容量，向上取整。各项使用十进制单位。\n"
        "1 kbps = 1,000 bit/s，1 GB = 10⁹ 字节，1 TB = 10¹² 字节。",
    )
    note(
        16,
        "参数来源",
        "按所选设备与填写的参数估算，未实测码率。分组名空白表示未分组。\n"
        "参数详见「分组明细」。如需调整，请在镜港重新估算。",
    )
    note(
        17,
        "现场核对",
        "RAID 冗余、热备盘、文件系统和录像索引等损耗需另算。\n"
        "请核对码率波动、实际可用容量和设备盘位。",
        warning=True,
    )


def _details(sheet, report, source):
    headers = [
        "分组",
        "设备数\n（台）",
        "每台\n通道数",
        "单路平均码率\n（kbps）",
        "每日录像\n（小时）",
        "录像路数",
        "每日写入量\n（GB）",
        "原始容量\n（TB）",
    ]
    keys = (
        "group",
        "count",
        "channels",
        "kbps",
        "hours",
        "streams",
        "dailyGB",
        "rawTB",
    )
    records = (tuple(group[key] for key in keys) for group in report["groups"])
    _table(sheet, headers, [28, 13, 13, 18, 15, 15, 22, 22], records, source, (7, 8))
    sheet.freeze_panes = "B2"
    sheet.row_dimensions[1].height = 44
    for cell in sheet[1]:
        cell.alignment = HEADER
    for row in sheet.iter_rows(min_row=2, min_col=2):
        for cell in row:
            cell.alignment = NUMBER
            cell.number_format = CAPACITY if cell.column >= 7 else INTEGER


def write_storage(path, report):
    """Save alongside the destination, then atomically replace the confirmed path."""
    path = Path(path)
    if path.suffix.lower() != ".xlsx":
        raise ValueError("容量报告请选择 .xlsx 文件")
    source = "演示数据" if report["demo"] else "正式项目"
    book = Workbook()
    book.properties.creator = "CamQuay"
    temp = None
    try:
        _overview(book.active, report, source)
        _details(book.create_sheet("分组明细"), report, source)
        with NamedTemporaryFile(dir=path.parent, delete=False) as target:
            temp = Path(target.name)
            book.save(target)
        temp.replace(path)
    except OSError as exc:
        raise ValueError(
            "导出失败，请关闭占用文件的程序，并检查目录权限与可用空间"
        ) from exc
    finally:
        book.close()
        if temp:
            temp.unlink(missing_ok=True)
