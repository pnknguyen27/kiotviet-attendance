import os
from datetime import datetime, timedelta
from typing import NamedTuple
from datetime import date
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

load_dotenv()
OUTPUT = Path("output/BẢNG CHẤM CÔNG CHT.xlsx")


def required(key):
    value = os.getenv(key)
    if not value or not value.strip():
        raise ValueError(key)
    return value


class ReportPeriod(NamedTuple):
    month: date
    day: date | None

    @property
    def label(self):
        return f"ngày {self.day:%d/%m/%Y}" if self.day else f"tháng {self.month:%m/%Y}"


def period(now=None):
    today = now or datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()
    mode = (os.getenv("REPORT_MODE") or "daily").strip().lower()
    if mode == "previous_month":
        return ReportPeriod((today.replace(day=1) - timedelta(days=1)).replace(day=1), None)
    if mode not in ("daily", "monthly"):
        raise ValueError("REPORT_MODE must be daily or monthly")
    year = int(os.getenv("YEAR") or today.year)
    month = int(os.getenv("MONTH") or today.month)
    first = date(year, month, 1)
    if mode == "monthly":
        return ReportPeriod(first, None)
    selected_day = date(year, month, int(os.getenv("DAY") or today.day))
    return ReportPeriod(first, selected_day)
