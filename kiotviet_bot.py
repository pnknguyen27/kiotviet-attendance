import os
import re
from calendar import monthrange
from contextlib import suppress
from typing import NamedTuple
from urllib.parse import urlparse

from playwright.sync_api import expect, TimeoutError as PlaywrightTimeout

from config import required
from excel_processor import parse


def capture(page, folder):
    with suppress(Exception):
        page.screenshot(path=str(folder / "failure.png"), timeout=5000,
                        mask=[page.locator("input,textarea,table,[role=grid],[contenteditable]")])
    with suppress(Exception):
        snippet = page.evaluate("""() => {
            const root = document.body.cloneNode(true);
            root.querySelectorAll('script,style,table,svg,textarea,[role=grid]').forEach(e=>e.remove());
            for(const e of root.querySelectorAll('*')){
                for(const a of [...e.attributes]){
                    if(!['id','class','role','type'].includes(a.name)) e.removeAttribute(a.name);
                }
                for(const n of e.childNodes) if(n.nodeType===3) n.textContent='';
            }
            return root.innerHTML.slice(0,12000);
        }""")
        (folder / "page.html.txt").write_text(snippet, encoding="utf8")


class KiotVietCredentials(NamedTuple):
    retailer: str
    username: str
    password: str


def collect(page, period, directory, *, credentials=None, progress=None):
    credentials = credentials or KiotVietCredentials(
        required("KIOTVIET_RETAILER"), required("KIOTVIET_USERNAME"), required("KIOTVIET_PASSWORD")
    )
    retailer = credentials.retailer
    if not re.fullmatch("[a-zA-Z0-9-]+", retailer):
        raise ValueError("retailer")
    page.set_default_timeout(20000)

    def find(key, fallback):
        return page.locator(os.getenv("KV_" + key) or fallback).filter(visible=True).first

    def click(key, label):
        find(key, f'text="{label}"').click()

    page.goto(f"https://{retailer}.kiotviet.vn/man/#/login", wait_until="domcontentloaded")
    user = find("USER", '#UserName')
    user.wait_for()
    url = urlparse(page.url)
    if url.scheme != "https" or not (url.hostname or "").endswith(".kiotviet.vn"):
        raise RuntimeError("login origin")
    user.fill(credentials.username)
    find("PASSWORD", "#Password").fill(credentials.password)
    click("LOGIN", "Quản lý")
    click("STAFF", "Nhân viên")
    click("ATTENDANCE", "Bảng chấm công")

    def open_menu():
        button = find("BRANCH", 'span[aria-owns="cbSelectBranch_listbox"]')
        button.click()
        options = page.locator(os.getenv("KV_OPTIONS") or
                               '#cbSelectBranch-list li[role=option], #cbSelectBranch_listbox li').filter(visible=True)
        options.first.wait_for()
        return options

    options = open_menu()
    names = [v.strip() for v in options.all_inner_texts()
             if v.strip().casefold() not in ("", "tất cả", "tất cả chi nhánh", "tất cả các chi nhánh")]
    if not names or len(set(names)) != len(names):
        raise ValueError("branch list")
    result = {}
    for i, name in enumerate(names):
        if i:
            options = open_menu()
        options.filter(has_text=re.compile(r"^\s*" + re.escape(name) + r"\s*$")).click()
        if not os.getenv("KV_BRANCH"):
            expect(page.locator('span[aria-owns="cbSelectBranch_listbox"] .k-input').filter(visible=True).first).to_have_text(name)
        page.wait_for_timeout(1500)
        print(f"Đang tải chi nhánh {i + 1}/{len(names)}", flush=True)
        if progress:
            progress(i + 1, len(names))
        if os.getenv("KV_MONTH"):
            month = find("MONTH", 'input[type=month]')
            fmt = "%Y-%m" if month.get_attribute("type") == "month" else "%m/%Y"
            month.fill(period.strftime(fmt))
            month.press("Enter")
            if os.getenv("KV_APPLY"):
                page.locator(os.environ["KV_APPLY"]).click()
            expect(month).to_have_value(period.strftime(fmt))
        else:
            picker = page.locator(".ts-header-filter-calendar kv-date-picker").filter(visible=True).first
            picker.wait_for()
            if not re.fullmatch(r"Tháng\s+\d+,\s*\d{4}", picker.inner_text().strip()):
                mode = page.get_by_text(re.compile(r"^Theo (tuần|ngày)$")).filter(visible=True).first
                option = page.get_by_role("option", name="Theo tháng", exact=True).filter(visible=True)
                for attempt in range(3):
                    if not option.first.is_visible():
                        mode.click()
                    try:
                        option.first.click(timeout=4000)
                        break
                    except PlaywrightTimeout:
                        if attempt == 2:
                            raise
            expect(picker).to_have_text(re.compile(r"\s*Tháng\s+\d+,\s*\d{4}\s*"), timeout=15000)
            for _ in range(120):
                match = re.fullmatch(r"Tháng\s+(\d+),\s*(\d{4})", picker.inner_text().strip())
                if not match:
                    raise ValueError("month picker")
                current = int(match[2]) * 12 + int(match[1])
                wanted = period.year * 12 + period.month
                if current == wanted:
                    break
                previous = picker.inner_text()
                page.locator("#prev-btn" if current > wanted else "#next-btn").filter(visible=True).first.click()
                expect(picker).not_to_have_text(previous)
            else:
                raise ValueError("month navigation")
        page.wait_for_timeout(1000)
        for attempt in range(2):
            try:
                if not os.getenv("KV_EXPORT"):
                    find("MORE", 'ts-clocking i[class*="ellipsis"], ts-clocking [class*="ellipsis"]').click()
                with page.expect_download(timeout=120000) as event:
                    click("EXPORT", "Xuất file chi tiết chấm công")
                    if os.getenv("KV_CONFIRM"):
                        page.locator(os.environ["KV_CONFIRM"]).click()
                    else:
                        dialog = page.locator("kendo-window.kv-export-shift").filter(visible=True).first
                        dialog.wait_for()
                        last = period.replace(day=monthrange(period.year, period.month)[1])
                        expect(dialog.get_by_placeholder("Từ ngày")).to_have_value(period.strftime("%d/%m/%Y"), timeout=15000)
                        expect(dialog.get_by_placeholder("Đến ngày")).to_have_value(last.strftime("%d/%m/%Y"), timeout=15000)
                        dialog.get_by_role("button", name="Thực hiện", exact=True).click(no_wait_after=True)
                download = event.value
                break
            except (PlaywrightTimeout, AssertionError):
                if attempt:
                    raise
                print(f"Thử tải lại chi nhánh {i + 1}/{len(names)}", flush=True)
                dialog = page.locator("kendo-window.kv-export-shift").filter(visible=True).first
                if dialog.is_visible():
                    dialog.get_by_role("button", name="Close").click()
                page.wait_for_timeout(2000)
        if not re.fullmatch(r"BangChiTietChamCong_KV.*\.xlsx", download.suggested_filename, re.I):
            raise ValueError("download name")
        path = directory / f"{i}.xlsx"
        download.save_as(path)
        result[name] = parse(path, period, name)
        print(f"Đã tải chi nhánh {i + 1}/{len(names)}", flush=True)
    return result
