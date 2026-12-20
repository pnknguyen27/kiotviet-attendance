import unittest
from unittest.mock import patch
from datetime import date, time
from pathlib import Path
from tempfile import TemporaryDirectory

from openpyxl import Workbook, load_workbook

from config import period
from excel_processor import DETAIL, Shift, parse, report

MONTH = date(2026, 12, 1)


class Attendance(unittest.TestCase):
    def test_report_period(self):
        today = date(2027, 1, 1)
        with patch.dict("os.environ", {}, clear=True):
            self.assertEqual(period(today), (today, today))
        with patch.dict("os.environ", {"REPORT_MODE": "previous_month"}, clear=True):
            self.assertEqual(period(today), (MONTH, None))
        with patch.dict("os.environ", {"REPORT_MODE": "daily", "DAY": "20", "MONTH": "12", "YEAR": "2026"}, clear=True):
            self.assertEqual(period(today), (MONTH, date(2026, 12, 20)))
        with patch.dict("os.environ", {"REPORT_MODE": "monthly", "MONTH": "2", "YEAR": "2024"}, clear=True):
            self.assertEqual(period(today), (date(2024, 2, 1), None))
        with patch.dict("os.environ", {"DAY": "31", "MONTH": "2"}, clear=True):
            with self.assertRaises(ValueError):
                period(today)

    def test_daily_report_filters_every_branch(self):
        day = date(2026, 12, 20)
        groups = {
            "A": [Shift(MONTH, "Mai", time(8), time(16)),
                  Shift(day, "Mai", time(8), time(12)),
                  Shift(day, "An", None, time(12))],
            "B": [Shift(MONTH, "An", time(8), time(16))]
        }
        with TemporaryDirectory() as folder:
            path = Path(folder) / "test.xlsx"
            summary = report(groups, MONTH, path, day=day)
            self.assertIn("A: 2 ca • 4 giờ • 1 ca", summary)
            self.assertIn("B: 0 ca • 0 giờ • 0 ca", summary)
            book = load_workbook(path)
            self.assertEqual(book.sheetnames, ["A", "B"])
            self.assertIn("NGÀY 20/12/2026", book["A"]["A1"].value)
            self.assertEqual(book["A"].max_row, 6)
            self.assertEqual(book["B"].max_row, 4)
            self.assertEqual(book["A"]["B5"].value.date(), day)
            book.close()

    def test_custom_report_across_months(self):
        start = date(2026, 11, 30)
        end = date(2026, 12, 1)
        groups = {"A": [
            Shift(date(2026, 11, 29), "Mai", time(8), time(16)),
            Shift(start, "Mai", time(8), time(12)),
            Shift(end, "Mai", time(8), time(12)),
            Shift(date(2026, 12, 2), "Mai", time(8), time(16)),
        ]}
        with TemporaryDirectory() as folder:
            path = Path(folder) / "range.xlsx"
            summary = report(groups, start.replace(day=1), path, date_range=(start, end))
            self.assertIn("2 ca • 8 giờ", summary)
            book = load_workbook(path)
            self.assertIn("30/11/2026 - 01/12/2026", book.active["A1"].value)
            self.assertEqual(book.active.max_row, 6)
            book.close()

    def test_report(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "test.xlsx"
            w = Workbook()
            w.active.append(["X", "CV"])
            w.save(path)
            with self.assertRaises(KeyError):
                parse(path, MONTH)
            s = w.create_sheet(DETAIL)
            s.append(["01/12/2026 - 31/12/2026 Chi nhánh: A"])
            s.append(["Tên Nhân viên", "Ngày", "Giờ vào", "Giờ ra"])
            s.append(["Mai", "01/12/2026", "--:--", "--:--"])
            s.append([None, None, "22:00", "02:20"])
            s.append([None, None, 0, None])
            s.append(["Tên Nhân viên", "Ngày", "Giờ vào", "Giờ ra"])
            s.append(["=ABC", MONTH, None, time(15)])
            s["A7"].data_type = "s"
            s.append([None, None, time(8), time(12, 19)])
            w.save(path)
            with self.assertRaises(ValueError):
                parse(path, MONTH, "B")
            rows = parse(path, MONTH, "A")
            self.assertEqual([r.hours for r in rows], [None, 4, 4.5, None])
            self.assertEqual(rows[2].name, "Mai")
            summary = report({"A/B": rows, "A:B": []}, MONTH, path)
            self.assertIn("8.5 giờ • 2 ca", summary)
            out = load_workbook(path)
            self.assertEqual(out.sheetnames, ["A-B", "A-B-2"])
            self.assertEqual(out.active["C6"].data_type, "s")
            self.assertEqual(out.active["G5"].value, "Thiếu giờ ra")
            out.close()
