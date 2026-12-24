"""Import editable columns only. Export reports through a same-directory temporary file."""

import csv
import re
import zlib
from collections import Counter
from datetime import datetime
from functools import lru_cache
from io import BytesIO, StringIO
from pathlib import Path
from tempfile import NamedTemporaryFile
from xml.etree.ElementTree import ParseError
from zipfile import ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipFile

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils.exceptions import InvalidFileException

from .store import normalize


FIELDS = {
    "name": "设备名称", "ip": "IP地址", "group": "分组", "port": "端口", "https": "HTTPS",
    "model": "型号", "serial": "序列号", "firmware": "固件版本", "status": "检查状态",
    "detail": "检查详情", "checked": "检查时间", "project": "项目名称", "source": "数据来源",
}
EDITABLE = tuple(FIELDS)[:8]
HEADERS = {title.lower(): field for field, title in FIELDS.items()}
HEADERS.update({key: key for key in FIELDS})
HEADERS.update({"名称": "name", "设备型号": "model", "设备分组": "group"})
STATES = {"online": "在线", "offline": "离线", "error": "异常", "unknown": "未检查"}
ACCENTS = {"在线": "09765A", "离线": "B84636", "异常": "985500", "未检查": "52687B"}
FORMULA_PREFIX = ("=", "+", "-", "@", "＝", "＋", "－", "＠")
MAX_BYTES = 8 * 1024 * 1024
MAX_ROWS = 1000


class _TableError(ValueError):
    """Validation errors whose localized explanations can be shown to users."""


def _check_size(index, row):
    if index > MAX_ROWS + 1:
        raise _TableError(f"一次最多导入 {MAX_ROWS} 行，请分批导入")
    if len(row) > len(FIELDS):
        raise _TableError(f"第 {index} 行包含多余列，请使用标准模板")


def _csv_table(data):
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = data.decode("gb18030")
        except UnicodeDecodeError as exc:
            raise ValueError("CSV 请使用 UTF-8 或 GB18030 编码") from exc
    table = []
    try:
        for row in csv.reader(StringIO(text, newline=""), strict=True):
            _check_size(len(table) + 1, row)
            values = []
            for value in row:
                if value.lstrip().startswith(FORMULA_PREFIX):
                    raise ValueError(f"第 {len(table) + 1} 行含疑似公式，请以纯文本保存")
                # Remove exactly the escape added by _csv_safe.
                if value.startswith("'") and value[1:].lstrip().startswith((*FORMULA_PREFIX, "'")):
                    value = value[1:]
                values.append(value)
            table.append(values)
    except csv.Error as exc:
        raise ValueError("CSV 字段过长或格式错误，请检查引号和逗号") from exc
    return table


def _xlsx_table(data):
    try:
        with ZipFile(BytesIO(data)) as archive:
            parts = archive.infolist()
            if len(parts) > 256 or sum(p.file_size for p in parts) > 2 * MAX_BYTES:
                raise _TableError("工作簿展开后超过 16 MiB 或内部文件过多")
            if any(p.flag_bits & 1 or p.compress_type not in (ZIP_STORED, ZIP_DEFLATED)
                   for p in parts):
                raise _TableError("不支持加密或特殊压缩的工作簿")
        book = load_workbook(BytesIO(data), read_only=True, data_only=False, keep_links=False)
        try:
            sheet = book.worksheets[0]
            # Do not trust a stale or deliberately understated worksheet dimension.
            sheet.reset_dimensions()
            table = []
            for row in sheet.iter_rows():
                _check_size(len(table) + 1, row)
                if any(cell.data_type == "f" for cell in row):
                    raise _TableError(f"第 {len(table) + 1} 行含公式，请先粘贴为值")
                if any(cell.data_type == "e" for cell in row):
                    raise _TableError(f"第 {len(table) + 1} 行有错误单元格")
                values = [cell.value for cell in row]
                while values and values[-1] is None:
                    values.pop()
                table.append(values)
            return table
        finally:
            book.close()
    except _TableError:
        raise
    except (BadZipFile, InvalidFileException, OSError, EOFError, LookupError, TypeError,
            ValueError, SyntaxError, ParseError, AttributeError, OverflowError, zlib.error) as exc:
        raise ValueError("无法读取 Excel 文件，请确认文件完好且未加密") from exc


def _format(path):
    ext = path.suffix.lower()
    if ext not in (".csv", ".xlsx"):
        raise ValueError("请选择 .xlsx 或 .csv 文件")
    return ext


def read_rows(path, *, baseline=None):
    """Return valid device records, never IDs or verification results from another project."""
    path = Path(path)
    ext = _format(path)
    try:
        with path.open("rb") as f:
            data = f.read(MAX_BYTES + 1)
    except OSError as exc:
        raise ValueError("无法打开导入文件，请检查路径、权限及文件占用") from exc
    if len(data) > MAX_BYTES:
        raise ValueError("文件超过 8 MiB，请分批导入")
    table = _csv_table(data) if ext == ".csv" else _xlsx_table(data)
    header = [HEADERS.get(str(v).strip().lower().replace(" ", "")) for v in table[0]] if table else []
    if not {"name", "ip"}.issubset(header):
        raise ValueError("首行必须包含“设备名称”和“IP地址”")
    if None in header or len(set(header)) != len(header):
        raise ValueError("表头包含未知列或重复列，请按模板填写，不要添加密码列")
    if baseline is not None:
        project, demo = baseline
        source = "演示数据" if demo else "项目台账"
        if not set(EDITABLE).issubset(header):
            raise ValueError("请选择包含全部 8 个台账字段的标准 Excel 或 CSV 基准文件")
        if ("project" in header) != ("source" in header):
            raise ValueError("基准文件中的项目名称与数据来源须同时提供")
    addresses = set()
    rows = []
    for index, values in enumerate(table[1:], 2):
        if all(value is None or value == "" for value in values):
            continue
        if len(values) > len(header):
            raise ValueError(f"第 {index} 行数据超出表头范围")
        record = dict(zip(header, values))
        fields = {k: v for k, v in record.items() if k in EDITABLE}
        try:
            if baseline is not None:
                if "project" in header and (record.get("project") != project or record.get("source") != source):
                    raise ValueError("基准文件与当前项目或运行模式不符")
                if any(fields.get(k) in ("", None) for k in ("port", "https")):
                    raise ValueError("基准台账须明确填写端口和 HTTPS")
            row = normalize(fields)
            if baseline is not None:
                if row["ip"] in addresses:
                    raise ValueError("基准台账中 IP 地址重复")
                addresses.add(row["ip"])
            rows.append(row)
        except ValueError as exc:
            raise ValueError(f"第 {index} 行，{exc}") from exc
    if not rows:
        raise ValueError("没有可导入的设备，请在表头下方填写数据")
    return rows


