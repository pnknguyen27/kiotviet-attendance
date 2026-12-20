import re
from calendar import monthrange
from datetime import date, datetime, time
from typing import NamedTuple

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill

DETAIL = "Bảng chi tiết chấm công"
FIELDS = ("tên nhân viên", "ngày", "giờ vào", "giờ ra")


class Shift(NamedTuple):
    day: date
    name: str
    start: time | None
    end: time | None

    @property
    def hours(self):
        if self.start is None or self.end is None:
            return None
        delta = datetime.combine(self.day, self.end) - datetime.combine(self.day, self.start)
        halves, remainder = divmod(delta.seconds, 1800)
        return (halves + (remainder >= 1200)) / 2


def punch(value):
    if isinstance(value, datetime):
        return value.time()
    if isinstance(value, time):
        return value
    if isinstance(value, (int, float)) and 0 <= value < 1:
        minutes = round(value * 1440) % 1440
        return time(*divmod(minutes, 60))
    value = str(value or "").strip()
    if value in ("", "-", "--:--", "--"):
        return None
    return datetime.strptime(value, "%H:%M:%S" if value.count(":") == 2 else "%H:%M").time()


def parse(path, period, branch=None):
    # KiotViet stores duplicate values under merged cells, including subtotal names.
    book = load_workbook(path, data_only=True)
    try:
        rows = book[DETAIL].values
        result = []
        for index, row in enumerate(rows):
            if index > 50:
                raise ValueError("header")
            if index == 0 and branch:
                title = str(row[0])
                last = period.replace(day=monthrange(period.year, period.month)[1])
                match = re.search(r"Chi nhánh:\s*([^\r\n]+)", title)
                if not match or match[1].strip() != branch or any(
                    d.strftime("%d/%m/%Y") not in title for d in (period, last)
                ):
                    raise ValueError("export scope")
            labels = [" ".join(str(v).casefold().split()) for v in row]
            if all(k in labels for k in FIELDS):
                cols = [labels.index(k) for k in FIELDS]
                break
        else:
            raise ValueError("header")

        name = day = None
        for row in rows:
            if not row:
                continue
            employee, raw, start, end = (row[i] if i < len(row) else None for i in cols)
            if str(raw).strip().casefold() == "ngày" and str(employee).strip().casefold() == FIELDS[0]:
                name = day = None
                continue
            if employee:
                if str(employee).strip() != name:
                    day = None
                name = str(employee).strip()
            if raw:
                day = raw.date() if isinstance(raw, datetime) else raw
                if not isinstance(day, date):
                    day = datetime.strptime(str(raw).strip(), "%d/%m/%Y").date()
            start, end = punch(start), punch(end)
            if start is None and end is None:
                continue
            if not name or not day or day.replace(day=1) != period:
                raise ValueError("shift identity or month")
            result.append(Shift(day, name, start, end))
        return sorted(result, key=lambda s: (s.day, s.start or time.max, s.name))
    finally:
        book.close()


def report(groups, period, output, *, day=None, date_range=None):
    if day is not None and day.replace(day=1) != period:
        raise ValueError("Report day must belong to the selected month")
    if date_range is not None:
        start, end = date_range
        if day is not None or start > end:
            raise ValueError("Invalid report range")
        label = f"NGÀY {start:%d/%m/%Y}" if start == end else f"{start:%d/%m/%Y} - {end:%d/%m/%Y}"
    else:
        label = f"NGÀY {day:%d/%m/%Y}" if day else f"THÁNG {period:%m/%Y}"
    book = Workbook()
    book.remove(book.active)
    summary = []
    for branch, shifts in groups.items():
        if day is not None:
            shifts = [shift for shift in shifts if shift.day == day]
        if date_range is not None:
            shifts = [shift for shift in shifts if start <= shift.day <= end]
        base = re.sub(r"[:\\/?*\[\]]", "-", branch).strip("' ") or "CN"
        title = base[:31]
        n = 1
        while title.casefold() in {s.casefold() for s in book.sheetnames} | {"history"}:
            n += 1
            title = base[:30-len(str(n))] + "-" + str(n)
        sheet = book.create_sheet(title)
        sheet.sheet_view.showGridLines = False
        sheet.freeze_panes = "D5"
        sheet.print_title_rows = "1:4"
        for key, width in zip("ABCDEFG", (8, 16, 34, 14, 14, 16, 24)):
            sheet.column_dimensions[key].width = width
        total = sum(s.hours or 0 for s in shifts)
        missing = sum(s.hours is None for s in shifts)
        stats = f"{len(shifts)} ca • {total:g} giờ • {missing} ca thiếu giờ vào/ra"
        summary.append(f"{branch}: {stats}")
        for i, text in enumerate((f"BẢNG CHẤM CÔNG NHÂN VIÊN - {label}",
                                  f"Cửa hàng: {branch}", stats), 1):
            sheet.merge_cells(start_row=i, end_row=i, start_column=1, end_column=7)
            sheet.cell(i, 1, text)
        sheet.append(["STT", "Ngày", "Tên nhân viên", "Giờ vào", "Giờ ra", "Số giờ làm", "Ghi chú"])
        for i, s in enumerate(shifts, 1):
            note = "Thiếu giờ vào" if s.start is None else "Thiếu giờ ra" if s.end is None else ""
            sheet.append([i, *s, s.hours, note])
            sheet.cell(i+4, 3).data_type = "s"
        for i, row in enumerate(sheet.rows, 1):
            sheet.row_dimensions[i].height = 30 if i == 1 else 21
            color = "F8C8DC" if i == 4 else "FFE7BD" if i > 4 and row[-1].value else (
                "F6F7FA" if i > 4 and i % 2 == 0 else "FFFFFF")
            for j, c in enumerate(row):
                c.font = Font(name="SimSun", size=16 if i == 1 else 11, bold=i <= 4)
                c.fill = PatternFill("solid", fgColor=color)
                c.alignment = Alignment(horizontal="left" if i > 4 and j == 2 else "center", vertical="center")
                if i > 4:
                    c.number_format = ("0", "dd/mm/yyyy", "@", "hh:mm", "hh:mm", "0.0", "@")[j]
        sheet.auto_filter.ref = f"A4:G{sheet.max_row}"
    output.parent.mkdir(exist_ok=True, parents=True)
    temp = output.with_suffix(".tmp.xlsx")
    book.save(temp)
    temp.replace(output)
    return "\n".join(summary)