def _csv_safe(value):
    if isinstance(value, str) and value.lstrip().startswith((*FORMULA_PREFIX, "'")):
        return "'" + value
    return value


@lru_cache(maxsize=32)
def _cell_style(fill, color, bold, size, wrap):
    return (
        Font(name="Microsoft YaHei", size=size, color=color, bold=bold),
        PatternFill("solid", fgColor=fill),
        Alignment(vertical="center", indent=1, horizontal="left", wrap_text=wrap),
    )


def _style(cell, fill, color="233C50", bold=False, size=10, wrap=False):
    cell.font, cell.fill, cell.alignment = _cell_style(fill, color, bold, size, wrap)
    if isinstance(cell.value, str):
        # A literal starting with '=' must not be interpreted as an Excel formula.
        cell.data_type = "s"


def _workbook(headers, values, project, source):
    book = Workbook()
    book.properties.creator = "CamQuay"
    sheet = book.active
    sheet.title = "设备清单"
    sheet.sheet_view.showGridLines = False
    sheet.freeze_panes = "C2"
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.page_setup.orientation = "landscape"
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 0
    sheet.print_title_rows = "1:1"
    sheet.append(headers)
    for cell, width in zip(sheet[1], [28, 20, 20, 11, 12, 25, 30, 24, 15, 55, 25, 27, 19]):
        sheet.column_dimensions[cell.column_letter].width = width
        _style(cell, "17374D", "FFFFFF", True, 11)
    sheet.column_dimensions["G"].number_format = "@"
    sheet.row_dimensions[1].height = 32
    for index, row in enumerate(values, 2):
        sheet.row_dimensions[index].height = 32
        for column, value in enumerate(row, 1):
            cell = sheet.cell(index, column, value)
            is_status = column == 9
            color = ACCENTS[cell.value] if is_status else "233C50"
            _style(cell, "EFF6F8" if index % 2 == 0 else "FFFFFF", color, is_status, wrap=True)
    sheet.auto_filter.ref = sheet.dimensions

    if values:
        summary = book.create_sheet("交付汇总")
        summary.sheet_view.showGridLines = False
        summary.column_dimensions["A"].width = 22
        summary.column_dimensions["B"].width = 58
        counts = Counter(row[8] for row in values)
        entries = [
            ("CamQuay", "设备交付报告"), ("项目名称", project), ("数据来源", source),
            ("导出时间", datetime.now().strftime("%Y-%m-%d %H:%M:%S")), ("设备总数", len(values)),
            *((state, counts[state]) for state in STATES.values()),
            ("检查范围", "仅记录最近一次检查结果，设备当前状态以现场核实为准。"),
        ]
        for index, (key, value) in enumerate(entries, 1):
            summary.row_dimensions[index].height = 39 if index == 1 else 32
            _style(summary.cell(index, 1, key), "17374D", "FFFFFF", True, 12 if index == 1 else 10)
            _style(summary.cell(index, 2, value), "15766D" if index == 1 else "EFF6F8",
                   "FFFFFF" if index == 1 else ACCENTS.get(key, "233C50"),
                   True, 13 if index == 1 else 10, wrap=True)
    return book


def write_rows(path, rows, project, demo=False):
    """An empty sequence produces an import template. Existing files survive write errors."""
    path = Path(path)
    ext = _format(path)
    source = "演示数据" if demo else "项目台账"
    values = []
    for row in rows:
        fields = dict(row, https="是" if row.get("https") else "否", port=row.get("port", 80),
                      status=STATES[row.get("status", "unknown")], project=project, source=source)
        record = [fields.get(field, "") for field in FIELDS]
        if any(isinstance(v, str) and (len(v) > 32767 or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", v))
               for v in record):
            raise ValueError("文本包含不支持的控制字符或过长，无法导出")
        values.append(record)
    headers = [FIELDS[k] for k in (FIELDS if values else EDITABLE)]
    temp = None
    try:
        with NamedTemporaryFile(dir=path.parent, delete=False) as f:
            temp = Path(f.name)
        if ext == ".csv":
            with temp.open("w", encoding="utf-8-sig", newline="") as f:
                writer = csv.writer(f, quoting=csv.QUOTE_ALL)
                writer.writerow(headers)
                writer.writerows([_csv_safe(v) for v in row] for row in values)
        else:
            book = _workbook(headers, values, project, source)
            book.save(temp)
            book.close()
        temp.replace(path)
    except OSError as exc:
        raise ValueError("导出失败，请关闭占用文件的程序，并检查目录权限与可用空间") from exc
    finally:
        if temp:
            temp.unlink(missing_ok=True)
