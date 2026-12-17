#!/usr/bin/env python3
"""
Aero7 Calculator - 1:1 Windows 7 Ultimate calc.exe (Native GTK 4.16 + PyGObject)

Features:
  - Authentic Aero7 4-sided frosted glass chrome (Aero7AppWindow) + Win7 ice-blue body
  - Recessed crystal LCD with expression history, memory 'M' badge, and auto-shrinking readout
  - 3-tier sculpted Win7 glass keycaps with signature golden-amber hover glow
  - Full-precision Decimal + math engine across Standard, Scientific, and Programmer modes
  - Interactive 64-bit binary bit-panel in Programmer mode (Hex/Dec/Oct/Bin, Qword/Dword/Word/Byte)
  - Optional right side panels: Unit Conversion (8 categories, bidirectional) & Date Calculation
  - Live 5-language support (en, zh-CN, zh-TW, ja, ko) synced to Aero7 Glass GSettings
  - Zero external Python dependencies (Python 3 stdlib + GTK 4.16 + PyGObject only)
"""

from __future__ import annotations

import calendar
import datetime
import json
import math
import os
import re
import sys
from decimal import (
    Context,
    Decimal,
    DivisionByZero,
    InvalidOperation,
    Overflow,
    ROUND_HALF_EVEN,
)
from pathlib import Path
from typing import Any, Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gio", "2.0")
gi.require_version("Pango", "1.0")

from gi.repository import Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from common.aero7_window import (  # noqa: E402
    Aero7AboutWindowsDialog,
    Aero7AppWindow,
    Aero7DialogWindow,
    BaseI18n,
    Win32MenuBarController,
    Win32MenuPopover,
    make_color_icon,
    show_about_windows_dialog,
    snap_logical_dimension,
)

APP_ID = "org.aero7.Calculator"
CALC_PREFS_PATH = Path.home() / ".config" / "aero7-calc" / "prefs.json"
VALID_MODES: tuple[str, ...] = ("standard", "scientific", "programmer", "statistics")
VALID_PANELS: tuple[str, ...] = ("none", "unit", "date", "mortgage", "lease", "fuel_mpg", "fuel_l100")
WORKSHEET_PANELS: tuple[str, ...] = ("mortgage", "lease", "fuel_mpg", "fuel_l100")
CALC_CTX = Context(prec=34, rounding=ROUND_HALF_EVEN)
_TRIG_CTX = Context(prec=54, rounding=ROUND_HALF_EVEN)
_SNAP32_CTX = Context(prec=32, rounding=ROUND_HALF_EVEN)
_PI_50 = Decimal("3.1415926535897932384626433832795028841971693993751058")
_HALF_PI_50 = _TRIG_CTX.divide(_PI_50, Decimal(2))
_TWO_PI_50 = _TRIG_CTX.multiply(_PI_50, Decimal(2))
PI_DEC = Decimal("3.141592653589793238462643383279503")
E_DEC = Decimal("2.718281828459045235360287471352662")
MAX_ABS_DEC = Decimal("1e9999")
MIN_POS_DEC = Decimal("1e-9999")

_CALC_ASSET_CACHE: dict[str, Path | None] = {}


def find_calc_asset(filename: str) -> Path | None:
    """Locate optional local BYOA calc.exe PNG asset (`assets/calc-img-*.png`)."""
    if filename in _CALC_ASSET_CACHE:
        return _CALC_ASSET_CACHE[filename]
    here = Path(__file__).resolve()
    candidates = [
        here.parent / "assets" / filename,
        Path.home() / ".local" / "share" / "aero7-apps" / "calc" / "assets" / filename,
    ]
    for up in (2, 3):
        if len(here.parents) > up:
            candidates.append(here.parents[up] / "local-assets" / "ui" / "calc" / filename)
    found: Path | None = None
    for cand in candidates:
        try:
            if cand.is_file():
                found = cand
                break
        except OSError:
            continue
    _CALC_ASSET_CACHE[filename] = found
    return found


def load_calc_assets() -> dict[str, Path | None]:
    """Discover all extracted Windows 7 `calc.exe` PNG sprites when available locally."""
    names = (
        "calc-img-165.png",
        "calc-img-170.png",
        "calc-img-204.png",
        "calc-img-208.png",
        "calc-img-217.png",
        "calc-img-218.png",
        "calc-img-3000.png",
        "calc-img-3015.png",
        "calc-img-3045.png",
    )
    return {name: find_calc_asset(name) for name in names}


# ---------------------------------------------------------------------------
# 5-Language Localization (en, zh-CN, zh-TW, ja, ko)
# ---------------------------------------------------------------------------

STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "app.title": "Calculator",
        "menu.view": "View",
        "menu.edit": "Edit",
        "menu.help": "Help",
        "view.standard": "Standard",
        "view.scientific": "Scientific",
        "view.programmer": "Programmer",
        "view.statistics": "Statistics",
        "view.history": "History",
        "view.digit_grouping": "Digit grouping",
        "view.basic": "Basic",
        "view.unit": "Unit conversion",
        "view.date": "Date calculation",
        "history.empty": "There is no history yet",
        "history.copy": "Copy",
        "history.edit": "Edit",
        "history.clear": "Clear",
        "stat.add": "Add",
        "stat.cad": "CAD",
        "stat.count": "C = {n}",
        "stat.empty": "No data yet",
        "stat.remove": "Remove item",
        "stat.clear_all": "Clear All Data",
        "edit.copy": "Copy",
        "edit.paste": "Paste",
        "edit.clear_history": "Clear History",
        "help.about": "About Aero7 Calculator",
        "sci.deg": "Degrees",
        "sci.rad": "Radians",
        "sci.grad": "Grads",
        "prog.hex": "Hex",
        "prog.dec": "Dec",
        "prog.oct": "Oct",
        "prog.bin": "Bin",
        "prog.qword": "Qword",
        "prog.dword": "Dword",
        "prog.word": "Word",
        "prog.byte": "Byte",
        "err.div_zero": "Cannot divide by zero",
        "err.invalid": "Invalid input",
        "err.overflow": "Overflow",
        "err.undefined": "Result is undefined",
        "unit.header": "Select the type of unit you want to convert",
        "unit.from": "From",
        "unit.to": "To",
        "unit.swap_tip": "Swap From and To units",
        "unit.pull_tip": "Use current calculator value",
        "unit.push_tip": "Copy result to calculator",
        "cat.length": "Length",
        "cat.weight": "Weight / Mass",
        "cat.temperature": "Temperature",
        "cat.area": "Area",
        "cat.volume": "Volume",
        "cat.speed": "Speed",
        "cat.time": "Time",
        "cat.data": "Data",
        "u.nm": "Nanometers (nm)",
        "u.um": "Micrometers (μm)",
        "u.mm": "Millimeters (mm)",
        "u.cm": "Centimeters (cm)",
        "u.m": "Meters (m)",
        "u.km": "Kilometers (km)",
        "u.in": "Inches (in)",
        "u.ft": "Feet (ft)",
        "u.yd": "Yards (yd)",
        "u.mi": "Miles (mi)",
        "u.nmi": "Nautical miles (nmi)",
        "u.mg": "Milligrams (mg)",
        "u.g": "Grams (g)",
        "u.kg": "Kilograms (kg)",
        "u.t": "Metric tons (t)",
        "u.oz": "Ounces (oz)",
        "u.lb": "Pounds (lb)",
        "u.st": "Stones (st)",
        "u.c": "Celsius (°C)",
        "u.f": "Fahrenheit (°F)",
        "u.k": "Kelvin (K)",
        "u.mm2": "Sq. millimeters (mm²)",
        "u.cm2": "Sq. centimeters (cm²)",
        "u.m2": "Sq. meters (m²)",
        "u.ha": "Hectares (ha)",
        "u.km2": "Sq. kilometers (km²)",
        "u.in2": "Sq. inches (in²)",
        "u.ft2": "Sq. feet (ft²)",
        "u.yd2": "Sq. yards (yd²)",
        "u.ac": "Acres (ac)",
        "u.mi2": "Sq. miles (mi²)",
        "u.ml": "Milliliters (mL)",
        "u.l": "Liters (L)",
        "u.m3": "Cubic meters (m³)",
        "u.tsp": "Teaspoons (US)",
        "u.tbsp": "Tablespoons (US)",
        "u.floz": "Fluid ounces (US)",
        "u.cup": "Cups (US)",
        "u.pt": "Pints (US)",
        "u.qt": "Quarts (US)",
        "u.gal": "Gallons (US)",
        "u.mps": "Meters/second (m/s)",
        "u.kph": "Kilometers/hour (km/h)",
        "u.mph": "Miles/hour (mph)",
        "u.fps": "Feet/second (ft/s)",
        "u.kn": "Knots (kn)",
        "u.ms": "Milliseconds (ms)",
        "u.s": "Seconds (s)",
        "u.min": "Minutes (min)",
        "u.hr": "Hours (h)",
        "u.day": "Days (d)",
        "u.wk": "Weeks (wk)",
        "u.yr": "Years (365 d)",
        "u.bit": "Bits (b)",
        "u.byte": "Bytes (B)",
        "u.kb": "Kilobytes (KB)",
        "u.mb": "Megabytes (MB)",
        "u.gb": "Gigabytes (GB)",
        "u.tb": "Terabytes (TB)",
        "u.kib": "Kibibytes (KiB)",
        "u.mib": "Mebibytes (MiB)",
        "u.gib": "Gibibytes (GiB)",
        "u.tib": "Tebibytes (TiB)",
        "date.header": "Select the date calculation you want",
        "date.mode_diff": "Difference between two dates",
        "date.mode_addsub": "Add or subtract days",
        "date.from": "From",
        "date.to": "To",
        "date.diff": "Difference",
        "date.add": "Add",
        "date.subtract": "Subtract",
        "date.years": "Years",
        "date.months": "Months",
        "date.days": "Days",
        "date.result_date": "Date",
        "date.same": "Same dates",
        "date.total_days": "{n} days",
        "date.total_day_one": "1 day",
        "date.today": "Today",
        "date.ok": "OK",
        "date.u_year": "year",
        "date.u_years": "years",
        "date.u_month": "month",
        "date.u_months": "months",
        "date.u_week": "week",
        "date.u_weeks": "weeks",
        "date.u_day": "day",
        "date.u_days": "days",
        "date.weekdays": "Mon,Tue,Wed,Thu,Fri,Sat,Sun",
        "about.title": "About Calculator",
        "about.name": "Aero7 Calculator",
        "about.version": "Version 7.1 (Aero7 Glass Native GTK 4.16)",
        "about.desc": "1:1 Windows 7 Ultimate Calculator engineered natively for AlmaLinux 10.\nSupports Standard, Scientific, Programmer (64-bit), Unit Conversion, and Date Calculation.",
        "about.ok": "OK",
        "view.worksheets": "Worksheets",
        "view.mortgage": "Mortgage",
        "view.lease": "Vehicle lease",
        "view.fuel_mpg": "Fuel economy (mpg)",
        "view.fuel_l100": "Fuel economy (L/100 km)",
        "ws.calculate": "Calculate",
        "ws.clear": "Clear",
        "ws.mortgage.header": "Mortgage",
        "ws.mortgage.price": "Purchase price:",
        "ws.mortgage.down": "Down payment:",
        "ws.mortgage.term": "Term (years):",
        "ws.mortgage.rate": "Interest rate (%):",
        "ws.mortgage.monthly": "Monthly payment:",
        "ws.mortgage.total_interest": "Total interest: {val}",
        "ws.lease.header": "Vehicle lease",
        "ws.lease.value": "Lease value:",
        "ws.lease.residual": "Residual value:",
        "ws.lease.period": "Lease period (months):",
        "ws.lease.rate": "Annual interest (%):",
        "ws.lease.fees": "Fees:",
        "ws.lease.monthly": "Periodic payment:",
        "ws.lease.total": "Total payments: {val}",
        "ws.fuel.mpg_header": "Fuel economy (mpg)",
        "ws.fuel.l100_header": "Fuel economy (L/100 km)",
        "ws.fuel.distance_mi": "Distance (miles):",
        "ws.fuel.fuel_gal": "Fuel used (gallons):",
        "ws.fuel.distance_km": "Distance (km):",
        "ws.fuel.fuel_l": "Fuel used (liters):",
        "ws.fuel.result_mpg": "{val} mpg",
        "ws.fuel.result_l100": "{val} L/100 km",
        "ws.invalid": "Enter valid positive numbers",
    },
    "zh-CN": {
        "app.title": "计算器",
        "menu.view": "查看(V)",
        "menu.edit": "编辑(E)",
        "menu.help": "帮助(H)",
        "view.standard": "标准型",
        "view.scientific": "科学型",
        "view.programmer": "程序员",
        "view.statistics": "统计信息",
        "view.history": "历史记录",
        "view.digit_grouping": "数字分组",
        "view.basic": "基本",
        "view.unit": "单位转换",
        "view.date": "日期计算",
        "history.empty": "尚无历史记录",
        "history.copy": "复制",
        "history.edit": "编辑",
        "history.clear": "清除",
        "stat.add": "添加",
        "stat.cad": "CAD",
        "stat.count": "C = {n}",
        "stat.empty": "暂无数据",
        "stat.remove": "移除此项",
        "stat.clear_all": "清除所有数据",
        "edit.copy": "复制",
        "edit.paste": "粘贴",
        "edit.clear_history": "清除历史记录",
        "help.about": "关于 Aero7 计算器",
        "sci.deg": "度",
        "sci.rad": "弧度",
        "sci.grad": "梯度",
        "prog.hex": "十六进制",
        "prog.dec": "十进制",
        "prog.oct": "八进制",
        "prog.bin": "二进制",
        "prog.qword": "四字",
        "prog.dword": "双字",
        "prog.word": "字",
        "prog.byte": "字节",
        "err.div_zero": "除数不能为零",
        "err.invalid": "无效输入",
        "err.overflow": "溢出",
        "err.undefined": "结果未定义",
        "unit.header": "选择要转换的单位类型",
        "unit.from": "从",
        "unit.to": "到",
        "unit.swap_tip": "互换单位",
        "unit.pull_tip": "使用当前计算器数值",
        "unit.push_tip": "将结果发送到计算器",
        "cat.length": "长度",
        "cat.weight": "重量 / 质量",
        "cat.temperature": "温度",
        "cat.area": "面积",
        "cat.volume": "体积",
        "cat.speed": "速度",
        "cat.time": "时间",
        "cat.data": "数据",
        "u.nm": "纳米 (nm)",
        "u.um": "微米 (μm)",
        "u.mm": "毫米 (mm)",
        "u.cm": "厘米 (cm)",
        "u.m": "米 (m)",
        "u.km": "千米 (km)",
        "u.in": "英寸 (in)",
        "u.ft": "英尺 (ft)",
        "u.yd": "码 (yd)",
        "u.mi": "英里 (mi)",
        "u.nmi": "海里 (nmi)",
        "u.mg": "毫克 (mg)",
        "u.g": "克 (g)",
        "u.kg": "千克 (kg)",
        "u.t": "公吨 (t)",
        "u.oz": "盎司 (oz)",
        "u.lb": "磅 (lb)",
        "u.st": "英石 (st)",
        "u.c": "摄氏度 (°C)",
        "u.f": "华氏度 (°F)",
        "u.k": "开尔文 (K)",
        "u.mm2": "平方毫米 (mm²)",
        "u.cm2": "平方厘米 (cm²)",
        "u.m2": "平方米 (m²)",
        "u.ha": "公顷 (ha)",
        "u.km2": "平方千米 (km²)",
        "u.in2": "平方英寸 (in²)",
        "u.ft2": "平方英尺 (ft²)",
        "u.yd2": "平方码 (yd²)",
        "u.ac": "英亩 (ac)",
        "u.mi2": "平方英里 (mi²)",
        "u.ml": "毫升 (mL)",
        "u.l": "升 (L)",
        "u.m3": "立方米 (m³)",
        "u.tsp": "美制茶匙",
        "u.tbsp": "美制汤匙",
        "u.floz": "美制液盎司",
        "u.cup": "美制杯",
        "u.pt": "美制品脱",
        "u.qt": "美制夸脱",
        "u.gal": "美制加仑",
        "u.mps": "米/秒 (m/s)",
        "u.kph": "千米/时 (km/h)",
        "u.mph": "英里/时 (mph)",
        "u.fps": "英尺/秒 (ft/s)",
        "u.kn": "节 (kn)",
        "u.ms": "毫秒 (ms)",
        "u.s": "秒 (s)",
        "u.min": "分钟 (min)",
        "u.hr": "小时 (h)",
        "u.day": "天 (d)",
        "u.wk": "周 (wk)",
        "u.yr": "年 (365天)",
        "u.bit": "比特 (bit)",
        "u.byte": "字节 (B)",
        "u.kb": "千字节 (KB)",
        "u.mb": "兆字节 (MB)",
        "u.gb": "吉字节 (GB)",
        "u.tb": "太字节 (TB)",
        "u.kib": "KiB (1024 B)",
        "u.mib": "MiB (1024² B)",
        "u.gib": "GiB (1024³ B)",
        "u.tib": "TiB (1024⁴ B)",
        "date.header": "选择需要的日期计算",
        "date.mode_diff": "计算两个日期之差",
        "date.mode_addsub": "向指定日期添加或减去天数",
        "date.from": "开始日期",
        "date.to": "结束日期",
        "date.diff": "相隔时间",
        "date.add": "添加",
        "date.subtract": "减去",
        "date.years": "年",
        "date.months": "月",
        "date.days": "日",
        "date.result_date": "日期",
        "date.same": "相同日期",
        "date.total_days": "共 {n} 天",
        "date.total_day_one": "共 1 天",
        "date.today": "今天",
        "date.ok": "确定",
        "date.u_year": "年",
        "date.u_years": "年",
        "date.u_month": "个月",
        "date.u_months": "个月",
        "date.u_week": "周",
        "date.u_weeks": "周",
        "date.u_day": "天",
        "date.u_days": "天",
        "date.weekdays": "周一,周二,周三,周四,周五,周六,周日",
        "about.title": "关于计算器",
        "about.name": "Aero7 计算器",
        "about.version": "版本 7.1 (Aero7 Glass 原生 GTK 4.16)",
        "about.desc": "专为 AlmaLinux 10 打造的 1:1 Windows 7 旗舰版风格原生计算器。\n支持标准型、科学型、程序员 (64 位)、单位转换与日期计算。",
        "about.ok": "确定",
        "view.worksheets": "工作表",
        "view.mortgage": "抵押",
        "view.lease": "汽车租赁",
        "view.fuel_mpg": "油耗 (mpg)",
        "view.fuel_l100": "油耗 (L/100 km)",
        "ws.calculate": "计算",
        "ws.clear": "清除",
        "ws.mortgage.header": "抵押",
        "ws.mortgage.price": "购买价格:",
        "ws.mortgage.down": "首付款:",
        "ws.mortgage.term": "期限 (年):",
        "ws.mortgage.rate": "年利率 (%):",
        "ws.mortgage.monthly": "每月还款额:",
        "ws.mortgage.total_interest": "总利息: {val}",
        "ws.lease.header": "汽车租赁",
        "ws.lease.value": "租赁价值:",
        "ws.lease.residual": "残值:",
        "ws.lease.period": "租期 (月):",
        "ws.lease.rate": "年利率 (%):",
        "ws.lease.fees": "费用:",
        "ws.lease.monthly": "每期付款:",
        "ws.lease.total": "付款总额: {val}",
        "ws.fuel.mpg_header": "油耗 (mpg)",
        "ws.fuel.l100_header": "油耗 (L/100 km)",
        "ws.fuel.distance_mi": "距离 (英里):",
        "ws.fuel.fuel_gal": "耗油量 (加仑):",
        "ws.fuel.distance_km": "距离 (公里):",
        "ws.fuel.fuel_l": "耗油量 (升):",
        "ws.fuel.result_mpg": "{val} 英里/加仑",
        "ws.fuel.result_l100": "{val} 升/100 公里",
        "ws.invalid": "请输入有效的正数",
    },
    "zh-TW": {
        "app.title": "小算盤",
        "menu.view": "檢視(V)",
        "menu.edit": "編輯(E)",
        "menu.help": "說明(H)",
        "view.standard": "標準型",
        "view.scientific": "工程型",
        "view.programmer": "程式設計師",
        "view.statistics": "統計資料",
        "view.history": "歷程記錄",
        "view.digit_grouping": "數字分組",
        "view.basic": "基本",
        "view.unit": "單位轉換",
        "view.date": "日期計算",
        "history.empty": "尚無歷程記錄",
        "history.copy": "複製",
        "history.edit": "編輯",
        "history.clear": "清除",
        "stat.add": "新增",
        "stat.cad": "CAD",
        "stat.count": "C = {n}",
        "stat.empty": "尚無資料",
        "stat.remove": "移除此項目",
        "stat.clear_all": "清除所有資料",
        "edit.copy": "複製",
        "edit.paste": "貼上",
        "edit.clear_history": "清除歷程記錄",
        "help.about": "關於 Aero7 小算盤",
        "sci.deg": "度",
        "sci.rad": "弳度",
        "sci.grad": "梯度",
        "prog.hex": "十六進位",
        "prog.dec": "十進位",
        "prog.oct": "八進位",
        "prog.bin": "二進位",
        "prog.qword": "Qword",
        "prog.dword": "Dword",
        "prog.word": "Word",
        "prog.byte": "Byte",
        "err.div_zero": "無法除以零",
        "err.invalid": "無效輸入",
        "err.overflow": "溢位",
        "err.undefined": "未定義的結果",
        "unit.header": "選取要轉換的單位類型",
        "unit.from": "從",
        "unit.to": "到",
        "unit.swap_tip": "互換單位",
        "unit.pull_tip": "使用目前小算盤數值",
        "unit.push_tip": "將結果傳送到小算盤",
        "cat.length": "長度",
        "cat.weight": "重量 / 質量",
        "cat.temperature": "溫度",
        "cat.area": "面積",
        "cat.volume": "體積",
        "cat.speed": "速度",
        "cat.time": "時間",
        "cat.data": "資料",
        "u.nm": "奈米 (nm)",
        "u.um": "微米 (μm)",
        "u.mm": "公釐 (mm)",
        "u.cm": "公分 (cm)",
        "u.m": "公尺 (m)",
        "u.km": "公里 (km)",
        "u.in": "英吋 (in)",
        "u.ft": "英尺 (ft)",
        "u.yd": "碼 (yd)",
        "u.mi": "英里 (mi)",
        "u.nmi": "海里 (nmi)",
        "u.mg": "毫克 (mg)",
        "u.g": "公克 (g)",
        "u.kg": "公斤 (kg)",
        "u.t": "公噸 (t)",
        "u.oz": "盎司 (oz)",
        "u.lb": "磅 (lb)",
        "u.st": "英石 (st)",
        "u.c": "攝氏 (°C)",
        "u.f": "華氏 (°F)",
        "u.k": "克氏 (K)",
        "u.mm2": "平方公釐 (mm²)",
        "u.cm2": "平方公分 (cm²)",
        "u.m2": "平方公尺 (m²)",
        "u.ha": "公頃 (ha)",
        "u.km2": "平方公里 (km²)",
        "u.in2": "平方英吋 (in²)",
        "u.ft2": "平方英尺 (ft²)",
        "u.yd2": "平方碼 (yd²)",
        "u.ac": "英畝 (ac)",
        "u.mi2": "平方英里 (mi²)",
        "u.ml": "毫升 (mL)",
        "u.l": "公升 (L)",
        "u.m3": "立方公尺 (m³)",
        "u.tsp": "美制茶匙",
        "u.tbsp": "美制湯匙",
        "u.floz": "美制液盎司",
        "u.cup": "美制杯",
        "u.pt": "美制品脫",
        "u.qt": "美制夸脫",
        "u.gal": "美制加侖",
        "u.mps": "公尺/秒 (m/s)",
        "u.kph": "公里/時 (km/h)",
        "u.mph": "英里/時 (mph)",
        "u.fps": "英尺/秒 (ft/s)",
        "u.kn": "節 (kn)",
        "u.ms": "毫秒 (ms)",
        "u.s": "秒 (s)",
        "u.min": "分鐘 (min)",
        "u.hr": "小時 (h)",
        "u.day": "天 (d)",
        "u.wk": "週 (wk)",
        "u.yr": "年 (365天)",
        "u.bit": "位元 (bit)",
        "u.byte": "位元組 (B)",
        "u.kb": "KB (1000 B)",
        "u.mb": "MB (1000² B)",
        "u.gb": "GB (1000³ B)",
        "u.tb": "TB (1000⁴ B)",
        "u.kib": "KiB (1024 B)",
        "u.mib": "MiB (1024² B)",
        "u.gib": "GiB (1024³ B)",
        "u.tib": "TiB (1024⁴ B)",
        "date.header": "選取想要的日期計算",
        "date.mode_diff": "計算兩個日期的差異",
        "date.mode_addsub": "對指定日期加上或減去天數",
        "date.from": "從",
        "date.to": "到",
        "date.diff": "差異",
        "date.add": "加上",
        "date.subtract": "減去",
        "date.years": "年",
        "date.months": "月",
        "date.days": "日",
        "date.result_date": "日期",
        "date.same": "相同日期",
        "date.total_days": "共 {n} 天",
        "date.total_day_one": "共 1 天",
        "date.today": "今天",
        "date.ok": "確定",
        "date.u_year": "年",
        "date.u_years": "年",
        "date.u_month": "個月",
        "date.u_months": "個月",
        "date.u_week": "週",
        "date.u_weeks": "週",
        "date.u_day": "天",
        "date.u_days": "天",
        "date.weekdays": "週一,週二,週三,週四,週五,週六,週日",
        "about.title": "關於小算盤",
        "about.name": "Aero7 小算盤",
        "about.version": "版本 7.1 (Aero7 Glass 原生 GTK 4.16)",
        "about.desc": "專為 AlmaLinux 10 打造的 1:1 Windows 7 旗艦版風格原生小算盤。\n支援標準型、工程型、程式設計師 (64 位元)、單位轉換與日期計算。",
        "about.ok": "確定",
        "view.worksheets": "工作表",
        "view.mortgage": "抵押",
        "view.lease": "汽車租賃",
        "view.fuel_mpg": "油耗 (mpg)",
        "view.fuel_l100": "油耗 (L/100 km)",
        "ws.calculate": "計算",
        "ws.clear": "清除",
        "ws.mortgage.header": "抵押",
        "ws.mortgage.price": "購買價格:",
        "ws.mortgage.down": "頭期款:",
        "ws.mortgage.term": "期限 (年):",
        "ws.mortgage.rate": "年利率 (%):",
        "ws.mortgage.monthly": "每月還款:",
        "ws.mortgage.total_interest": "總利息: {val}",
        "ws.lease.header": "汽車租賃",
        "ws.lease.value": "租賃價值:",
        "ws.lease.residual": "殘值:",
        "ws.lease.period": "租期 (月):",
        "ws.lease.rate": "年利率 (%):",
        "ws.lease.fees": "費用:",
        "ws.lease.monthly": "每期付款:",
        "ws.lease.total": "付款總額: {val}",
        "ws.fuel.mpg_header": "油耗 (mpg)",
        "ws.fuel.l100_header": "油耗 (L/100 km)",
        "ws.fuel.distance_mi": "距離 (英里):",
        "ws.fuel.fuel_gal": "耗油量 (加侖):",
        "ws.fuel.distance_km": "距離 (公里):",
        "ws.fuel.fuel_l": "耗油量 (公升):",
        "ws.fuel.result_mpg": "{val} 英里/加侖",
        "ws.fuel.result_l100": "{val} 公升/100 公里",
        "ws.invalid": "請輸入有效的正數",
    },
    "ja": {
        "app.title": "電卓",
        "menu.view": "表示(V)",
        "menu.edit": "編集(E)",
        "menu.help": "ヘルプ(H)",
        "view.standard": "標準",
        "view.scientific": "関数電卓",
        "view.programmer": "プログラマ",
        "view.statistics": "統計",
        "view.history": "履歴",
        "view.digit_grouping": "桁区切り",
        "view.basic": "基本",
        "view.unit": "単位の変換",
        "view.date": "日付の計算",
        "history.empty": "履歴はまだありません",
        "history.copy": "コピー",
        "history.edit": "編集",
        "history.clear": "クリア",
        "stat.add": "追加",
        "stat.cad": "CAD",
        "stat.count": "C = {n}",
        "stat.empty": "データがありません",
        "stat.remove": "項目を削除",
        "stat.clear_all": "すべてのデータをクリア",
        "edit.copy": "コピー",
        "edit.paste": "貼り付け",
        "edit.clear_history": "履歴をクリア",
        "help.about": "Aero7 電卓について",
        "sci.deg": "度",
        "sci.rad": "ラジアン",
        "sci.grad": "グラード",
        "prog.hex": "16進",
        "prog.dec": "10進",
        "prog.oct": "8進",
        "prog.bin": "2進",
        "prog.qword": "Qword",
        "prog.dword": "Dword",
        "prog.word": "Word",
        "prog.byte": "Byte",
        "err.div_zero": "0 で割ることはできません",
        "err.invalid": "無効な入力です",
        "err.overflow": "オーバーフロー",
        "err.undefined": "結果が定義されていません",
        "unit.header": "変換する単位の種類を選択",
        "unit.from": "変換元",
        "unit.to": "変換先",
        "unit.swap_tip": "単位を入れ替え",
        "unit.pull_tip": "現在の電卓の値を使用",
        "unit.push_tip": "結果を電卓へコピー",
        "cat.length": "長さ",
        "cat.weight": "重さ / 質量",
        "cat.temperature": "温度",
        "cat.area": "面積",
        "cat.volume": "体積",
        "cat.speed": "速度",
        "cat.time": "時間",
        "cat.data": "データ",
        "u.nm": "ナノメートル (nm)",
        "u.um": "マイクロメートル (μm)",
        "u.mm": "ミリメートル (mm)",
        "u.cm": "センチメートル (cm)",
        "u.m": "メートル (m)",
        "u.km": "キロメートル (km)",
        "u.in": "インチ (in)",
        "u.ft": "フィート (ft)",
        "u.yd": "ヤード (yd)",
        "u.mi": "マイル (mi)",
        "u.nmi": "海里 (nmi)",
        "u.mg": "ミリグラム (mg)",
        "u.g": "グラム (g)",
        "u.kg": "キログラム (kg)",
        "u.t": "メートルトン (t)",
        "u.oz": "オンス (oz)",
        "u.lb": "ポンド (lb)",
        "u.st": "ストーン (st)",
        "u.c": "摂氏 (°C)",
        "u.f": "華氏 (°F)",
        "u.k": "ケルビン (K)",
        "u.mm2": "平方ミリメートル (mm²)",
        "u.cm2": "平方センチメートル (cm²)",
        "u.m2": "平方メートル (m²)",
        "u.ha": "ヘクタール (ha)",
        "u.km2": "平方キロメートル (km²)",
        "u.in2": "平方インチ (in²)",
        "u.ft2": "平方フィート (ft²)",
        "u.yd2": "平方ヤード (yd²)",
        "u.ac": "エーカー (ac)",
        "u.mi2": "平方マイル (mi²)",
        "u.ml": "ミリリットル (mL)",
        "u.l": "リットル (L)",
        "u.m3": "立方メートル (m³)",
        "u.tsp": "小さじ (米国)",
        "u.tbsp": "大さじ (米国)",
        "u.floz": "液量オンス (米国)",
        "u.cup": "カップ (米国)",
        "u.pt": "パイント (米国)",
        "u.qt": "クォート (米国)",
        "u.gal": "ガロン (米国)",
        "u.mps": "メートル/秒 (m/s)",
        "u.kph": "キロメートル/時 (km/h)",
        "u.mph": "マイル/時 (mph)",
        "u.fps": "フィート/秒 (ft/s)",
        "u.kn": "ノット (kn)",
        "u.ms": "ミリ秒 (ms)",
        "u.s": "秒 (s)",
        "u.min": "分 (min)",
        "u.hr": "時間 (h)",
        "u.day": "日 (d)",
        "u.wk": "週 (wk)",
        "u.yr": "年 (365日)",
        "u.bit": "ビット (b)",
        "u.byte": "バイト (B)",
        "u.kb": "キロバイト (KB)",
        "u.mb": "メガバイト (MB)",
        "u.gb": "ギガバイト (GB)",
        "u.tb": "テラバイト (TB)",
        "u.kib": "キビバイト (KiB)",
        "u.mib": "メビバイト (MiB)",
        "u.gib": "ギビバイト (GiB)",
        "u.tib": "テビバイト (TiB)",
        "date.header": "日付の計算方法を選択",
        "date.mode_diff": "2つの日付の差を計算",
        "date.mode_addsub": "日数の加算または減算",
        "date.from": "開始日",
        "date.to": "終了日",
        "date.diff": "差",
        "date.add": "加算",
        "date.subtract": "減算",
        "date.years": "年",
        "date.months": "か月",
        "date.days": "日",
        "date.result_date": "日付",
        "date.same": "同じ日付",
        "date.total_days": "合計 {n} 日",
        "date.total_day_one": "合計 1 日",
        "date.today": "今日",
        "date.ok": "OK",
        "date.u_year": "年",
        "date.u_years": "年",
        "date.u_month": "か月",
        "date.u_months": "か月",
        "date.u_week": "週間",
        "date.u_weeks": "週間",
        "date.u_day": "日",
        "date.u_days": "日",
        "date.weekdays": "月,火,水,木,金,土,日",
        "about.title": "電卓について",
        "about.name": "Aero7 電卓",
        "about.version": "バージョン 7.1 (Aero7 Glass ネイティブ GTK 4.16)",
        "about.desc": "AlmaLinux 10 向け Windows 7 Ultimate 再現ネイティブ電卓。\n標準・関数電卓・プログラマ (64 ビット)・単位変換・日付計算に対応。",
        "about.ok": "OK",
        "view.worksheets": "ワークシート",
        "view.mortgage": "住宅ローン",
        "view.lease": "自動車リース",
        "view.fuel_mpg": "燃費 (mpg)",
        "view.fuel_l100": "燃費 (L/100 km)",
        "ws.calculate": "計算",
        "ws.clear": "クリア",
        "ws.mortgage.header": "住宅ローン",
        "ws.mortgage.price": "購入価格:",
        "ws.mortgage.down": "頭金:",
        "ws.mortgage.term": "期間 (年):",
        "ws.mortgage.rate": "年利 (%):",
        "ws.mortgage.monthly": "毎月の支払額:",
        "ws.mortgage.total_interest": "総利息: {val}",
        "ws.lease.header": "自動車リース",
        "ws.lease.value": "リース価格:",
        "ws.lease.residual": "残価:",
        "ws.lease.period": "リース期間 (か月):",
        "ws.lease.rate": "年利 (%):",
        "ws.lease.fees": "手数料:",
        "ws.lease.monthly": "定期支払額:",
        "ws.lease.total": "支払総額: {val}",
        "ws.fuel.mpg_header": "燃費 (mpg)",
        "ws.fuel.l100_header": "燃費 (L/100 km)",
        "ws.fuel.distance_mi": "距離 (マイル):",
        "ws.fuel.fuel_gal": "燃料使用量 (ガロン):",
        "ws.fuel.distance_km": "距離 (km):",
        "ws.fuel.fuel_l": "燃料使用量 (リットル):",
        "ws.fuel.result_mpg": "{val} mpg",
        "ws.fuel.result_l100": "{val} L/100 km",
        "ws.invalid": "有効な正の数を入力してください",
    },
    "ko": {
        "app.title": "계산기",
        "menu.view": "보기(V)",
        "menu.edit": "편집(E)",
        "menu.help": "도움말(H)",
        "view.standard": "일반용",
        "view.scientific": "공학용",
        "view.programmer": "프로그래머용",
        "view.statistics": "통계용",
        "view.history": "기록",
        "view.digit_grouping": "자릿수 구분",
        "view.basic": "기본",
        "view.unit": "단위 변환",
        "view.date": "날짜 계산",
        "history.empty": "기록이 없습니다",
        "history.copy": "복사",
        "history.edit": "편집",
        "history.clear": "지우기",
        "stat.add": "추가",
        "stat.cad": "CAD",
        "stat.count": "C = {n}",
        "stat.empty": "데이터 없음",
        "stat.remove": "항목 제거",
        "stat.clear_all": "모든 데이터 지우기",
        "edit.copy": "복사",
        "edit.paste": "붙여넣기",
        "edit.clear_history": "기록 지우기",
        "help.about": "Aero7 계산기 정보",
        "sci.deg": "도",
        "sci.rad": "라디안",
        "sci.grad": "그라드",
        "prog.hex": "Hex",
        "prog.dec": "Dec",
        "prog.oct": "Oct",
        "prog.bin": "Bin",
        "prog.qword": "Qword",
        "prog.dword": "Dword",
        "prog.word": "Word",
        "prog.byte": "Byte",
        "err.div_zero": "0으로 나눌 수 없습니다",
        "err.invalid": "잘못된 입력",
        "err.overflow": "오버플로",
        "err.undefined": "정의되지 않은 결과",
        "unit.header": "변환할 단위 종류를 선택하세요",
        "unit.from": "원본",
        "unit.to": "대상",
        "unit.swap_tip": "단위 서로 바꾸기",
        "unit.pull_tip": "현재 계산기 값 가져오기",
        "unit.push_tip": "결과를 계산기로 복사",
        "cat.length": "길이",
        "cat.weight": "무게 / 질량",
        "cat.temperature": "온도",
        "cat.area": "넓이",
        "cat.volume": "부피",
        "cat.speed": "속도",
        "cat.time": "시간",
        "cat.data": "데이터",
        "u.nm": "나노미터 (nm)",
        "u.um": "마이크로미터 (μm)",
        "u.mm": "밀리미터 (mm)",
        "u.cm": "센티미터 (cm)",
        "u.m": "미터 (m)",
        "u.km": "킬로미터 (km)",
        "u.in": "인치 (in)",
        "u.ft": "피트 (ft)",
        "u.yd": "야드 (yd)",
        "u.mi": "마일 (mi)",
        "u.nmi": "해리 (nmi)",
        "u.mg": "밀리그램 (mg)",
        "u.g": "그램 (g)",
        "u.kg": "킬로그램 (kg)",
        "u.t": "미터톤 (t)",
        "u.oz": "온스 (oz)",
        "u.lb": "파운드 (lb)",
        "u.st": "스톤 (st)",
        "u.c": "섭씨 (°C)",
        "u.f": "화씨 (°F)",
        "u.k": "켈빈 (K)",
        "u.mm2": "제곱밀리미터 (mm²)",
        "u.cm2": "제곱센티미터 (cm²)",
        "u.m2": "제곱미터 (m²)",
        "u.ha": "헥타르 (ha)",
        "u.km2": "제곱킬로미터 (km²)",
        "u.in2": "제곱인치 (in²)",
        "u.ft2": "제곱피트 (ft²)",
        "u.yd2": "제곱야드 (yd²)",
        "u.ac": "에이커 (ac)",
        "u.mi2": "제곱마일 (mi²)",
        "u.ml": "밀리리터 (mL)",
        "u.l": "리터 (L)",
        "u.m3": "세제곱미터 (m³)",
        "u.tsp": "티스푼 (미국)",
        "u.tbsp": "테이블스푼 (미국)",
        "u.floz": "액량 온스 (미국)",
        "u.cup": "컵 (미국)",
        "u.pt": "파인트 (미국)",
        "u.qt": "쿼트 (미국)",
        "u.gal": "갤런 (미국)",
        "u.mps": "미터/초 (m/s)",
        "u.kph": "킬로미터/시 (km/h)",
        "u.mph": "마일/시 (mph)",
        "u.fps": "피트/초 (ft/s)",
        "u.kn": "노트 (kn)",
        "u.ms": "밀리초 (ms)",
        "u.s": "초 (s)",
        "u.min": "분 (min)",
        "u.hr": "시간 (h)",
        "u.day": "일 (d)",
        "u.wk": "주 (wk)",
        "u.yr": "년 (365일)",
        "u.bit": "비트 (b)",
        "u.byte": "바이트 (B)",
        "u.kb": "킬로바이트 (KB)",
        "u.mb": "메가바이트 (MB)",
        "u.gb": "기가바이트 (GB)",
        "u.tb": "테라바이트 (TB)",
        "u.kib": "키비바이트 (KiB)",
        "u.mib": "메비바이트 (MiB)",
        "u.gib": "기비바이트 (GiB)",
        "u.tib": "테비바이트 (TiB)",
        "date.header": "원하는 날짜 계산을 선택하세요",
        "date.mode_diff": "두 날짜 간의 차이 계산",
        "date.mode_addsub": "날짜에 일수 더하기 또는 빼기",
        "date.from": "시작",
        "date.to": "끝",
        "date.diff": "차이",
        "date.add": "더하기",
        "date.subtract": "빼기",
        "date.years": "년",
        "date.months": "개월",
        "date.days": "일",
        "date.result_date": "날짜",
        "date.same": "같은 날짜",
        "date.total_days": "총 {n}일",
        "date.total_day_one": "총 1일",
        "date.today": "오늘",
        "date.ok": "확인",
        "date.u_year": "년",
        "date.u_years": "년",
        "date.u_month": "개월",
        "date.u_months": "개월",
        "date.u_week": "주",
        "date.u_weeks": "주",
        "date.u_day": "일",
        "date.u_days": "일",
        "date.weekdays": "월,화,수,목,금,토,일",
        "about.title": "계산기 정보",
        "about.name": "Aero7 계산기",
        "about.version": "버전 7.1 (Aero7 Glass 네이티브 GTK 4.16)",
        "about.desc": "AlmaLinux 10용 1:1 Windows 7 Ultimate 스타일 네이티브 계산기.\n일반용, 공학용, 프로그래머용(64비트), 단위 변환 및 날짜 계산 지원.",
        "about.ok": "확인",
        "view.worksheets": "워크시트",
        "view.mortgage": "담보 대출",
        "view.lease": "자동차 리스",
        "view.fuel_mpg": "연비 (mpg)",
        "view.fuel_l100": "연비 (L/100 km)",
        "ws.calculate": "계산",
        "ws.clear": "지우기",
        "ws.mortgage.header": "담보 대출",
        "ws.mortgage.price": "구매 가격:",
        "ws.mortgage.down": "선납금:",
        "ws.mortgage.term": "기간 (년):",
        "ws.mortgage.rate": "연이자율 (%):",
        "ws.mortgage.monthly": "월 상환액:",
        "ws.mortgage.total_interest": "총 이자: {val}",
        "ws.lease.header": "자동차 리스",
        "ws.lease.value": "리스 금액:",
        "ws.lease.residual": "잔존 가치:",
        "ws.lease.period": "리스 기간 (개월):",
        "ws.lease.rate": "연이자율 (%):",
        "ws.lease.fees": "수수료:",
        "ws.lease.monthly": "정기 납입액:",
        "ws.lease.total": "총 납입액: {val}",
        "ws.fuel.mpg_header": "연비 (mpg)",
        "ws.fuel.l100_header": "연비 (L/100 km)",
        "ws.fuel.distance_mi": "거리 (마일):",
        "ws.fuel.fuel_gal": "사용 연료 (갤런):",
        "ws.fuel.distance_km": "거리 (km):",
        "ws.fuel.fuel_l": "사용 연료 (리터):",
        "ws.fuel.result_mpg": "{val} mpg",
        "ws.fuel.result_l100": "{val} L/100 km",
        "ws.invalid": "올바른 양수를 입력하세요",
    },
}


# ---------------------------------------------------------------------------
# Unit Conversion Tables (Exact Decimal Factors)
# ---------------------------------------------------------------------------

UNIT_CATEGORIES: list[tuple[str, list[tuple[str, Decimal | None]]]] = [
    (
        "cat.length",
        [
            ("u.nm", Decimal("1e-9")),
            ("u.um", Decimal("1e-6")),
            ("u.mm", Decimal("0.001")),
            ("u.cm", Decimal("0.01")),
            ("u.m", Decimal("1")),
            ("u.km", Decimal("1000")),
            ("u.in", Decimal("0.0254")),
            ("u.ft", Decimal("0.3048")),
            ("u.yd", Decimal("0.9144")),
            ("u.mi", Decimal("1609.344")),
            ("u.nmi", Decimal("1852")),
        ],
    ),
    (
        "cat.weight",
        [
            ("u.mg", Decimal("1e-6")),
            ("u.g", Decimal("0.001")),
            ("u.kg", Decimal("1")),
            ("u.t", Decimal("1000")),
            ("u.oz", Decimal("0.028349523125")),
            ("u.lb", Decimal("0.45359237")),
            ("u.st", Decimal("6.35029318")),
        ],
    ),
    (
        "cat.temperature",
        [
            ("u.c", None),
            ("u.f", None),
            ("u.k", None),
        ],
    ),
    (
        "cat.area",
        [
            ("u.mm2", Decimal("1e-6")),
            ("u.cm2", Decimal("1e-4")),
            ("u.m2", Decimal("1")),
            ("u.ha", Decimal("10000")),
            ("u.km2", Decimal("1000000")),
            ("u.in2", Decimal("0.00064516")),
            ("u.ft2", Decimal("0.09290304")),
            ("u.yd2", Decimal("0.83612736")),
            ("u.ac", Decimal("4046.8564224")),
            ("u.mi2", Decimal("2589988.110336")),
        ],
    ),
    (
        "cat.volume",
        [
            ("u.ml", Decimal("0.001")),
            ("u.l", Decimal("1")),
            ("u.m3", Decimal("1000")),
            ("u.tsp", Decimal("0.00492892159375")),
            ("u.tbsp", Decimal("0.01478676478125")),
            ("u.floz", Decimal("0.0295735295625")),
            ("u.cup", Decimal("0.2365882365")),
            ("u.pt", Decimal("0.473176473")),
            ("u.qt", Decimal("0.946352946")),
            ("u.gal", Decimal("3.785411784")),
        ],
    ),
    (
        "cat.speed",
        [
            ("u.mps", Decimal("1")),
            ("u.kph", CALC_CTX.divide(Decimal("1000"), Decimal("3600"))),
            ("u.mph", CALC_CTX.divide(Decimal("1609.344"), Decimal("3600"))),
            ("u.fps", Decimal("0.3048")),
            ("u.kn", CALC_CTX.divide(Decimal("1852"), Decimal("3600"))),
        ],
    ),
    (
        "cat.time",
        [
            ("u.ms", Decimal("0.001")),
            ("u.s", Decimal("1")),
            ("u.min", Decimal("60")),
            ("u.hr", Decimal("3600")),
            ("u.day", Decimal("86400")),
            ("u.wk", Decimal("604800")),
            ("u.yr", Decimal("31536000")),
        ],
    ),
    (
        "cat.data",
        [
            ("u.bit", Decimal("0.125")),
            ("u.byte", Decimal("1")),
            ("u.kb", Decimal("1000")),
            ("u.mb", Decimal("1000000")),
            ("u.gb", Decimal("1000000000")),
            ("u.tb", Decimal("1000000000000")),
            ("u.kib", Decimal("1024")),
            ("u.mib", Decimal("1048576")),
            ("u.gib", Decimal("1073741824")),
            ("u.tib", Decimal("1099511627776")),
        ],
    ),
]


def convert_unit_value(cat_idx: int, from_idx: int, to_idx: int, value: Decimal) -> Decimal:
    cat_key, units = UNIT_CATEGORIES[cat_idx]
    from_key, from_fac = units[from_idx]
    to_key, to_fac = units[to_idx]
    if from_idx == to_idx:
        return value
    if cat_key == "cat.temperature":
        # Convert to Celsius first
        if from_key == "u.f":
            c = CALC_CTX.divide(CALC_CTX.multiply(value - Decimal(32), Decimal(5)), Decimal(9))
        elif from_key == "u.k":
            c = value - Decimal("273.15")
        else:
            c = value
        # Convert Celsius to target
        if to_key == "u.f":
            return CALC_CTX.divide(CALC_CTX.multiply(c, Decimal(9)), Decimal(5)) + Decimal(32)
        if to_key == "u.k":
            return c + Decimal("273.15")
        return c
    assert from_fac is not None and to_fac is not None
    base_val = CALC_CTX.multiply(value, from_fac)
    return CALC_CTX.divide(base_val, to_fac)


def format_decimal_clean(val: Decimal, max_sig: int = 12, force_sci: bool = False) -> str:
    if val.is_nan() or val.is_infinite():
        return "0"
    if val == 0:
        return "0"
    av = abs(val)
    if force_sci or av >= Decimal(10) ** max_sig or av < Decimal(10) ** (-min(max_sig - 4, 9)):
        ctx = Context(prec=max_sig, rounding=ROUND_HALF_EVEN)
        v = ctx.plus(val)
        s = format(v, "E")
        mant, _, exp = s.partition("E")
        if "." in mant:
            mant = mant.rstrip("0").rstrip(".")
        exp_i = int(exp)
        sign = "+" if exp_i >= 0 else "-"
        return f"{mant}e{sign}{abs(exp_i)}"
    ctx = Context(prec=max_sig, rounding=ROUND_HALF_EVEN)
    v = ctx.plus(val)
    s = format(v, "f")
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    if s == "-0":
        return "0"
    return s


# ---------------------------------------------------------------------------
# Calendar Date Math Helpers (Zero External Dependencies)
# ---------------------------------------------------------------------------

def add_months_clamped(d: datetime.date, delta_months: int) -> datetime.date:
    total_m = (d.year - 1) * 12 + (d.month - 1) + delta_months
    y = max(1, min(9999, total_m // 12 + 1))
    m = total_m % 12 + 1
    day = min(d.day, calendar.monthrange(y, m)[1])
    return datetime.date(y, m, day)


def compute_date_diff(d1: datetime.date, d2: datetime.date) -> tuple[int, int, int, int, int]:
    """Return (years, months, weeks, days, total_days) between two dates."""
    start, end = (d1, d2) if d1 <= d2 else (d2, d1)
    total_days = (end - start).days
    if total_days == 0:
        return (0, 0, 0, 0, 0)
    m_total = (end.year - start.year) * 12 + (end.month - start.month)
    if add_months_clamped(start, m_total) > end:
        m_total -= 1
    anchor = add_months_clamped(start, m_total)
    rem_days = (end - anchor).days
    years, months = divmod(m_total, 12)
    weeks, days = divmod(rem_days, 7)
    return (years, months, weeks, days, total_days)


def add_or_subtract_date(
    base: datetime.date,
    years: int,
    months: int,
    days: int,
    add: bool,
) -> datetime.date:
    sign = 1 if add else -1
    shifted = add_months_clamped(base, sign * (years * 12 + months))
    try:
        res = shifted + datetime.timedelta(days=sign * days)
    except OverflowError:
        res = datetime.date.max if add else datetime.date.min
    return res


# ---------------------------------------------------------------------------
# Preferences Persistence (~/.config/aero7-calc/prefs.json) & Statistics Engine
# ---------------------------------------------------------------------------


def default_calc_prefs() -> dict[str, Any]:
    return {
        "mode": "standard",
        "digit_grouping": True,
        "show_history": False,
        "side_panel": "none",
        "angle_mode": "deg",
        "prog_base": 10,
        "prog_bits": 64,
        "history": [],
    }


def load_calc_prefs(path: Path = CALC_PREFS_PATH) -> dict[str, Any]:
    """Load persisted Calculator preferences with strict validation and safe fallback."""
    prefs = default_calc_prefs()
    try:
        if not path.is_file():
            return prefs
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return prefs
    except Exception:
        return prefs

    mode = str(raw.get("mode", "standard")).strip().lower()
    if mode in VALID_MODES:
        prefs["mode"] = mode

    if "digit_grouping" in raw:
        prefs["digit_grouping"] = bool(raw["digit_grouping"])
    if "show_history" in raw:
        prefs["show_history"] = bool(raw["show_history"])

    panel = str(raw.get("side_panel", "none")).strip().lower()
    if panel == "conversion":
        panel = "unit"
    if panel in VALID_PANELS:
        prefs["side_panel"] = panel

    angle = str(raw.get("angle_mode", "deg")).strip().lower()
    if angle in ("deg", "rad", "grad"):
        prefs["angle_mode"] = angle

    try:
        pbase = int(raw.get("prog_base", 10))
        if pbase in (16, 10, 8, 2):
            prefs["prog_base"] = pbase
    except Exception:
        pass

    try:
        pbits = int(raw.get("prog_bits", 64))
        if pbits in (64, 32, 16, 8):
            prefs["prog_bits"] = pbits
    except Exception:
        pass

    hist_raw = raw.get("history")
    if isinstance(hist_raw, list):
        clean_hist: list[list[str]] = []
        for entry in hist_raw[-50:]:
            if isinstance(entry, (list, tuple)) and len(entry) == 2:
                e_str = str(entry[0]).strip()
                r_str = str(entry[1]).strip()
                if e_str and r_str:
                    clean_hist.append([e_str, r_str])
        prefs["history"] = clean_hist

    return prefs


def save_calc_prefs(prefs: dict[str, Any], path: Path = CALC_PREFS_PATH) -> bool:
    """Atomically persist Calculator preferences to ~/.config/aero7-calc/prefs.json (LF)."""
    tmp = path.with_suffix(path.suffix + ".tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = default_calc_prefs()
        if isinstance(prefs, dict):
            mode = str(prefs.get("mode", "standard")).strip().lower()
            if mode in VALID_MODES:
                payload["mode"] = mode
            payload["digit_grouping"] = bool(prefs.get("digit_grouping", True))
            payload["show_history"] = bool(prefs.get("show_history", False))
            panel = str(prefs.get("side_panel", "none")).strip().lower()
            if panel == "conversion":
                panel = "unit"
            if panel in VALID_PANELS:
                payload["side_panel"] = panel
            angle = str(prefs.get("angle_mode", "deg")).strip().lower()
            if angle in ("deg", "rad", "grad"):
                payload["angle_mode"] = angle
            try:
                pbase = int(prefs.get("prog_base", 10))
                if pbase in (16, 10, 8, 2):
                    payload["prog_base"] = pbase
            except Exception:
                pass
            try:
                pbits = int(prefs.get("prog_bits", 64))
                if pbits in (64, 32, 16, 8):
                    payload["prog_bits"] = pbits
            except Exception:
                pass
            hist = prefs.get("history", [])
            if isinstance(hist, list):
                payload["history"] = [
                    [str(item[0]), str(item[1])]
                    for item in hist[-50:]
                    if isinstance(item, (list, tuple)) and len(item) == 2 and str(item[0]).strip()
                ]
        with tmp.open("w", encoding="utf-8", newline="\n") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        os.replace(tmp, path)
        return True
    except Exception:
        try:
            if tmp.exists():
                tmp.unlink()
        except Exception:
            pass
        return False


class CalcError(Exception):
    def __init__(self, key: str) -> None:
        super().__init__(key)
        self.key = key


_EXPR_TOKEN_RE = re.compile(
    r"\s*(?:(\d+(?:\.\d*)?(?:[eE][+-]?\d+)?|\.\d+(?:[eE][+-]?\d+)?)|([+\-*/^()]))"
)


def evaluate_decimal_expression(expr: str) -> Decimal:
    """Safely evaluate an arithmetic expression string using 34-digit Decimal (no eval())."""
    cleaned = (
        expr.strip()
        .replace(",", "")
        .replace("×", "*")
        .replace("÷", "/")
        .replace("−", "-")
        .replace("=", "")
    )
    if not cleaned:
        raise CalcError("err.invalid")

    tokens: list[tuple[str, str]] = []
    pos = 0
    while pos < len(cleaned):
        m = _EXPR_TOKEN_RE.match(cleaned, pos)
        if not m:
            raise CalcError("err.invalid")
        if m.group(1) is not None:
            tokens.append(("NUM", m.group(1)))
        else:
            tokens.append(("OP", m.group(2)))
        pos = m.end()
    if not tokens:
        raise CalcError("err.invalid")

    idx = 0

    def _peek() -> tuple[str, str] | None:
        return tokens[idx] if idx < len(tokens) else None

    def _consume() -> tuple[str, str]:
        nonlocal idx
        tok = tokens[idx]
        idx += 1
        return tok

    def _parse_expr() -> Decimal:
        val = _parse_term()
        while True:
            tok = _peek()
            if tok is not None and tok[0] == "OP" and tok[1] in ("+", "-"):
                _consume()
                rhs = _parse_term()
                val = CALC_CTX.add(val, rhs) if tok[1] == "+" else CALC_CTX.subtract(val, rhs)
            else:
                break
        return val

    def _parse_term() -> Decimal:
        val = _parse_power()
        while True:
            tok = _peek()
            if tok is not None and tok[0] == "OP" and tok[1] in ("*", "/"):
                _consume()
                rhs = _parse_power()
                if tok[1] == "*":
                    val = CALC_CTX.multiply(val, rhs)
                else:
                    if rhs == 0:
                        raise CalcError("err.div_zero")
                    val = CALC_CTX.divide(val, rhs)
            else:
                break
        return val

    def _parse_power() -> Decimal:
        base = _parse_unary()
        tok = _peek()
        if tok is not None and tok[0] == "OP" and tok[1] == "^":
            _consume()
            exp = _parse_power()
            try:
                if exp == exp.to_integral_value() and abs(exp) <= Decimal(10000):
                    return CALC_CTX.power(base, exp)
                return Decimal(str(math.pow(float(base), float(exp))))
            except (InvalidOperation, DivisionByZero, Overflow, ValueError, OverflowError):
                raise CalcError("err.overflow")
        return base

    def _parse_unary() -> Decimal:
        tok = _peek()
        if tok is not None and tok[0] == "OP" and tok[1] in ("+", "-"):
            _consume()
            val = _parse_unary()
            return -val if tok[1] == "-" else val
        return _parse_primary()

    def _parse_primary() -> Decimal:
        tok = _peek()
        if tok is None:
            raise CalcError("err.invalid")
        if tok[0] == "NUM":
            _consume()
            try:
                return CALC_CTX.plus(Decimal(tok[1]))
            except InvalidOperation:
                raise CalcError("err.invalid")
        if tok == ("OP", "("):
            _consume()
            val = _parse_expr()
            closing = _peek()
            if closing != ("OP", ")"):
                raise CalcError("err.invalid")
            _consume()
            return val
        raise CalcError("err.invalid")

    result = _parse_expr()
    if idx != len(tokens):
        raise CalcError("err.invalid")
    if result.is_nan():
        raise CalcError("err.undefined")
    if result.is_infinite() or abs(result) > MAX_ABS_DEC:
        raise CalcError("err.overflow")
    return CALC_CTX.plus(result)


class StatisticsEngine:
    """Pure 34-digit Decimal dataset engine for Windows 7 Statistics mode (Alt+4)."""

    def __init__(self, values: list[Decimal | int | float | str] | None = None) -> None:
        self._values: list[Decimal] = []
        if values:
            for item in values:
                self.add(item)

    def add(self, value: Decimal | int | float | str) -> Decimal:
        try:
            d = value if isinstance(value, Decimal) else Decimal(str(value))
            if d.is_nan() or d.is_infinite():
                raise CalcError("err.invalid")
            d = CALC_CTX.plus(d)
        except InvalidOperation:
            raise CalcError("err.invalid")
        self._values.append(d)
        return d

    def clear(self) -> None:
        self._values.clear()

    def remove_at(self, index: int) -> bool:
        if 0 <= index < len(self._values):
            self._values.pop(index)
            return True
        return False

    def count(self) -> int:
        return len(self._values)

    @property
    def values(self) -> list[Decimal]:
        return list(self._values)

    def sum_x(self) -> Decimal:
        """Σx — Sum of all dataset values."""
        if not self._values:
            raise CalcError("err.invalid")
        total = Decimal(0)
        for v in self._values:
            total = CALC_CTX.add(total, v)
        return total

    def sum_x2(self) -> Decimal:
        """Σx² — Sum of squares of all dataset values."""
        if not self._values:
            raise CalcError("err.invalid")
        total = Decimal(0)
        for v in self._values:
            total = CALC_CTX.add(total, CALC_CTX.multiply(v, v))
        return total

    def mean(self) -> Decimal:
        """x̄ — Arithmetic mean (Σx / n)."""
        n = len(self._values)
        if n == 0:
            raise CalcError("err.invalid")
        return CALC_CTX.divide(self.sum_x(), Decimal(n))

    def mean_sq(self) -> Decimal:
        """x̄² — Mean of squares (Σx² / n, matching Win7 Calculator Statistics mode)."""
        n = len(self._values)
        if n == 0:
            raise CalcError("err.invalid")
        return CALC_CTX.divide(self.sum_x2(), Decimal(n))

    def _sum_squared_deviations(self) -> Decimal:
        mu = self.mean()
        acc = Decimal(0)
        for v in self._values:
            diff = CALC_CTX.subtract(v, mu)
            acc = CALC_CTX.add(acc, CALC_CTX.multiply(diff, diff))
        return acc

    def stdev_pop(self) -> Decimal:
        """σn — Population standard deviation sqrt(Σ(x - x̄)² / n)."""
        n = len(self._values)
        if n == 0:
            raise CalcError("err.invalid")
        if n == 1:
            return Decimal(0)
        var = CALC_CTX.divide(self._sum_squared_deviations(), Decimal(n))
        return CALC_CTX.sqrt(var)

    def stdev_sample(self) -> Decimal:
        """σn-1 — Sample standard deviation sqrt(Σ(x - x̄)² / (n - 1))."""
        n = len(self._values)
        if n < 2:
            raise CalcError("err.invalid")
        var = CALC_CTX.divide(self._sum_squared_deviations(), Decimal(n - 1))
        return CALC_CTX.sqrt(var)


# ---------------------------------------------------------------------------
# Full-Precision Calculator Engine (Standard / Scientific / Programmer / Statistics)
# ---------------------------------------------------------------------------


def _group_digits(s: str, step: int, sep: str) -> str:
    if len(s) <= step:
        return s
    parts: list[str] = []
    i = len(s)
    while i > 0:
        parts.append(s[max(0, i - step) : i])
        i -= step
    return sep.join(reversed(parts))


def _snap_trig_float(x: float) -> Decimal:
    if math.isnan(x):
        raise CalcError("err.undefined")
    if math.isinf(x):
        raise CalcError("err.overflow")
    if abs(x) < 1e-15:
        return Decimal(0)
    # Round to 15 significant digits so sin(30°)=0.5, tan(45°)=1, cos(60°)=0.5
    s = f"{x:.15g}"
    d = Decimal(s)
    if d == 0:
        return Decimal(0)
    return d


# ---------------------------------------------------------------------------
# True 32-Digit Arbitrary-Precision Decimal Transcendental Math (Pure Stdlib)
# ---------------------------------------------------------------------------


def _snap_dec_32(val: Decimal) -> Decimal:
    """Round high-precision 54-digit Decimal cleanly to 32 significant digits."""
    if val.is_nan():
        raise CalcError("err.undefined")
    if val.is_infinite():
        raise CalcError("err.overflow")
    if val.copy_abs() < Decimal("1e-32"):
        return Decimal(0)
    rounded = _SNAP32_CTX.plus(val)
    if rounded == 0:
        return Decimal(0)
    # Normalize trailing fractional zeros without losing integer magnitude
    norm = rounded.normalize(_SNAP32_CTX)
    return Decimal(0) if norm == 0 else norm


def _taylor_sin_50(r: Decimal) -> Decimal:
    """Taylor series for sin(r) with |r| <= pi/4 at 54-digit precision."""
    ctx = _TRIG_CTX
    r2 = ctx.multiply(r, r)
    term = r
    total = r
    eps = Decimal("1e-52")
    n = 1
    while term.copy_abs() > eps and n < 80:
        denom = Decimal((2 * n) * (2 * n + 1))
        term = ctx.divide(ctx.multiply(term.copy_negate(), r2), denom)
        total = ctx.add(total, term)
        n += 1
    return total


def _taylor_cos_50(r: Decimal) -> Decimal:
    """Taylor series for cos(r) with |r| <= pi/4 at 54-digit precision."""
    ctx = _TRIG_CTX
    r2 = ctx.multiply(r, r)
    term = Decimal(1)
    total = Decimal(1)
    eps = Decimal("1e-52")
    n = 1
    while term.copy_abs() > eps and n < 80:
        denom = Decimal((2 * n - 1) * (2 * n))
        term = ctx.divide(ctx.multiply(term.copy_negate(), r2), denom)
        total = ctx.add(total, term)
        n += 1
    return total


def _reduce_radians_quad(rad: Decimal) -> tuple[int, Decimal]:
    """Range-reduce radians modulo pi/2 -> (quadrant 0..3, remainder in [-pi/4, pi/4])."""
    ctx = _TRIG_CTX
    q = ctx.divide(rad, _HALF_PI_50).to_integral_value(rounding=ROUND_HALF_EVEN)
    r = ctx.subtract(rad, ctx.multiply(q, _HALF_PI_50))
    return int(q) % 4, r


def _dec_sin_50(rad: Decimal) -> Decimal:
    quad, r = _reduce_radians_quad(rad)
    if quad == 0:
        return _taylor_sin_50(r)
    if quad == 1:
        return _taylor_cos_50(r)
    if quad == 2:
        return _taylor_sin_50(r).copy_negate()
    return _taylor_cos_50(r).copy_negate()


def _dec_cos_50(rad: Decimal) -> Decimal:
    quad, r = _reduce_radians_quad(rad)
    if quad == 0:
        return _taylor_cos_50(r)
    if quad == 1:
        return _taylor_sin_50(r).copy_negate()
    if quad == 2:
        return _taylor_cos_50(r).copy_negate()
    return _taylor_sin_50(r)


def _dec_atan_50(x: Decimal) -> Decimal:
    """54-digit arctan(x) using reciprocal & half-angle reduction + Taylor series."""
    ctx = _TRIG_CTX
    if x == 0:
        return Decimal(0)
    sign = Decimal(-1) if x < 0 else Decimal(1)
    ax = x.copy_abs()
    if ax > Decimal("1e50"):
        return ctx.multiply(sign, _HALF_PI_50)
    inverted = False
    if ax > Decimal(1):
        ax = ctx.divide(Decimal(1), ax)
        inverted = True
    # Half-angle reduction: atan(t) = 2 * atan(t / (1 + sqrt(1 + t^2))) until t <= 0.2
    halvings = 0
    while ax > Decimal("0.2") and halvings < 6:
        ax = ctx.divide(ax, ctx.add(Decimal(1), ctx.sqrt(ctx.add(Decimal(1), ctx.multiply(ax, ax)))))
        halvings += 1
    x2 = ctx.multiply(ax, ax)
    term = ax
    total = ax
    eps = Decimal("1e-52")
    k = 1
    while term.copy_abs() > eps and k < 120:
        term = ctx.multiply(term.copy_negate(), x2)
        delta = ctx.divide(term, Decimal(2 * k + 1))
        total = ctx.add(total, delta)
        if delta.copy_abs() <= eps:
            break
        k += 1
    if halvings:
        total = ctx.multiply(total, Decimal(1 << halvings))
    if inverted:
        total = ctx.subtract(_HALF_PI_50, total)
    return ctx.multiply(sign, total)


def _dec_asin_50(x: Decimal) -> Decimal:
    ctx = _TRIG_CTX
    if x < Decimal(-1) or x > Decimal(1):
        raise CalcError("err.invalid")
    if x == Decimal(1):
        return _HALF_PI_50
    if x == Decimal(-1):
        return _HALF_PI_50.copy_negate()
    denom = ctx.sqrt(ctx.subtract(Decimal(1), ctx.multiply(x, x)))
    return _dec_atan_50(ctx.divide(x, denom))


def dec_sin(rad: Decimal) -> Decimal:
    """32-digit arbitrary-precision Decimal sin(rad)."""
    return _snap_dec_32(_dec_sin_50(Decimal(rad)))


def dec_cos(rad: Decimal) -> Decimal:
    """32-digit arbitrary-precision Decimal cos(rad)."""
    return _snap_dec_32(_dec_cos_50(Decimal(rad)))


def dec_tan(rad: Decimal) -> Decimal:
    """32-digit arbitrary-precision Decimal tan(rad)."""
    r = Decimal(rad)
    c = _dec_cos_50(r)
    if c.copy_abs() < Decimal("1e-32"):
        raise CalcError("err.invalid")
    return _snap_dec_32(_TRIG_CTX.divide(_dec_sin_50(r), c))


def dec_asin(x: Decimal) -> Decimal:
    """32-digit arbitrary-precision Decimal asin(x) in radians."""
    return _snap_dec_32(_dec_asin_50(Decimal(x)))


def dec_acos(x: Decimal) -> Decimal:
    """32-digit arbitrary-precision Decimal acos(x) in radians."""
    d = Decimal(x)
    if d < Decimal(-1) or d > Decimal(1):
        raise CalcError("err.invalid")
    return _snap_dec_32(_TRIG_CTX.subtract(_HALF_PI_50, _dec_asin_50(d)))


def dec_atan(x: Decimal) -> Decimal:
    """32-digit arbitrary-precision Decimal atan(x) in radians."""
    return _snap_dec_32(_dec_atan_50(Decimal(x)))


def dec_ln(x: Decimal) -> Decimal:
    """32-digit arbitrary-precision Decimal natural logarithm."""
    d = Decimal(x)
    if d <= 0:
        raise CalcError("err.invalid")
    return _snap_dec_32(_TRIG_CTX.ln(d))


def dec_log10(x: Decimal) -> Decimal:
    """32-digit arbitrary-precision Decimal base-10 logarithm."""
    d = Decimal(x)
    if d <= 0:
        raise CalcError("err.invalid")
    return _snap_dec_32(_TRIG_CTX.log10(d))


def dec_exp(x: Decimal) -> Decimal:
    """32-digit arbitrary-precision Decimal exponential e^x."""
    d = Decimal(x)
    if d > Decimal(23050):
        raise CalcError("err.overflow")
    if d < Decimal(-23050):
        return Decimal(0)
    return _snap_dec_32(_TRIG_CTX.exp(d))


def dec_pow(base: Decimal, exp: Decimal) -> Decimal:
    """32-digit arbitrary-precision Decimal power base**exp."""
    a = Decimal(base)
    b = Decimal(exp)
    if a == 0 and b == 0:
        return Decimal(1)
    if a == 0 and b < 0:
        raise CalcError("err.div_zero")
    if a < 0:
        if b != b.to_integral_value():
            raise CalcError("err.invalid")
        bi = int(b)
        res = _TRIG_CTX.power(a.copy_abs(), Decimal(bi))
        if bi % 2 != 0:
            res = res.copy_negate()
        return _snap_dec_32(res)
    return _snap_dec_32(_TRIG_CTX.power(a, b))


# ---------------------------------------------------------------------------
# Windows 7 Calculator Worksheets (Mortgage, Vehicle Lease, Fuel Economy)
# ---------------------------------------------------------------------------


def calc_mortgage_payment(
    purchase_price: Decimal,
    down_payment: Decimal,
    term_years: Decimal,
    annual_rate_pct: Decimal,
) -> dict[str, Decimal]:
    """
    Windows 7 Calculator Mortgage worksheet (exact Decimal amortization):
      monthly = P * r * (1 + r)^n / ((1 + r)^n - 1), where P = price - down, r = apr/1200, n = years*12.
    """
    price = Decimal(purchase_price)
    down = Decimal(down_payment)
    years = Decimal(term_years)
    rate = Decimal(annual_rate_pct)
    if price <= 0 or down < 0 or down > price or years <= 0 or rate < 0:
        raise CalcError("err.invalid")
    principal = CALC_CTX.subtract(price, down)
    n_months = CALC_CTX.multiply(years, Decimal(12))
    if principal == 0:
        zero = Decimal("0.00")
        return {
            "principal": zero,
            "monthly_payment": zero,
            "total_payment": zero,
            "total_interest": zero,
        }
    if rate == 0:
        monthly_raw = CALC_CTX.divide(principal, n_months)
    else:
        r = _TRIG_CTX.divide(rate, Decimal(1200))
        one_plus_r = _TRIG_CTX.add(Decimal(1), r)
        factor = _TRIG_CTX.power(one_plus_r, n_months)
        monthly_raw = _TRIG_CTX.divide(
            _TRIG_CTX.multiply(_TRIG_CTX.multiply(principal, r), factor),
            _TRIG_CTX.subtract(factor, Decimal(1)),
        )
    total_raw = _TRIG_CTX.multiply(monthly_raw, n_months)
    interest_raw = _TRIG_CTX.subtract(total_raw, principal)
    q = Decimal("0.01")
    return {
        "principal": principal.quantize(q, rounding=ROUND_HALF_EVEN),
        "monthly_payment": monthly_raw.quantize(q, rounding=ROUND_HALF_EVEN),
        "total_payment": total_raw.quantize(q, rounding=ROUND_HALF_EVEN),
        "total_interest": max(Decimal("0.00"), interest_raw.quantize(q, rounding=ROUND_HALF_EVEN)),
    }


def calc_vehicle_lease(
    lease_value: Decimal,
    residual_value: Decimal,
    lease_period_months: Decimal,
    annual_rate_pct: Decimal,
    *,
    fees: Decimal = Decimal(0),
) -> dict[str, Decimal]:
    """
    Windows 7 Calculator Vehicle Lease worksheet:
      depreciation = (cap_cost - residual) / months
      finance      = (cap_cost + residual) * (annual_rate_pct / 2400)
      monthly      = depreciation + finance
    """
    val = Decimal(lease_value)
    res = Decimal(residual_value)
    months = Decimal(lease_period_months)
    rate = Decimal(annual_rate_pct)
    fee = Decimal(fees)
    if val <= 0 or res < 0 or months <= 0 or rate < 0 or fee < 0:
        raise CalcError("err.invalid")
    cap_cost = _TRIG_CTX.add(val, fee)
    if res > cap_cost:
        raise CalcError("err.invalid")
    depreciation = _TRIG_CTX.divide(_TRIG_CTX.subtract(cap_cost, res), months)
    money_factor = _TRIG_CTX.divide(rate, Decimal(2400))
    finance = _TRIG_CTX.multiply(_TRIG_CTX.add(cap_cost, res), money_factor)
    monthly = _TRIG_CTX.add(depreciation, finance)
    total = _TRIG_CTX.multiply(monthly, months)
    q = Decimal("0.01")
    return {
        "monthly_payment": monthly.quantize(q, rounding=ROUND_HALF_EVEN),
        "depreciation_monthly": depreciation.quantize(q, rounding=ROUND_HALF_EVEN),
        "finance_monthly": finance.quantize(q, rounding=ROUND_HALF_EVEN),
        "total_payment": total.quantize(q, rounding=ROUND_HALF_EVEN),
    }


def calc_fuel_economy(
    distance: Decimal,
    fuel_used: Decimal,
    *,
    mode: str = "mpg",
) -> Decimal:
    """
    Windows 7 Calculator Fuel Economy worksheet:
      - mode='mpg':  miles / gallons
      - mode='l100': (liters / kilometers) * 100
    """
    dist = Decimal(distance)
    fuel = Decimal(fuel_used)
    if dist <= 0 or fuel <= 0:
        raise CalcError("err.invalid")
    if mode == "l100":
        raw = _TRIG_CTX.multiply(_TRIG_CTX.divide(fuel, dist), Decimal(100))
    elif mode == "mpg":
        raw = _TRIG_CTX.divide(dist, fuel)
    else:
        raise CalcError("err.invalid")
    return _snap_dec_32(raw)


class CalcEngine:
    """Windows 7 Ultimate calc.exe compatible engine."""

    SCI_PRECEDENCE: dict[str, int] = {
        "+": 1,
        "-": 1,
        "*": 2,
        "/": 2,
        "Mod": 2,
        "pow": 3,
        "yroot": 3,
    }

    PROG_PRECEDENCE: dict[str, int] = {
        "Or": 1,
        "Xor": 1,
        "And": 2,
        "+": 3,
        "-": 3,
        "*": 4,
        "/": 4,
        "Mod": 4,
        "Lsh": 4,
        "Rsh": 4,
    }

    OP_SYMBOLS: dict[str, str] = {
        "+": "+",
        "-": "−",
        "*": "×",
        "/": "÷",
        "Mod": "Mod",
        "pow": "^",
        "yroot": "yroot",
        "And": "And",
        "Or": "Or",
        "Xor": "Xor",
        "Lsh": "Lsh",
        "Rsh": "Rsh",
    }

    def __init__(self) -> None:
        self.mode: str = "standard"  # standard | scientific | programmer | statistics
        self.angle_mode: str = "deg"  # deg | rad | grad
        self.inv_mode: bool = False
        self.fe_mode: bool = False
        self.digit_grouping: bool = True

        self.prog_base: int = 10  # 16 | 10 | 8 | 2
        self.prog_bits: int = 64  # 64 | 32 | 16 | 8
        self.stats = StatisticsEngine()

        self.memory: Decimal | None = None
        self.error_key: str | None = None

        self.current_dec: Decimal = Decimal(0)
        self.current_int: int = 0
        self.entry_str: str = "0"
        self.typing: bool = False
        self.exp_entering: bool = False

        # Frame stack for parentheses + precedence:
        # Each frame: {"vals": [...], "ops": [...], "tokens": [...]}
        self.frames: list[dict[str, list[Any]]] = [{"vals": [], "ops": [], "tokens": []}]
        self.current_token: str | None = None
        self.history_text: str = ""
        self.history_entries: list[tuple[str, str]] = []
        self.just_evaluated: bool = False
        self.last_op: str | None = None
        self.last_rhs_dec: Decimal = Decimal(0)
        self.last_rhs_int: int = 0

    # --- Programmer Bit Width Helpers ---

    def _bit_mask(self, bits: int | None = None) -> int:
        b = self.prog_bits if bits is None else bits
        return (1 << b) - 1

    def _to_signed(self, val: int, bits: int | None = None) -> int:
        b = self.prog_bits if bits is None else bits
        u = val & ((1 << b) - 1)
        sign_bit = 1 << (b - 1)
        return u - (1 << b) if (u & sign_bit) else u

    def get_unsigned_int(self) -> int:
        return self.current_int & self._bit_mask()

    def _check_dec_range(self, d: Decimal) -> Decimal:
        if d.is_nan():
            raise CalcError("err.undefined")
        if d.is_infinite():
            raise CalcError("err.overflow")
        if d == 0:
            return Decimal(0)
        av = abs(d)
        if av > MAX_ABS_DEC:
            raise CalcError("err.overflow")
        if av < MIN_POS_DEC:
            return Decimal(0)
        return CALC_CTX.plus(d)

    def _sync_entry_to_value(self) -> None:
        if not self.typing:
            return
        if self.mode == "programmer":
            raw = self.entry_str.strip()
            if not raw or raw in ("-", "-0"):
                self.current_int = 0
                return
            try:
                v = int(raw, self.prog_base)
            except ValueError:
                v = 0
            self.current_int = self._to_signed(v)
        else:
            raw = self.entry_str.strip()
            if raw.endswith(("e", "e+", "e-")):
                raw = raw + "0"
            if raw in ("", "-", ".", "-."):
                self.current_dec = Decimal(0)
                return
            try:
                self.current_dec = self._check_dec_range(Decimal(raw))
            except (InvalidOperation, CalcError):
                self.current_dec = Decimal(0)

    def _current_val(self) -> Any:
        self._sync_entry_to_value()
        return self.current_int if self.mode == "programmer" else self.current_dec

    def _set_current_val(self, val: Any) -> None:
        if self.mode == "programmer":
            self.current_int = self._to_signed(int(val))
            self.current_dec = Decimal(self.current_int)
        else:
            self.current_dec = self._check_dec_range(Decimal(val))
        self.typing = False
        self.exp_entering = False
        self.entry_str = "0"

    def _format_token_val(self, val: Any) -> str:
        if self.mode == "programmer":
            return self._format_prog_value(int(val), grouped=False)
        return self._format_dec_value(Decimal(val), grouped=False)

    def _rebuild_history(self) -> str:
        parts: list[str] = []
        for idx, fr in enumerate(self.frames):
            if idx > 0:
                parts.append("(")
            parts.extend(fr["tokens"])
        if self.current_token is not None:
            parts.append(self.current_token)
        text = " ".join(parts)
        text = text.replace("( ", "(").replace(" )", ")")
        return text

    # --- Mode & Settings Switching ---

    def set_mode(self, new_mode: str) -> None:
        if new_mode not in VALID_MODES:
            return
        if new_mode == self.mode:
            return
        self._sync_entry_to_value()
        old_mode = self.mode
        if self.error_key is not None:
            self.clear_all()
            self.mode = new_mode
            return
        if old_mode == "programmer":
            carried = Decimal(self.current_int)
            self.clear_all()
            self.mode = new_mode
            self.current_dec = carried
        elif new_mode == "programmer":
            try:
                carried_i = int(self.current_dec)
            except Exception:
                carried_i = 0
            self.clear_all()
            self.mode = new_mode
            self.current_int = self._to_signed(carried_i)
            self.current_dec = Decimal(self.current_int)
        else:
            carried = self.current_dec
            self.clear_all()
            self.mode = new_mode
            self.current_dec = carried
        self.inv_mode = False
        if new_mode != "scientific":
            self.fe_mode = False

    def set_prog_base(self, base: int) -> None:
        if base not in (16, 10, 8, 2):
            return
        self._sync_entry_to_value()
        self.prog_base = base
        self.typing = False
        self.entry_str = "0"

    def set_prog_bits(self, bits: int) -> None:
        if bits not in (64, 32, 16, 8):
            return
        self._sync_entry_to_value()
        self.prog_bits = bits
        self.current_int = self._to_signed(self.current_int, bits)
        self.current_dec = Decimal(self.current_int)
        self.typing = False
        self.entry_str = "0"

    def toggle_bit(self, bit_idx: int) -> None:
        if self.mode != "programmer" or not (0 <= bit_idx < self.prog_bits):
            return
        if self.error_key is not None:
            self.clear_all()
        self._sync_entry_to_value()
        u = self.current_int & self._bit_mask()
        u ^= 1 << bit_idx
        self.current_int = self._to_signed(u)
        self.current_dec = Decimal(self.current_int)
        self.typing = False
        self.current_token = None
        if self.just_evaluated:
            self.history_text = ""
            self.just_evaluated = False

    # --- Display Formatting ---

    def _format_prog_value(self, val: int, grouped: bool) -> str:
        if self.prog_base == 10:
            s = str(val)
            if not grouped:
                return s
            neg = s.startswith("-")
            body = s[1:] if neg else s
            return ("-" if neg else "") + _group_digits(body, 3, ",")
        u = val & self._bit_mask()
        if self.prog_base == 16:
            s = format(u, "X")
            return _group_digits(s, 4, " ") if grouped else s
        if self.prog_base == 8:
            s = format(u, "o")
            return _group_digits(s, 3, " ") if grouped else s
        s = format(u, "b")
        return _group_digits(s, 4, " ") if grouped else s

    def _format_dec_value(self, val: Decimal, grouped: bool) -> str:
        if val == 0:
            return "0"
        av = abs(val)
        use_sci = (
            (self.mode == "scientific" and self.fe_mode)
            or av >= Decimal("1e16")
            or av < Decimal("1e-12")
        )
        if use_sci:
            ctx = Context(prec=16, rounding=ROUND_HALF_EVEN)
            v = ctx.plus(val)
            s = format(v, "E")
            mant, _, exp = s.partition("E")
            if "." in mant:
                mant = mant.rstrip("0").rstrip(".")
            exp_i = int(exp)
            sign = "+" if exp_i >= 0 else "-"
            return f"{mant}e{sign}{abs(exp_i)}"
        ctx = Context(prec=16, rounding=ROUND_HALF_EVEN)
        v = ctx.plus(val)
        s = format(v, "f")
        if "." in s:
            s = s.rstrip("0").rstrip(".")
        if s == "-0":
            return "0"
        if not grouped:
            return s
        neg = s.startswith("-")
        body = s[1:] if neg else s
        int_part, dot, frac = body.partition(".")
        return ("-" if neg else "") + _group_digits(int_part, 3, ",") + dot + frac

    def get_display_text(self) -> str:
        if self.error_key is not None:
            return self.error_key
        if self.typing:
            if self.mode == "programmer":
                raw = self.entry_str.upper()
                if not self.digit_grouping:
                    return raw
                if self.prog_base == 10:
                    neg = raw.startswith("-")
                    body = raw[1:] if neg else raw
                    return ("-" if neg else "") + _group_digits(body, 3, ",")
                step = 3 if self.prog_base == 8 else 4
                return _group_digits(raw, step, " ")
            raw = self.entry_str
            if not self.digit_grouping or "e" in raw:
                return raw
            neg = raw.startswith("-")
            body = raw[1:] if neg else raw
            int_part, dot, frac = body.partition(".")
            return ("-" if neg else "") + _group_digits(int_part, 3, ",") + dot + frac
        if self.mode == "programmer":
            return self._format_prog_value(self.current_int, grouped=self.digit_grouping)
        return self._format_dec_value(self.current_dec, grouped=self.digit_grouping)

    def get_copy_text(self) -> str:
        if self.error_key is not None:
            return ""
        self._sync_entry_to_value()
        if self.mode == "programmer":
            return self._format_prog_value(self.current_int, grouped=False)
        return self._format_dec_value(self.current_dec, grouped=False)

    def get_history_text(self) -> str:
        return self.history_text

    def has_memory(self) -> bool:
        return self.memory is not None and self.memory != 0

    def open_paren_count(self) -> int:
        return len(self.frames) - 1

    # --- Basic Clear & Entry Actions ---

    def clear_all(self) -> None:
        self.error_key = None
        self.current_dec = Decimal(0)
        self.current_int = 0
        self.entry_str = "0"
        self.typing = False
        self.exp_entering = False
        self.frames = [{"vals": [], "ops": [], "tokens": []}]
        self.current_token = None
        self.history_text = ""
        self.just_evaluated = False
        self.last_op = None
        self.last_rhs_dec = Decimal(0)
        self.last_rhs_int = 0

    def clear_entry(self) -> None:
        if self.error_key is not None:
            self.clear_all()
            return
        self.current_dec = Decimal(0)
        self.current_int = 0
        self.entry_str = "0"
        self.typing = False
        self.exp_entering = False
        self.current_token = None
        if self.just_evaluated:
            self.history_text = ""
            self.just_evaluated = False
        else:
            self.history_text = self._rebuild_history()

    def clear_history_only(self) -> None:
        self.history_text = ""
        self.history_entries.clear()

    def _record_history_entry(self, expr: str) -> None:
        res_txt = self.get_display_text()
        if expr and res_txt:
            self.history_entries.append((expr, res_txt))
            if len(self.history_entries) > 50:
                del self.history_entries[:-50]

    def get_history_entries(self) -> list[tuple[str, str]]:
        return list(self.history_entries)

    def input_digit(self, ch: str) -> None:
        ch = ch.upper()
        if self.error_key is not None:
            self.clear_all()
        if self.just_evaluated:
            self.history_text = ""
            self.just_evaluated = False
            self.current_token = None

        if self.mode == "programmer":
            valid_digits = "0123456789ABCDEF"[: self.prog_base]
            if ch not in valid_digits:
                return
            if not self.typing:
                self.entry_str = ch
                self.typing = True
                self.current_token = None
            else:
                if self.entry_str == "0":
                    candidate = ch
                elif self.entry_str == "-0":
                    candidate = "-" + ch
                else:
                    candidate = self.entry_str + ch
                # Enforce active word bit width while typing
                try:
                    val = int(candidate, self.prog_base)
                except ValueError:
                    return
                if self.prog_base == 10:
                    max_s = (1 << (self.prog_bits - 1)) - 1
                    min_s = -(1 << (self.prog_bits - 1))
                    if val > max_s or val < min_s:
                        return
                else:
                    if val > self._bit_mask():
                        return
                self.entry_str = candidate
            self._sync_entry_to_value()
            self.history_text = self._rebuild_history()
            return

        if ch not in "0123456789":
            return
        if not self.typing:
            self.entry_str = ch
            self.typing = True
            self.exp_entering = False
            self.current_token = None
        elif self.exp_entering:
            mant, _, exp_part = self.entry_str.partition("e")
            sign = exp_part[:1] if exp_part[:1] in ("+", "-") else "+"
            digits = exp_part[1:] if exp_part[:1] in ("+", "-") else exp_part
            if digits == "0":
                digits = ch
            elif len(digits) < 4:
                digits += ch
            self.entry_str = f"{mant}e{sign}{digits}"
        else:
            digits_only = self.entry_str.lstrip("-").replace(".", "")
            if len(digits_only) >= 32:
                return
            if self.entry_str == "0":
                self.entry_str = ch
            elif self.entry_str == "-0":
                self.entry_str = "-" + ch
            else:
                self.entry_str += ch
        self._sync_entry_to_value()
        self.history_text = self._rebuild_history()

    def input_decimal_point(self) -> None:
        if self.mode == "programmer":
            return
        if self.error_key is not None:
            self.clear_all()
        if self.just_evaluated:
            self.history_text = ""
            self.just_evaluated = False
            self.current_token = None
        if self.exp_entering:
            return
        if not self.typing:
            self.entry_str = "0."
            self.typing = True
            self.current_token = None
        elif "." not in self.entry_str:
            self.entry_str += "."
        self._sync_entry_to_value()
        self.history_text = self._rebuild_history()

    def input_exp(self) -> None:
        if self.mode != "scientific":
            return
        if self.error_key is not None:
            self.clear_all()
        if self.just_evaluated:
            self.history_text = ""
            self.just_evaluated = False
            self.current_token = None
        if not self.typing:
            base = self._format_dec_value(self.current_dec, grouped=False)
            if "e" in base:
                return
            self.entry_str = base + "e+0"
            self.typing = True
            self.exp_entering = True
        elif not self.exp_entering and "e" not in self.entry_str:
            self.entry_str = self.entry_str.rstrip(".") + "e+0"
            self.exp_entering = True
        self._sync_entry_to_value()

    def backspace(self) -> None:
        if self.error_key is not None:
            self.clear_all()
            return
        if not self.typing:
            return
        if self.exp_entering:
            mant, _, exp_part = self.entry_str.partition("e")
            sign = exp_part[:1] if exp_part[:1] in ("+", "-") else "+"
            digits = exp_part[1:] if exp_part[:1] in ("+", "-") else exp_part
            if len(digits) > 1:
                self.entry_str = f"{mant}e{sign}{digits[:-1]}"
            elif digits != "0":
                self.entry_str = f"{mant}e{sign}0"
            else:
                self.entry_str = mant
                self.exp_entering = False
        else:
            self.entry_str = self.entry_str[:-1]
            if self.entry_str in ("", "-"):
                self.entry_str = "0"
        self._sync_entry_to_value()

    def negate(self) -> None:
        if self.error_key is not None:
            return
        if self.typing and self.exp_entering:
            mant, _, exp_part = self.entry_str.partition("e")
            if exp_part.startswith("+"):
                self.entry_str = f"{mant}e-{exp_part[1:]}"
            elif exp_part.startswith("-"):
                self.entry_str = f"{mant}e+{exp_part[1:]}"
            self._sync_entry_to_value()
            return
        if self.mode == "programmer":
            if self.prog_base == 10:
                if self.typing:
                    if self.entry_str == "0":
                        self.entry_str = "-0"
                    elif self.entry_str == "-0":
                        self.entry_str = "0"
                    elif self.entry_str.startswith("-"):
                        pos_part = self.entry_str[1:]
                        max_s = (1 << (self.prog_bits - 1)) - 1
                        try:
                            if int(pos_part, 10) <= max_s:
                                self.entry_str = pos_part
                        except ValueError:
                            pass
                    else:
                        self.entry_str = "-" + self.entry_str
                    self._sync_entry_to_value()
                    self.current_dec = Decimal(self.current_int)
                    return
                if self.current_int == 0:
                    if self.just_evaluated:
                        self.history_text = ""
                        self.just_evaluated = False
                    self.entry_str = "-0"
                    self.typing = True
                    self.current_token = None
                    self._sync_entry_to_value()
                    return
            self._sync_entry_to_value()
            self.current_int = self._to_signed(-self.current_int)
            self.current_dec = Decimal(self.current_int)
            self.typing = False
            self.entry_str = "0"
            return
        if self.typing:
            if self.entry_str != "0":
                if self.entry_str.startswith("-"):
                    self.entry_str = self.entry_str[1:]
                else:
                    self.entry_str = "-" + self.entry_str
            self._sync_entry_to_value()
        else:
            self.current_dec = -self.current_dec if self.current_dec != 0 else Decimal(0)
            if self.current_token is not None:
                self.current_token = f"negate({self.current_token})"
                self.history_text = self._rebuild_history()

    # --- Binary Operations & Precedence ---

    def _op_prec(self, op: str) -> int:
        if self.mode == "standard":
            return 1
        if self.mode == "programmer":
            return self.PROG_PRECEDENCE.get(op, 1)
        return self.SCI_PRECEDENCE.get(op, 1)

    def _apply_binary_dec(self, op: str, a: Decimal, b: Decimal) -> Decimal:
        try:
            if op == "+":
                return self._check_dec_range(CALC_CTX.add(a, b))
            if op == "-":
                return self._check_dec_range(CALC_CTX.subtract(a, b))
            if op == "*":
                return self._check_dec_range(CALC_CTX.multiply(a, b))
            if op == "/":
                if b == 0:
                    raise CalcError("err.undefined" if a == 0 else "err.div_zero")
                return self._check_dec_range(CALC_CTX.divide(a, b))
            if op == "Mod":
                if b == 0:
                    raise CalcError("err.div_zero")
                return self._check_dec_range(CALC_CTX.remainder(a, b))
            if op == "pow":
                return self._check_dec_range(dec_pow(a, b))
            if op == "yroot":
                if b == 0:
                    raise CalcError("err.invalid")
                if a < 0:
                    if b == b.to_integral_value() and int(b) % 2 != 0:
                        res = -dec_pow(abs(a), _TRIG_CTX.divide(Decimal(1), b))
                        return self._check_dec_range(res)
                    raise CalcError("err.invalid")
                if a == 0 and b < 0:
                    raise CalcError("err.div_zero")
                return self._check_dec_range(dec_pow(a, _TRIG_CTX.divide(Decimal(1), b)))
        except DivisionByZero as exc:
            raise CalcError("err.div_zero") from exc
        except Overflow as exc:
            raise CalcError("err.overflow") from exc
        except (InvalidOperation, ValueError, OverflowError) as exc:
            raise CalcError("err.invalid") from exc
        raise CalcError("err.invalid")

    def _apply_binary_prog(self, op: str, a: int, b: int) -> int:
        if op == "+":
            return self._to_signed(a + b)
        if op == "-":
            return self._to_signed(a - b)
        if op == "*":
            return self._to_signed(a * b)
        if op == "/":
            if b == 0:
                raise CalcError("err.div_zero")
            # Truncate toward zero (C / Windows 7 calc.exe behavior)
            q = abs(a) // abs(b)
            if (a < 0) ^ (b < 0):
                q = -q
            return self._to_signed(q)
        if op == "Mod":
            if b == 0:
                raise CalcError("err.div_zero")
            r = abs(a) % abs(b)
            if a < 0:
                r = -r
            return self._to_signed(r)
        if op == "And":
            return self._to_signed((a & self._bit_mask()) & (b & self._bit_mask()))
        if op == "Or":
            return self._to_signed((a & self._bit_mask()) | (b & self._bit_mask()))
        if op == "Xor":
            return self._to_signed((a & self._bit_mask()) ^ (b & self._bit_mask()))
        if op == "Lsh":
            if b < 0 or b >= self.prog_bits:
                return 0
            return self._to_signed((a & self._bit_mask()) << b)
        if op == "Rsh":
            if b < 0:
                return 0
            if b >= self.prog_bits:
                return -1 if a < 0 else 0
            return self._to_signed(a >> b)
        raise CalcError("err.invalid")

    def _collapse_frame(self, frame: dict[str, list[Any]], min_prec: int) -> Any:
        vals = frame["vals"]
        ops = frame["ops"]
        while ops and len(vals) >= 2 and self._op_prec(ops[-1]) >= min_prec:
            op = ops.pop()
            rhs = vals.pop()
            lhs = vals.pop()
            if self.mode == "programmer":
                res = self._apply_binary_prog(op, int(lhs), int(rhs))
            else:
                res = self._apply_binary_dec(op, Decimal(lhs), Decimal(rhs))
            vals.append(res)
        return vals[-1] if vals else (0 if self.mode == "programmer" else Decimal(0))

    def input_operator(self, op: str) -> None:
        if self.error_key is not None:
            return
        try:
            self._sync_entry_to_value()
            if self.just_evaluated:
                self.frames = [{"vals": [], "ops": [], "tokens": []}]
                self.current_token = None
                self.just_evaluated = False

            frame = self.frames[-1]
            sym = self.OP_SYMBOLS.get(op, op)

            # Replacing an already-pending operator when user hasn't entered a new number yet
            if (
                not self.typing
                and self.current_token is None
                and frame["ops"]
                and len(frame["vals"]) == len(frame["ops"])
            ):
                frame["ops"][-1] = op
                if frame["tokens"]:
                    frame["tokens"][-1] = sym
                self.history_text = self._rebuild_history()
                return

            val = self._current_val()
            tok = self.current_token if self.current_token is not None else self._format_token_val(val)
            frame["vals"].append(val)
            frame["tokens"].append(tok)
            self.current_token = None

            res = self._collapse_frame(frame, self._op_prec(op))
            self._set_current_val(res)

            frame["ops"].append(op)
            frame["tokens"].append(sym)
            self.history_text = self._rebuild_history()
        except CalcError as err:
            self.error_key = err.key

    def input_open_paren(self) -> None:
        if self.mode == "standard" or self.error_key is not None:
            return
        if len(self.frames) >= 26:
            return
        if self.just_evaluated:
            self.clear_all()
        self.frames.append({"vals": [], "ops": [], "tokens": []})
        self.typing = False
        self.exp_entering = False
        self.entry_str = "0"
        self.current_token = None
        self.current_dec = Decimal(0)
        self.current_int = 0
        self.history_text = self._rebuild_history()

    def input_close_paren(self) -> None:
        if self.mode == "standard" or self.error_key is not None:
            return
        if len(self.frames) <= 1:
            return
        try:
            self._sync_entry_to_value()
            frame = self.frames.pop()
            val = self._current_val()
            tok = self.current_token if self.current_token is not None else self._format_token_val(val)
            frame["vals"].append(val)
            frame["tokens"].append(tok)
            res = self._collapse_frame(frame, 0)
            inner_str = " ".join(frame["tokens"]).replace("( ", "(").replace(" )", ")")
            self._set_current_val(res)
            self.current_token = f"({inner_str})"
            self.history_text = self._rebuild_history()
        except CalcError as err:
            self.error_key = err.key

    def evaluate(self) -> None:
        if self.error_key is not None:
            return
        try:
            self._sync_entry_to_value()

            # Repeated '=' repeats last binary operation (classic Win7 calc.exe behavior)
            if self.just_evaluated and self.last_op is not None:
                cur = self._current_val()
                sym = self.OP_SYMBOLS.get(self.last_op, self.last_op)
                if self.mode == "programmer":
                    lhs_s = self._format_prog_value(int(cur), grouped=False)
                    rhs_s = self._format_prog_value(self.last_rhs_int, grouped=False)
                    res = self._apply_binary_prog(self.last_op, int(cur), self.last_rhs_int)
                    self._set_current_val(res)
                else:
                    lhs_s = self._format_dec_value(Decimal(cur), grouped=False)
                    rhs_s = self._format_dec_value(self.last_rhs_dec, grouped=False)
                    res = self._apply_binary_dec(self.last_op, Decimal(cur), self.last_rhs_dec)
                    self._set_current_val(res)
                self.history_text = f"{lhs_s} {sym} {rhs_s} ="
                self._record_history_entry(self.history_text)
                return

            # Auto-close any open parentheses
            while len(self.frames) > 1:
                self.input_close_paren()
                if self.error_key is not None:
                    return

            frame = self.frames[0]
            if not frame["ops"]:
                cur = self._current_val()
                tok = self.current_token if self.current_token is not None else self._format_token_val(cur)
                self.history_text = f"{tok} ="
                self._record_history_entry(self.history_text)
                self.typing = False
                self.exp_entering = False
                self.current_token = None
                self.just_evaluated = True
                return

            rhs = self._current_val()
            tok = self.current_token if self.current_token is not None else self._format_token_val(rhs)
            self.last_op = frame["ops"][-1]
            if self.mode == "programmer":
                self.last_rhs_int = int(rhs)
            else:
                self.last_rhs_dec = Decimal(rhs)

            frame["vals"].append(rhs)
            frame["tokens"].append(tok)
            expr_str = " ".join(frame["tokens"]).replace("( ", "(").replace(" )", ")")
            res = self._collapse_frame(frame, 0)

            self.frames = [{"vals": [], "ops": [], "tokens": []}]
            self.current_token = None
            self._set_current_val(res)
            self.history_text = f"{expr_str} ="
            self._record_history_entry(self.history_text)
            self.just_evaluated = True
        except CalcError as err:
            self.error_key = err.key

    # --- Percent & Unary Functions ---

    def percent(self) -> None:
        if self.mode == "programmer" or self.error_key is not None:
            return
        try:
            self._sync_entry_to_value()
            frame = self.frames[-1]
            if not frame["ops"] or not frame["vals"]:
                self._set_current_val(Decimal(0))
                self.current_token = "0"
                self.history_text = self._rebuild_history()
                return
            op = frame["ops"][-1]
            base = Decimal(frame["vals"][-1])
            cur = self.current_dec
            if op in ("+", "-"):
                res = self._check_dec_range(CALC_CTX.divide(CALC_CTX.multiply(base, cur), Decimal(100)))
            else:
                res = self._check_dec_range(CALC_CTX.divide(cur, Decimal(100)))
            self._set_current_val(res)
            self.current_token = self._format_dec_value(res, grouped=False)
            self.history_text = self._rebuild_history()
        except CalcError as err:
            self.error_key = err.key

    def apply_unary(self, fn: str) -> None:
        if self.error_key is not None:
            return
        try:
            self._sync_entry_to_value()
            if self.just_evaluated:
                self.history_text = ""
                self.just_evaluated = False
                self.current_token = None

            if self.mode == "programmer":
                u = self.current_int & self._bit_mask()
                b = self.prog_bits
                src_tok = self.current_token or self._format_prog_value(self.current_int, grouped=False)
                if fn == "Not":
                    res = self._to_signed(~self.current_int)
                    label = f"Not({src_tok})"
                elif fn == "RoL":
                    rot = ((u << 1) | (u >> (b - 1))) & self._bit_mask()
                    res = self._to_signed(rot)
                    label = f"RoL({src_tok})"
                elif fn == "RoR":
                    rot = ((u >> 1) | ((u & 1) << (b - 1))) & self._bit_mask()
                    res = self._to_signed(rot)
                    label = f"RoR({src_tok})"
                else:
                    return
                self._set_current_val(res)
                self.current_token = label
                self.history_text = self._rebuild_history()
                return

            x = self.current_dec
            src_tok = self.current_token or self._format_dec_value(x, grouped=False)
            inv = self.inv_mode
            res: Decimal
            label: str

            if fn == "sqrt":
                if x < 0:
                    raise CalcError("err.invalid")
                res = self._check_dec_range(CALC_CTX.sqrt(x))
                label = f"√({src_tok})"
            elif fn == "recip":
                if x == 0:
                    raise CalcError("err.div_zero")
                res = self._check_dec_range(CALC_CTX.divide(Decimal(1), x))
                label = f"1/({src_tok})"
            elif fn == "sqr":
                res = self._check_dec_range(CALC_CTX.multiply(x, x))
                label = f"sqr({src_tok})"
            elif fn == "cube":
                res = self._check_dec_range(CALC_CTX.multiply(CALC_CTX.multiply(x, x), x))
                label = f"cube({src_tok})"
            elif fn == "cbrt":
                if x < 0:
                    res = -self._check_dec_range(CALC_CTX.power(abs(x), CALC_CTX.divide(Decimal(1), Decimal(3))))
                elif x == 0:
                    res = Decimal(0)
                else:
                    res = self._check_dec_range(CALC_CTX.power(x, CALC_CTX.divide(Decimal(1), Decimal(3))))
                label = f"cuberoot({src_tok})"
            elif fn == "fact":
                if x < 0 and x == x.to_integral_value():
                    raise CalcError("err.invalid")
                if x == x.to_integral_value():
                    n = int(x)
                    if n > 1000:
                        raise CalcError("err.overflow")
                    res = self._check_dec_range(Decimal(math.factorial(n)))
                else:
                    if x > Decimal(170):
                        raise CalcError("err.overflow")
                    if x < Decimal(-170):
                        raise CalcError("err.invalid")
                    fx = float(x)
                    res = _snap_trig_float(math.gamma(fx + 1.0))
                label = f"fact({src_tok})"
            elif fn == "ln":
                if inv:
                    res = self._check_dec_range(dec_exp(x))
                    label = f"e^({src_tok})"
                else:
                    res = self._check_dec_range(dec_ln(x))
                    label = f"ln({src_tok})"
            elif fn == "log":
                res = self._check_dec_range(dec_log10(x))
                label = f"log({src_tok})"
            elif fn == "pow10":
                if inv:
                    res = self._check_dec_range(dec_pow(Decimal(2), x))
                    label = f"2^({src_tok})"
                else:
                    res = self._check_dec_range(dec_pow(Decimal(10), x))
                    label = f"10^({src_tok})"
            elif fn == "int":
                if inv:
                    res = self._check_dec_range(x - x.to_integral_value(rounding="ROUND_DOWN"))
                    label = f"frac({src_tok})"
                else:
                    res = x.to_integral_value(rounding="ROUND_DOWN")
                    label = f"int({src_tok})"
            elif fn == "dms":
                sign = Decimal(-1) if x < 0 else Decimal(1)
                ax = abs(x)
                if inv:
                    d_i = ax.to_integral_value(rounding="ROUND_DOWN")
                    rem = CALC_CTX.multiply(CALC_CTX.subtract(ax, d_i), Decimal(100))
                    m_i = rem.to_integral_value(rounding="ROUND_DOWN")
                    s_f = CALC_CTX.multiply(CALC_CTX.subtract(rem, m_i), Decimal(100))
                    deg_val = CALC_CTX.multiply(
                        sign,
                        CALC_CTX.add(
                            CALC_CTX.add(d_i, CALC_CTX.divide(m_i, Decimal(60))),
                            CALC_CTX.divide(s_f, Decimal(3600)),
                        ),
                    )
                    res = self._check_dec_range(deg_val)
                    label = f"degrees({src_tok})"
                else:
                    d_i = ax.to_integral_value(rounding="ROUND_DOWN")
                    m_full = CALC_CTX.multiply(CALC_CTX.subtract(ax, d_i), Decimal(60))
                    m_i = m_full.to_integral_value(rounding="ROUND_DOWN")
                    s_f = CALC_CTX.multiply(CALC_CTX.subtract(m_full, m_i), Decimal(60))
                    if s_f >= Decimal(60):
                        s_f = CALC_CTX.subtract(s_f, Decimal(60))
                        m_i = CALC_CTX.add(m_i, Decimal(1))
                    if m_i >= Decimal(60):
                        m_i = CALC_CTX.subtract(m_i, Decimal(60))
                        d_i = CALC_CTX.add(d_i, Decimal(1))
                    dms_val = CALC_CTX.multiply(
                        sign,
                        CALC_CTX.add(
                            CALC_CTX.add(d_i, CALC_CTX.divide(m_i, Decimal(100))),
                            CALC_CTX.divide(s_f, Decimal(10000)),
                        ),
                    )
                    res = self._check_dec_range(dms_val)
                    label = f"dms({src_tok})"
            elif fn in ("sin", "cos", "tan"):
                if inv:
                    if fn == "sin":
                        rad50 = _dec_asin_50(x)
                        label = f"sin⁻¹({src_tok})"
                    elif fn == "cos":
                        if x < Decimal(-1) or x > Decimal(1):
                            raise CalcError("err.invalid")
                        rad50 = _TRIG_CTX.subtract(_HALF_PI_50, _dec_asin_50(x))
                        label = f"cos⁻¹({src_tok})"
                    else:
                        rad50 = _dec_atan_50(x)
                        label = f"tan⁻¹({src_tok})"
                    if self.angle_mode == "deg":
                        out50 = _TRIG_CTX.divide(_TRIG_CTX.multiply(rad50, Decimal(180)), _PI_50)
                    elif self.angle_mode == "grad":
                        out50 = _TRIG_CTX.divide(_TRIG_CTX.multiply(rad50, Decimal(200)), _PI_50)
                    else:
                        out50 = rad50
                    res = _snap_dec_32(out50)
                else:
                    # Pure 54-digit Decimal range reduction & Taylor series (32-digit output)
                    if self.angle_mode == "deg":
                        rem = _TRIG_CTX.remainder(x, Decimal(360))
                        if rem < 0:
                            rem = _TRIG_CTX.add(rem, Decimal(360))
                        if fn == "tan" and (
                            abs(_TRIG_CTX.subtract(rem, Decimal(90))) < Decimal("1e-30")
                            or abs(_TRIG_CTX.subtract(rem, Decimal(270))) < Decimal("1e-30")
                        ):
                            raise CalcError("err.invalid")
                        rad50 = _TRIG_CTX.divide(_TRIG_CTX.multiply(rem, _PI_50), Decimal(180))
                    elif self.angle_mode == "grad":
                        rem = _TRIG_CTX.remainder(x, Decimal(400))
                        if rem < 0:
                            rem = _TRIG_CTX.add(rem, Decimal(400))
                        if fn == "tan" and (
                            abs(_TRIG_CTX.subtract(rem, Decimal(100))) < Decimal("1e-30")
                            or abs(_TRIG_CTX.subtract(rem, Decimal(300))) < Decimal("1e-30")
                        ):
                            raise CalcError("err.invalid")
                        rad50 = _TRIG_CTX.divide(_TRIG_CTX.multiply(rem, _PI_50), Decimal(200))
                    else:
                        rad50 = x
                    if fn == "sin":
                        res = dec_sin(rad50)
                    elif fn == "cos":
                        res = dec_cos(rad50)
                    else:
                        res = dec_tan(rad50)
                    label = f"{fn}({src_tok})"
            elif fn in ("sinh", "cosh", "tanh"):
                try:
                    if inv:
                        if fn == "sinh":
                            if abs(x) > Decimal("1e150"):
                                ln_val = _TRIG_CTX.add(_TRIG_CTX.ln(abs(x)), _TRIG_CTX.ln(Decimal(2)))
                                res = self._check_dec_range(_snap_dec_32(-ln_val if x < 0 else ln_val))
                            else:
                                inner = _TRIG_CTX.add(
                                    abs(x),
                                    _TRIG_CTX.sqrt(_TRIG_CTX.add(_TRIG_CTX.multiply(x, x), Decimal(1))),
                                )
                                lv = _TRIG_CTX.ln(inner)
                                res = self._check_dec_range(_snap_dec_32(-lv if x < 0 else lv))
                            label = f"sinh⁻¹({src_tok})"
                        elif fn == "cosh":
                            if x < Decimal(1):
                                raise CalcError("err.invalid")
                            if x > Decimal("1e150"):
                                res = self._check_dec_range(
                                    _snap_dec_32(_TRIG_CTX.add(_TRIG_CTX.ln(x), _TRIG_CTX.ln(Decimal(2))))
                                )
                            else:
                                inner = _TRIG_CTX.add(
                                    x,
                                    _TRIG_CTX.sqrt(_TRIG_CTX.subtract(_TRIG_CTX.multiply(x, x), Decimal(1))),
                                )
                                res = self._check_dec_range(_snap_dec_32(_TRIG_CTX.ln(inner)))
                            label = f"cosh⁻¹({src_tok})"
                        else:
                            if x <= Decimal(-1) or x >= Decimal(1):
                                raise CalcError("err.invalid")
                            ratio = _TRIG_CTX.divide(_TRIG_CTX.add(Decimal(1), x), _TRIG_CTX.subtract(Decimal(1), x))
                            res = self._check_dec_range(_snap_dec_32(_TRIG_CTX.divide(_TRIG_CTX.ln(ratio), Decimal(2))))
                            label = f"tanh⁻¹({src_tok})"
                    else:
                        if fn == "tanh":
                            if x >= Decimal(45):
                                res = Decimal(1)
                            elif x <= Decimal(-45):
                                res = Decimal(-1)
                            else:
                                e2x = _TRIG_CTX.exp(_TRIG_CTX.multiply(Decimal(2), x))
                                res = _snap_dec_32(
                                    _TRIG_CTX.divide(
                                        _TRIG_CTX.subtract(e2x, Decimal(1)),
                                        _TRIG_CTX.add(e2x, Decimal(1)),
                                    )
                                )
                        else:
                            if abs(x) > Decimal(23050):
                                raise CalcError("err.overflow")
                            ex = _TRIG_CTX.exp(x)
                            enx = _TRIG_CTX.exp(-x)
                            if fn == "sinh":
                                res = self._check_dec_range(
                                    _snap_dec_32(_TRIG_CTX.divide(_TRIG_CTX.subtract(ex, enx), Decimal(2)))
                                )
                            else:
                                res = self._check_dec_range(
                                    _snap_dec_32(_TRIG_CTX.divide(_TRIG_CTX.add(ex, enx), Decimal(2)))
                                )
                        label = f"{fn}({src_tok})"
                except OverflowError as exc:
                    raise CalcError("err.overflow") from exc
                except ValueError as exc:
                    raise CalcError("err.invalid") from exc
            else:
                return

            self._set_current_val(res)
            self.current_token = label
            self.history_text = self._rebuild_history()
            if inv and fn in ("ln", "pow10", "int", "dms", "sin", "cos", "tan", "sinh", "cosh", "tanh"):
                self.inv_mode = False
        except (DivisionByZero,):
            self.error_key = "err.div_zero"
        except (Overflow, OverflowError):
            self.error_key = "err.overflow"
        except (InvalidOperation, ValueError):
            self.error_key = "err.invalid"
        except CalcError as err:
            self.error_key = err.key

    def insert_constant(self, name: str) -> None:
        if self.mode == "programmer":
            return
        if self.error_key is not None:
            self.clear_all()
        if self.just_evaluated:
            self.history_text = ""
            self.just_evaluated = False
        if name == "pi":
            if self.inv_mode:
                val = CALC_CTX.multiply(PI_DEC, Decimal(2))
                self.inv_mode = False
            else:
                val = PI_DEC
        elif name == "e":
            val = E_DEC
        else:
            return
        self._set_current_val(val)
        self.current_token = None
        self.history_text = self._rebuild_history()

    # --- Memory Operations ---

    def mem_clear(self) -> None:
        self.memory = None

    def mem_recall(self) -> None:
        if self.error_key is not None:
            self.clear_all()
        if self.just_evaluated:
            self.history_text = ""
            self.just_evaluated = False
        val = self.memory if self.memory is not None else Decimal(0)
        if self.mode == "programmer":
            self._set_current_val(self._to_signed(int(val)))
        else:
            self._set_current_val(val)
        self.current_token = None
        self.history_text = self._rebuild_history()

    def mem_store(self) -> None:
        if self.error_key is not None:
            return
        self._sync_entry_to_value()
        val = Decimal(self.current_int) if self.mode == "programmer" else self.current_dec
        self.memory = val
        self.typing = False
        self.exp_entering = False

    def mem_add(self) -> None:
        if self.error_key is not None:
            return
        try:
            self._sync_entry_to_value()
            base = self.memory if self.memory is not None else Decimal(0)
            if self.mode == "programmer":
                base_int = self._to_signed(int(base))
                self.memory = Decimal(self._to_signed(base_int + self.current_int))
            else:
                self.memory = self._check_dec_range(CALC_CTX.add(base, self.current_dec))
            self.typing = False
            self.exp_entering = False
        except CalcError as err:
            self.error_key = err.key

    def mem_sub(self) -> None:
        if self.error_key is not None:
            return
        try:
            self._sync_entry_to_value()
            base = self.memory if self.memory is not None else Decimal(0)
            if self.mode == "programmer":
                base_int = self._to_signed(int(base))
                self.memory = Decimal(self._to_signed(base_int - self.current_int))
            else:
                self.memory = self._check_dec_range(CALC_CTX.subtract(base, self.current_dec))
            self.typing = False
            self.exp_entering = False
        except CalcError as err:
            self.error_key = err.key

    # --- Paste Support ---

    def paste_text(self, text: str) -> bool:
        cleaned = text.strip().replace(",", "").replace("_", "").replace(" ", "")
        if not cleaned:
            return False
        if self.error_key is not None:
            self.clear_all()
        if self.just_evaluated:
            self.history_text = ""
            self.just_evaluated = False
        if self.mode == "programmer":
            raw = cleaned
            if raw.lower().startswith("0x") and self.prog_base == 16:
                raw = raw[2:]
            elif raw.lower().startswith("0b") and self.prog_base == 2:
                raw = raw[2:]
            elif raw.lower().startswith("0o") and self.prog_base == 8:
                raw = raw[2:]
            try:
                v = int(raw, self.prog_base)
            except ValueError:
                return False
            self._set_current_val(self._to_signed(v))
            self.current_token = None
            return True
        # Standard / Scientific decimal parse
        m = re.match(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$", cleaned)
        if not m:
            return False
        try:
            d = self._check_dec_range(Decimal(cleaned))
        except (InvalidOperation, CalcError):
            return False
        self._set_current_val(d)
        self.current_token = None
        return True

    # --- Statistics Mode & History Editing Helpers ---

    def add_stat_value(self) -> Decimal | None:
        """Add current LCD value into the Statistics dataset."""
        if self.error_key is not None:
            self.clear_all()
            return None
        val = self._current_val()
        dec_val = Decimal(val) if not isinstance(val, Decimal) else val
        try:
            added = self.stats.add(dec_val)
        except CalcError as err:
            self.error_key = err.key
            return None
        self.typing = False
        self.exp_entering = False
        self.entry_str = "0"
        self.just_evaluated = True
        return added

    def apply_stat(self, op: str) -> None:
        """Execute a Win7 Statistics function (x̄, x̄², Σx, Σx², σn, σn-1, CAD)."""
        if op == "cad":
            self.stats.clear()
            self.error_key = None
            return
        if self.error_key is not None:
            self.clear_all()
        op_map: dict[str, tuple[str, Callable[[], Decimal]]] = {
            "mean": ("x̄", self.stats.mean),
            "mean_sq": ("x̄²", self.stats.mean_sq),
            "sum_x": ("Σx", self.stats.sum_x),
            "sum_x2": ("Σx²", self.stats.sum_x2),
            "stdev_pop": ("σn", self.stats.stdev_pop),
            "stdev_sample": ("σn-1", self.stats.stdev_sample),
        }
        entry = op_map.get(op)
        if entry is None:
            return
        sym, fn = entry
        try:
            res = self._check_dec_range(fn())
            self._set_current_val(res)
            expr = f"{sym}(n={self.stats.count()})"
            self.history_text = f"{expr} ="
            self.just_evaluated = True
            self._record_history_entry(expr)
        except CalcError as err:
            self.error_key = err.key

    def edit_history_entry(self, index: int, new_expr: str) -> bool:
        """Re-evaluate an edited history expression and update LCD & history tape."""
        if not (0 <= index < len(self.history_entries)):
            return False
        expr_clean = new_expr.strip()
        if not expr_clean:
            return False
        try:
            res = self._check_dec_range(evaluate_decimal_expression(expr_clean))
        except CalcError as err:
            self.error_key = err.key
            return False
        self.error_key = None
        if self.mode == "programmer":
            self._set_current_val(int(res))
        else:
            self._set_current_val(res)
        res_txt = self.get_display_text()
        self.history_entries[index] = (expr_clean, res_txt)
        self.history_text = f"{expr_clean} ="
        self.just_evaluated = True
        return True


# ---------------------------------------------------------------------------
# Main Aero7 Calculator Window
# ---------------------------------------------------------------------------

class Aero7CalculatorWindow(Aero7AppWindow):
    def __init__(
        self,
        app: Gtk.Application,
        initial_mode: str | None = None,
        initial_panel: str | None = None,
    ) -> None:
        self.i18n = BaseI18n(STRINGS)
        super().__init__(
            app,
            title=self.i18n.t("app.title"),
            icon_name="org.gnome.Calculator",
            width=278,
            height=376,
            show_min=True,
            show_max=False,
            extra_css=Path(__file__).resolve().parent / "calc.css",
        )
        self.add_css_class("aero7-calc-window")
        # Classic Win7 calc.exe has fixed-geometry keypad; disallow user edge drag resizing
        # while programmatic mode switches (Standard/Scientific/Programmer/Statistics/Worksheets) resize cleanly.
        self.set_resizable(False)
        # Re-bind BaseI18n to Aero7AppWindow's shared GSettings and subscribe live
        self.i18n = BaseI18n(STRINGS, self.gsettings)
        self.set_aero_title(self.i18n.t("app.title"))
        self.connect_gsettings_signal("changed::theme-language", self._on_lang_changed)

        self._loading_prefs: bool = True
        self._prefs_path: Path = CALC_PREFS_PATH
        saved_prefs = load_calc_prefs(self._prefs_path)

        self.engine = CalcEngine()
        self.engine.digit_grouping = bool(saved_prefs.get("digit_grouping", True))
        self.engine.angle_mode = str(saved_prefs.get("angle_mode", "deg"))
        self.engine.prog_base = int(saved_prefs.get("prog_base", 10))
        self.engine.prog_bits = int(saved_prefs.get("prog_bits", 64))
        self.engine.history_entries = [
            (str(e), str(r)) for e, r in saved_prefs.get("history", [])
        ]
        self._last_saved_hist_len: int = len(self.engine.history_entries)
        self._editing_history_idx: int | None = None

        self.side_panel_mode: str = "none"  # none | unit | date | mortgage | lease | fuel_mpg | fuel_l100
        self.show_history: bool = bool(saved_prefs.get("show_history", False))
        self._calc_assets: dict[str, Path | None] = load_calc_assets()
        self._active_win32_menu: Win32MenuPopover | None = None
        self._open_menu_btn: Gtk.Button | None = None
        self._key_buttons: dict[str, Gtk.Button] = {}
        self._std_buttons: dict[str, Gtk.Button] = {}
        self._sci_inv_buttons: dict[str, tuple[Gtk.Button, str, str]] = {}
        self._hex_buttons: dict[str, Gtk.Button] = {}
        self._bit_buttons: list[Gtk.Button] = []  # indexed 0..63
        self._unit_updating: bool = False
        self._date_updating: bool = False

        self._date_from = datetime.date.today()
        self._date_to = datetime.date.today()
        self._date_add_base = datetime.date.today()

        self.connect("destroy", self._on_calc_destroy)

        self._build_ui()
        self._setup_keyboard()

        # Sync Scientific & Programmer radio buttons to persisted settings
        angle_radios = {"deg": self.rad_deg, "rad": self.rad_rad, "grad": self.rad_grad}
        angle_radios.get(self.engine.angle_mode, self.rad_deg).set_active(True)
        if self.engine.prog_base in self._base_radios:
            self._base_radios[self.engine.prog_base].set_active(True)
        if self.engine.prog_bits in self._word_radios:
            self._word_radios[self.engine.prog_bits].set_active(True)
        self.history_scroll.set_visible(self.show_history)

        # Apply initial CLI mode & side panel (falling back to persisted prefs)
        target_mode = initial_mode if initial_mode is not None else str(saved_prefs.get("mode", "standard"))
        if target_mode in VALID_MODES:
            self.set_mode(target_mode)
        else:
            self.set_mode("standard")

        raw_panel = initial_panel if initial_panel is not None else str(saved_prefs.get("side_panel", "none"))
        norm_panel = "unit" if raw_panel == "conversion" else raw_panel
        if norm_panel in VALID_PANELS:
            self.set_side_panel(norm_panel)
        else:
            self.set_side_panel("none")

        self._loading_prefs = False
        self._refresh_display()

    def _save_prefs(self) -> None:
        if self._loading_prefs:
            return
        save_calc_prefs(
            {
                "mode": self.engine.mode,
                "digit_grouping": self.engine.digit_grouping,
                "show_history": self.show_history,
                "side_panel": self.side_panel_mode,
                "angle_mode": self.engine.angle_mode,
                "prog_base": self.engine.prog_base,
                "prog_bits": self.engine.prog_bits,
                "history": [[e, r] for e, r in self.engine.get_history_entries()],
            },
            self._prefs_path,
        )
        self._last_saved_hist_len = len(self.engine.history_entries)

    def _on_calc_destroy(self, *_args: Any) -> None:
        self._save_prefs()
        self._close_active_win32_menu()
        if hasattr(self, "menu_bar_ctrl"):
            self.menu_bar_ctrl.close_all()

    def _t(self, key: str, **kwargs: Any) -> str:
        return self.i18n.t(key, **kwargs)

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------

    def _build_ui(self) -> None:
        # 1. Classic Windows 7 Menubar (Win32MenuBarController: hover-switch + Left/Right + Alt/F10)
        self.menubar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.menubar.add_css_class("aero7-menubar")
        self.menubar.add_css_class("calc-menubar")

        self.btn_view = Gtk.Button(label=self._t("menu.view"))
        self.btn_view.add_css_class("aero7-menu-btn")
        self.menubar.append(self.btn_view)

        self.btn_edit = Gtk.Button(label=self._t("menu.edit"))
        self.btn_edit.add_css_class("aero7-menu-btn")
        self.menubar.append(self.btn_edit)

        self.btn_help = Gtk.Button(label=self._t("menu.help"))
        self.btn_help.add_css_class("aero7-menu-btn")
        self.menubar.append(self.btn_help)

        self.menu_bar_ctrl = Win32MenuBarController(menubar=self.menubar, window=self)
        self.menu_bar_ctrl.register(self.btn_view, self._build_view_menu)
        self.menu_bar_ctrl.register(self.btn_edit, self._build_edit_menu)
        self.menu_bar_ctrl.register(self.btn_help, self._build_help_menu)

        self.client_box.append(self.menubar)

        # 2. Signature Win7 Ice-Blue Body (Main Calc + Optional Right Side Panel)
        self.root_body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.root_body.add_css_class("calc-root-body")
        self.root_body.set_hexpand(True)
        self.root_body.set_vexpand(True)
        self.client_box.append(self.root_body)

        # Main Calculator Column
        self.main_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.main_col.add_css_class("calc-main-col")
        self.main_col.set_hexpand(True)
        self.main_col.set_vexpand(True)
        self.root_body.append(self.main_col)

        # 2a. Optional Collapsible Win7 History Tape (View -> History / Ctrl+H)
        self._build_history_pane()

        # 2b. Iconic Recessed LCD Display
        self._build_lcd()

        # 2c. Programmer 64-Bit Interactive Bit-Panel (shown only in Programmer mode)
        self._build_bit_panel()

        # 2c-bis. Statistics Dataset Box (shown only in Statistics mode / Alt+4)
        self._build_statistics_dataset()

        # 2d. Keypad Area (Left Mode Extensions + Standard 5x6 Pad)
        self.keypad_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self.keypad_row.set_hexpand(True)
        self.keypad_row.set_vexpand(True)
        self.main_col.append(self.keypad_row)

        self._build_scientific_pad()
        self._build_programmer_pad()
        self._build_statistics_pad()
        self._build_standard_pad()

        # 3. Optional Right Side Panel (Unit Conversion / Date Calculation)
        self._build_side_panel()

    def _build_history_pane(self) -> None:
        self.history_scroll = Gtk.ScrolledWindow()
        self.history_scroll.add_css_class("calc-history-pane")
        self.history_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.history_scroll.set_min_content_height(60)
        self.history_scroll.set_max_content_height(60)
        self.history_scroll.set_hexpand(True)
        self.history_scroll.set_visible(False)

        self.history_list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.history_list_box.add_css_class("calc-history-list")
        self.history_scroll.set_child(self.history_list_box)

        bg_rclick = Gtk.GestureClick(button=3)
        bg_rclick.connect("pressed", self._on_history_bg_context_menu)
        self.history_scroll.add_controller(bg_rclick)

        self.main_col.append(self.history_scroll)

    def _on_history_bg_context_menu(
        self,
        gesture: Gtk.GestureClick,
        _n: int,
        x: float,
        y: float,
    ) -> None:
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        pop = self._begin_win32_menu(self.history_scroll, min_width=168)
        has_hist = bool(self.engine.history_entries or self.engine.history_text)
        pop.add_item(
            self._t("history.clear"),
            self._do_clear_history,
            shortcut="Ctrl+Shift+D",
            sensitive=has_hist,
        )
        pop.popup_at(x, y)

    def _on_history_item_context_menu(
        self,
        gesture: Gtk.GestureClick,
        _n: int,
        x: float,
        y: float,
        idx: int,
        expr: str,
        res_txt: str,
    ) -> None:
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        anchor = gesture.get_widget() or self.history_scroll
        pop = self._begin_win32_menu(anchor, min_width=168)
        pop.add_item(
            self._t("history.copy"),
            lambda e=expr, r=res_txt: self._copy_text_to_clipboard(f"{e} = {r}"),
            shortcut="Ctrl+C",
        )
        pop.add_item(
            self._t("history.edit"),
            lambda i=idx, e=expr: self._begin_history_inline_edit(i, e),
        )
        pop.add_separator()
        pop.add_item(
            self._t("history.clear"),
            self._do_clear_history,
            shortcut="Ctrl+Shift+D",
        )
        pop.popup_at(x, y)

    def _begin_history_inline_edit(self, idx: int, expr: str) -> None:
        self._editing_history_idx = idx
        self._refresh_history_pane(edit_prefill=expr)

    def _commit_history_inline_edit(self, idx: int, new_expr: str) -> None:
        self._editing_history_idx = None
        if self.engine.edit_history_entry(idx, new_expr):
            self._save_prefs()
        self._refresh_display()

    def _cancel_history_inline_edit(self) -> None:
        if self._editing_history_idx is not None:
            self._editing_history_idx = None
            self._refresh_history_pane()

    def _refresh_history_pane(self, edit_prefill: str | None = None) -> None:
        child = self.history_list_box.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self.history_list_box.remove(child)
            child = nxt

        entries = self.engine.get_history_entries()
        if not entries:
            self._editing_history_idx = None
            lbl = Gtk.Label(label=self._t("history.empty"), xalign=1.0)
            lbl.add_css_class("calc-history-empty")
            lbl.set_hexpand(True)
            self.history_list_box.append(lbl)
            return

        edit_entry_to_focus: Gtk.Entry | None = None
        for idx, (expr, res_txt) in enumerate(entries):
            if self._editing_history_idx == idx:
                entry = Gtk.Entry()
                entry.add_css_class("calc-side-entry")
                entry.set_hexpand(True)
                entry.set_text(edit_prefill if edit_prefill is not None else expr)
                entry.connect(
                    "activate",
                    lambda ent, i=idx: self._commit_history_inline_edit(i, ent.get_text()),
                )
                kctrl = Gtk.EventControllerKey()

                def _on_edit_key(
                    _c: Gtk.EventControllerKey,
                    keyval: int,
                    _kc: int,
                    _st: Gdk.ModifierType,
                ) -> bool:
                    if keyval == Gdk.KEY_Escape:
                        self._cancel_history_inline_edit()
                        return True
                    return False

                kctrl.connect("key-pressed", _on_edit_key)
                entry.add_controller(kctrl)
                self.history_list_box.append(entry)
                edit_entry_to_focus = entry
                continue

            btn = Gtk.Button()
            btn.add_css_class("calc-history-item")
            btn.set_focusable(False)
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
            lbl_e = Gtk.Label(label=expr, xalign=1.0)
            lbl_e.add_css_class("calc-history-expr")
            lbl_e.set_ellipsize(Pango.EllipsizeMode.START)
            lbl_r = Gtk.Label(label=res_txt, xalign=1.0)
            lbl_r.add_css_class("calc-history-res")
            lbl_r.set_ellipsize(Pango.EllipsizeMode.START)
            col.append(lbl_e)
            col.append(lbl_r)
            btn.set_child(col)

            # Single-click loads value; double-click triggers inline expression edit
            lclick = Gtk.GestureClick(button=1)

            def _on_item_click(
                _g: Gtk.GestureClick,
                n_press: int,
                _x: float,
                _y: float,
                i: int = idx,
                e: str = expr,
                v: str = res_txt,
            ) -> None:
                if n_press == 2:
                    self._begin_history_inline_edit(i, e)
                elif n_press == 1:
                    self.engine.paste_text(v)
                    self._refresh_display()

            lclick.connect("pressed", _on_item_click)
            btn.add_controller(lclick)

            # Right-click opens Win32MenuPopover (Copy / Edit / Clear)
            rclick = Gtk.GestureClick(button=3)
            rclick.connect(
                "pressed",
                lambda g, n, x, y, i=idx, e=expr, r=res_txt: self._on_history_item_context_menu(
                    g, n, x, y, i, e, r
                ),
            )
            btn.add_controller(rclick)

            self.history_list_box.append(btn)

        if edit_entry_to_focus is not None:
            def _focus_edit(ent: Gtk.Entry = edit_entry_to_focus) -> bool:
                ent.grab_focus()
                ent.select_region(0, -1)
                return False

            GLib.idle_add(_focus_edit)
            return

        vadj = self.history_scroll.get_vadjustment()
        if vadj is not None:
            GLib.idle_add(lambda adj=vadj: (adj.set_value(adj.get_upper()), False)[1])

    def _build_statistics_dataset(self) -> None:
        self.stat_dataset_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.stat_dataset_box.set_hexpand(True)
        self.stat_dataset_box.set_visible(False)

        self.lbl_stat_count = Gtk.Label(label=self._t("stat.count", n=0), xalign=1.0)
        self.lbl_stat_count.add_css_class("calc-side-label")
        self.stat_dataset_box.append(self.lbl_stat_count)

        self.stat_dataset_scroll = Gtk.ScrolledWindow()
        self.stat_dataset_scroll.add_css_class("calc-history-pane")
        self.stat_dataset_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.stat_dataset_scroll.set_min_content_height(66)
        self.stat_dataset_scroll.set_max_content_height(66)
        self.stat_dataset_scroll.set_hexpand(True)

        self.stat_dataset_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        self.stat_dataset_list.add_css_class("calc-history-list")
        self.stat_dataset_scroll.set_child(self.stat_dataset_list)
        self.stat_dataset_box.append(self.stat_dataset_scroll)

        self.main_col.append(self.stat_dataset_box)

    def _build_statistics_pad(self) -> None:
        self.stat_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.stat_box.set_hexpand(True)
        self.stat_box.set_vexpand(True)
        self.stat_box.set_visible(False)

        stat_grid = Gtk.Grid()
        stat_grid.set_row_homogeneous(True)
        stat_grid.set_column_homogeneous(True)
        stat_grid.set_row_spacing(4)
        stat_grid.set_column_spacing(4)
        stat_grid.set_hexpand(True)
        stat_grid.set_vexpand(True)

        # Classic Win7 Statistics left pad (2 cols x 6 rows aligned with Standard 5x6 grid)
        stat_specs: list[tuple[int, int, int, str, str, Callable[[], Any]]] = [
            (0, 0, 1, "x̄", "stat:mean", lambda: self._run_stat_op("mean")),
            (1, 0, 1, "x̄²", "stat:mean_sq", lambda: self._run_stat_op("mean_sq")),
            (0, 1, 1, "Σx", "stat:sum_x", lambda: self._run_stat_op("sum_x")),
            (1, 1, 1, "Σx²", "stat:sum_x2", lambda: self._run_stat_op("sum_x2")),
            (0, 2, 1, "σn", "stat:stdev_pop", lambda: self._run_stat_op("stdev_pop")),
            (1, 2, 1, "σn-1", "stat:stdev_sample", lambda: self._run_stat_op("stdev_sample")),
            (0, 3, 2, self._t("stat.cad"), "stat:cad", lambda: self._run_stat_op("cad")),
            (0, 4, 2, self._t("stat.add"), "stat:add", self._on_stat_add),
        ]
        for col, row, w, lbl, kid, cb in stat_specs:
            btn = self._make_key(lbl, "calc-fn", cb, key_id=kid)
            stat_grid.attach(btn, col, row, w, 1)

        self.btn_stat_cad = self._key_buttons["stat:cad"]
        self.btn_stat_add = self._key_buttons["stat:add"]

        self.stat_box.append(stat_grid)
        self.keypad_row.append(self.stat_box)

    def _on_stat_add(self) -> None:
        self.engine.add_stat_value()
        self._refresh_stat_dataset()

    def _run_stat_op(self, op: str) -> None:
        self.engine.apply_stat(op)
        self._refresh_stat_dataset()

    def _on_stat_item_context_menu(
        self,
        gesture: Gtk.GestureClick,
        _n: int,
        x: float,
        y: float,
        idx: int,
    ) -> None:
        gesture.set_state(Gtk.EventSequenceState.CLAIMED)
        anchor = gesture.get_widget() or self.stat_dataset_scroll
        pop = self._begin_win32_menu(anchor, min_width=172)
        pop.add_item(
            self._t("stat.remove"),
            lambda i=idx: (self.engine.stats.remove_at(i), self._refresh_stat_dataset()),
        )
        pop.add_separator()
        pop.add_item(
            self._t("stat.clear_all"),
            lambda: self._invoke_action(lambda: self._run_stat_op("cad")),
        )
        pop.popup_at(x, y)

    def _refresh_stat_dataset(self) -> None:
        vals = self.engine.stats.values
        self.lbl_stat_count.set_text(self._t("stat.count", n=len(vals)))

        child = self.stat_dataset_list.get_first_child()
        while child is not None:
            nxt = child.get_next_sibling()
            self.stat_dataset_list.remove(child)
            child = nxt

        if not vals:
            lbl = Gtk.Label(label=self._t("stat.empty"), xalign=1.0)
            lbl.add_css_class("calc-history-empty")
            lbl.set_hexpand(True)
            self.stat_dataset_list.append(lbl)
            return

        for idx, dec_val in enumerate(vals):
            formatted = self.engine._format_dec_value(dec_val, grouped=self.engine.digit_grouping)
            btn = Gtk.Button()
            btn.add_css_class("calc-history-item")
            btn.set_focusable(False)
            lbl = Gtk.Label(label=f"{idx + 1}:  {formatted}", xalign=1.0)
            lbl.add_css_class("calc-history-res")
            lbl.set_ellipsize(Pango.EllipsizeMode.START)
            btn.set_child(lbl)
            btn.connect(
                "clicked",
                lambda _b, val=str(dec_val): (self.engine.paste_text(val), self._refresh_display()),
            )
            rclick = Gtk.GestureClick(button=3)
            rclick.connect(
                "pressed",
                lambda g, n, x, y, i=idx: self._on_stat_item_context_menu(g, n, x, y, i),
            )
            btn.add_controller(rclick)
            self.stat_dataset_list.append(btn)

        vadj = self.stat_dataset_scroll.get_vadjustment()
        if vadj is not None:
            GLib.idle_add(lambda adj=vadj: (adj.set_value(adj.get_upper()), False)[1])

    def _build_lcd(self) -> None:
        self.lcd_frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        self.lcd_frame.add_css_class("calc-lcd")
        self.lcd_frame.set_hexpand(True)

        self._lcd_bg_pic: Gtk.Picture | None = None
        lcd_asset = self._calc_assets.get("calc-img-165.png")
        if lcd_asset is not None and hasattr(Gtk, "Picture") and hasattr(Gtk, "Overlay"):
            try:
                pic = Gtk.Picture.new_for_filename(str(lcd_asset))
                pic.add_css_class("calc-lcd-sprite-bg")
                pic.set_can_target(False)
                if hasattr(Gtk, "ContentFit"):
                    pic.set_content_fit(Gtk.ContentFit.FILL)
                self._lcd_bg_pic = pic
            except Exception:
                self._lcd_bg_pic = None

        self.lbl_history = Gtk.Label(label="", xalign=1.0)
        self.lbl_history.add_css_class("calc-lcd-history")
        self.lbl_history.set_hexpand(True)
        self.lbl_history.set_width_chars(1)
        self.lbl_history.set_ellipsize(Pango.EllipsizeMode.START)
        self.lcd_frame.append(self.lbl_history)

        val_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        val_row.set_hexpand(True)
        val_row.set_vexpand(True)

        self.lbl_mem = Gtk.Label(label="", xalign=0.0)
        self.lbl_mem.add_css_class("calc-lcd-mem")
        self.lbl_mem.set_valign(Gtk.Align.END)
        self.lbl_mem.set_width_chars(1)
        val_row.append(self.lbl_mem)

        self.lbl_value = Gtk.Label(label="0", xalign=1.0)
        self.lbl_value.add_css_class("calc-lcd-value")
        self.lbl_value.add_css_class("lcd-sz-xl")
        self.lbl_value.set_valign(Gtk.Align.END)
        self.lbl_value.set_hexpand(True)
        self.lbl_value.set_width_chars(1)
        self.lbl_value.set_ellipsize(Pango.EllipsizeMode.START)
        val_row.append(self.lbl_value)

        self.lcd_frame.append(val_row)

        # Right-click context menu on LCD for quick Copy/Paste
        rclick = Gtk.GestureClick(button=3)
        rclick.connect("pressed", self._on_lcd_context_menu)
        self.lcd_frame.add_controller(rclick)

        if self._lcd_bg_pic is not None and hasattr(Gtk, "Overlay"):
            lcd_ov = Gtk.Overlay()
            lcd_ov.add_css_class("calc-lcd-overlay")
            lcd_ov.set_hexpand(True)
            lcd_ov.set_child(self._lcd_bg_pic)
            self.lcd_frame.add_css_class("calc-lcd-has-sprite")
            lcd_ov.add_overlay(self.lcd_frame)
            self.main_col.append(lcd_ov)
        else:
            self.main_col.append(self.lcd_frame)

    def _build_bit_panel(self) -> None:
        self.bit_panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.bit_panel.add_css_class("calc-bit-panel")
        self.bit_panel.set_hexpand(True)
        self.bit_panel.set_visible(False)

        self._bit_buttons = [Gtk.Button() for _ in range(64)]

        for row_idx, (msb, lsb) in enumerate(((63, 32), (31, 0))):
            nibbles_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            nibbles_row.set_homogeneous(True)
            nibbles_row.set_hexpand(True)

            # 8 nibbles of 4 bits each
            for n_idx in range(8):
                nibble_msb = msb - n_idx * 4
                nibble_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
                nibble_box.add_css_class("calc-bit-nibble")
                nibble_box.set_halign(Gtk.Align.CENTER)
                for offset in range(4):
                    bit_i = nibble_msb - offset
                    btn = Gtk.Button(label="0")
                    btn.add_css_class("calc-bit-btn")
                    btn.set_focusable(False)
                    btn.set_tooltip_text(f"Bit {bit_i}")
                    btn.connect("clicked", lambda _b, idx=bit_i: self._on_bit_toggle(idx))
                    self._bit_buttons[bit_i] = btn
                    nibble_box.append(btn)
                nibbles_row.append(nibble_box)

            self.bit_panel.append(nibbles_row)

            # Bit index markers matching Win7 Programmer Calculator (63 / 47 / 32 and 31 / 15 / 0)
            idx_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
            idx_row.set_hexpand(True)
            mid_label = "47" if row_idx == 0 else "15"
            lbl_l = Gtk.Label(label=str(msb), xalign=0.0)
            lbl_l.add_css_class("calc-bit-idx")
            lbl_l.set_hexpand(True)
            lbl_m = Gtk.Label(label=mid_label, xalign=0.5)
            lbl_m.add_css_class("calc-bit-idx")
            lbl_m.set_hexpand(True)
            lbl_r = Gtk.Label(label=str(lsb), xalign=1.0)
            lbl_r.add_css_class("calc-bit-idx")
            lbl_r.set_hexpand(True)
            idx_row.append(lbl_l)
            idx_row.append(lbl_m)
            idx_row.append(lbl_r)
            self.bit_panel.append(idx_row)

        self.main_col.append(self.bit_panel)

    def _make_key(
        self,
        label: str,
        css_kind: str,
        callback: Callable[[], Any],
        key_id: str | None = None,
    ) -> Gtk.Button:
        btn = Gtk.Button(label=label)
        btn.add_css_class("calc-key")
        btn.add_css_class(css_kind)
        btn.set_focusable(False)
        btn.set_hexpand(True)
        btn.set_vexpand(True)
        btn.connect("clicked", lambda _b: self._invoke_action(callback))
        if key_id is not None:
            self._key_buttons[key_id] = btn
        return btn

    def _build_scientific_pad(self) -> None:
        self.sci_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        self.sci_box.set_hexpand(True)
        self.sci_box.set_vexpand(True)
        self.sci_box.set_visible(False)

        # Row 0 aligned with Standard MC..M- row: Degrees / Radians / Grads radio frame
        angle_frame = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        angle_frame.add_css_class("calc-radio-frame")
        angle_frame.add_css_class("calc-angle-frame")
        angle_frame.set_halign(Gtk.Align.FILL)
        angle_frame.set_hexpand(True)

        self.rad_deg = Gtk.CheckButton(label=self._t("sci.deg"))
        self.rad_deg.add_css_class("calc-radio")
        self.rad_deg.set_focusable(False)
        self.rad_deg.set_active(True)
        self.rad_deg.set_hexpand(True)
        self.rad_deg.connect("toggled", self._on_angle_toggled, "deg")
        angle_frame.append(self.rad_deg)

        self.rad_rad = Gtk.CheckButton(label=self._t("sci.rad"))
        self.rad_rad.add_css_class("calc-radio")
        self.rad_rad.set_focusable(False)
        self.rad_rad.set_group(self.rad_deg)
        self.rad_rad.set_hexpand(True)
        self.rad_rad.connect("toggled", self._on_angle_toggled, "rad")
        angle_frame.append(self.rad_rad)

        self.rad_grad = Gtk.CheckButton(label=self._t("sci.grad"))
        self.rad_grad.add_css_class("calc-radio")
        self.rad_grad.set_focusable(False)
        self.rad_grad.set_group(self.rad_deg)
        self.rad_grad.set_hexpand(True)
        self.rad_grad.connect("toggled", self._on_angle_toggled, "grad")
        angle_frame.append(self.rad_grad)

        # Wrap into a 6-row homogeneous grid so Rows 1..5 align pixel-for-pixel with Standard keypad
        sci_grid = Gtk.Grid()
        sci_grid.set_row_homogeneous(True)
        sci_grid.set_column_homogeneous(True)
        sci_grid.set_row_spacing(4)
        sci_grid.set_column_spacing(4)
        sci_grid.set_hexpand(True)
        sci_grid.set_vexpand(True)
        sci_grid.attach(angle_frame, 0, 0, 5, 1)

        # Exact 1:1 Windows 7 Scientific 5x5 key layout (rows 1..5)
        # (col, row, base_label, inv_label_or_None, key_id, callback)
        sci_specs: list[tuple[int, int, str, str | None, str, Callable[[], Any]]] = [
            # Row 1
            (0, 1, "e", None, "sci:e", lambda: self.engine.insert_constant("e")),
            (1, 1, "Inv", None, "sci:inv", self._toggle_inv),
            (2, 1, "ln", "eˣ", "sci:ln", lambda: self._run_sci_unary("ln")),
            (3, 1, "(", None, "sci:(", self.engine.input_open_paren),
            (4, 1, ")", None, "sci:)", self.engine.input_close_paren),
            # Row 2
            (0, 2, "Int", "Frac", "sci:int", lambda: self._run_sci_unary("int")),
            (1, 2, "sinh", "sinh⁻¹", "sci:sinh", lambda: self._run_sci_unary("sinh")),
            (2, 2, "sin", "sin⁻¹", "sci:sin", lambda: self._run_sci_unary("sin")),
            (3, 2, "x²", None, "sci:sqr", lambda: self._run_sci_unary("sqr")),
            (4, 2, "n!", None, "sci:fact", lambda: self._run_sci_unary("fact")),
            # Row 3
            (0, 3, "dms", "deg", "sci:dms", lambda: self._run_sci_unary("dms")),
            (1, 3, "cosh", "cosh⁻¹", "sci:cosh", lambda: self._run_sci_unary("cosh")),
            (2, 3, "cos", "cos⁻¹", "sci:cos", lambda: self._run_sci_unary("cos")),
            (3, 3, "xʸ", None, "sci:pow", lambda: self.engine.input_operator("pow")),
            (4, 3, "ʸ√x", None, "sci:yroot", lambda: self.engine.input_operator("yroot")),
            # Row 4
            (0, 4, "π", "2π", "sci:pi", lambda: self._run_sci_const("pi")),
            (1, 4, "tanh", "tanh⁻¹", "sci:tanh", lambda: self._run_sci_unary("tanh")),
            (2, 4, "tan", "tan⁻¹", "sci:tan", lambda: self._run_sci_unary("tan")),
            (3, 4, "x³", None, "sci:cube", lambda: self._run_sci_unary("cube")),
            (4, 4, "³√x", None, "sci:cbrt", lambda: self._run_sci_unary("cbrt")),
            # Row 5
            (0, 5, "F-E", None, "sci:fe", self._toggle_fe),
            (1, 5, "Exp", None, "sci:exp", self.engine.input_exp),
            (2, 5, "Mod", None, "sci:mod", lambda: self.engine.input_operator("Mod")),
            (3, 5, "log", None, "sci:log", lambda: self._run_sci_unary("log")),
            (4, 5, "10ˣ", "2ˣ", "sci:pow10", lambda: self._run_sci_unary("pow10")),
        ]

        for col, row, lbl, inv_lbl, kid, cb in sci_specs:
            btn = self._make_key(lbl, "calc-fn", cb, key_id=kid)
            sci_grid.attach(btn, col, row, 1, 1)
            if inv_lbl is not None:
                self._sci_inv_buttons[kid] = (btn, lbl, inv_lbl)

        self.btn_inv = self._key_buttons["sci:inv"]
        self.btn_fe = self._key_buttons["sci:fe"]

        self.sci_box.append(sci_grid)
        self.keypad_row.append(self.sci_box)

    def _build_programmer_pad(self) -> None:
        self.prog_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self.prog_box.set_hexpand(True)
        self.prog_box.set_vexpand(True)
        self.prog_box.set_visible(False)

        # Far-left vertical selector strip (Hex/Dec/Oct/Bin + Qword/Dword/Word/Byte)
        radio_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        radio_col.set_vexpand(True)
        radio_col.set_size_request(82, -1)

        base_frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        base_frame.add_css_class("calc-radio-frame")
        base_frame.add_css_class("calc-prog-radio-frame")
        base_frame.set_vexpand(True)
        base_frame.set_valign(Gtk.Align.FILL)

        self._base_radios: dict[int, Gtk.CheckButton] = {}
        first_base: Gtk.CheckButton | None = None
        for base_val, i18n_key in ((16, "prog.hex"), (10, "prog.dec"), (8, "prog.oct"), (2, "prog.bin")):
            rb = Gtk.CheckButton(label=self._t(i18n_key))
            rb.add_css_class("calc-radio")
            rb.add_css_class("calc-prog-radio")
            rb.set_focusable(False)
            if first_base is None:
                first_base = rb
            else:
                rb.set_group(first_base)
            if base_val == 10:
                rb.set_active(True)
            rb.connect("toggled", self._on_base_toggled, base_val)
            self._base_radios[base_val] = rb
            base_frame.append(rb)
        radio_col.append(base_frame)

        word_frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        word_frame.add_css_class("calc-radio-frame")
        word_frame.add_css_class("calc-prog-radio-frame")
        word_frame.set_vexpand(True)
        word_frame.set_valign(Gtk.Align.FILL)

        self._word_radios: dict[int, Gtk.CheckButton] = {}
        first_word: Gtk.CheckButton | None = None
        for bit_val, i18n_key in ((64, "prog.qword"), (32, "prog.dword"), (16, "prog.word"), (8, "prog.byte")):
            rb = Gtk.CheckButton(label=self._t(i18n_key))
            rb.add_css_class("calc-radio")
            rb.add_css_class("calc-prog-radio")
            rb.set_focusable(False)
            if first_word is None:
                first_word = rb
            else:
                rb.set_group(first_word)
            if bit_val == 64:
                rb.set_active(True)
            rb.connect("toggled", self._on_word_toggled, bit_val)
            self._word_radios[bit_val] = rb
            word_frame.append(rb)
        radio_col.append(word_frame)

        self.prog_box.append(radio_col)

        # 3-column x 6-row Bitwise + Hex A-F grid matching 1:1 Win7 calc.exe Programmer layout
        prog_grid = Gtk.Grid()
        prog_grid.set_row_homogeneous(True)
        prog_grid.set_column_homogeneous(True)
        prog_grid.set_row_spacing(4)
        prog_grid.set_column_spacing(4)
        prog_grid.set_hexpand(True)
        prog_grid.set_vexpand(True)

        # Row 0 col 0: classic disabled placeholder matching Win7 Programmer layout
        blank_btn = Gtk.Button(label="")
        blank_btn.add_css_class("calc-key")
        blank_btn.add_css_class("calc-fn")
        blank_btn.set_sensitive(False)
        blank_btn.set_focusable(False)
        blank_btn.set_hexpand(True)
        blank_btn.set_vexpand(True)
        prog_grid.attach(blank_btn, 0, 0, 1, 1)

        prog_ops: list[tuple[int, int, int, str, str, Callable[[], Any]]] = [
            (1, 0, 1, "Mod", "prog:mod", lambda: self.engine.input_operator("Mod")),
            (0, 1, 1, "(", "prog:(", self.engine.input_open_paren),
            (1, 1, 1, ")", "prog:)", self.engine.input_close_paren),
            (0, 2, 1, "RoL", "prog:rol", lambda: self.engine.apply_unary("RoL")),
            (1, 2, 1, "RoR", "prog:ror", lambda: self.engine.apply_unary("RoR")),
            (0, 3, 1, "Or", "prog:or", lambda: self.engine.input_operator("Or")),
            (1, 3, 1, "Xor", "prog:xor", lambda: self.engine.input_operator("Xor")),
            (0, 4, 1, "Lsh", "prog:lsh", lambda: self.engine.input_operator("Lsh")),
            (1, 4, 1, "Rsh", "prog:rsh", lambda: self.engine.input_operator("Rsh")),
            (0, 5, 1, "Not", "prog:not", lambda: self.engine.apply_unary("Not")),
            (1, 5, 1, "And", "prog:and", lambda: self.engine.input_operator("And")),
        ]
        for col, row, w, lbl, kid, cb in prog_ops:
            btn = self._make_key(lbl, "calc-fn", cb, key_id=kid)
            prog_grid.attach(btn, col, row, w, 1)

        # Hex keys A-F down column 2 (rows 0..5)
        for row, ch in enumerate("ABCDEF"):
            btn = self._make_key(ch, "calc-hex", lambda c=ch: self.engine.input_digit(c), key_id=f"hex:{ch}")
            self._hex_buttons[ch] = btn
            prog_grid.attach(btn, 2, row, 1, 1)

        self.prog_box.append(prog_grid)
        self.keypad_row.append(self.prog_box)

    def _build_standard_pad(self) -> None:
        # Exact 1:1 Windows 7 calc.exe 5x6 Standard Gtk.Grid
        self.std_grid = Gtk.Grid()
        self.std_grid.set_row_homogeneous(True)
        self.std_grid.set_column_homogeneous(True)
        self.std_grid.set_row_spacing(4)
        self.std_grid.set_column_spacing(4)
        self.std_grid.set_hexpand(True)
        self.std_grid.set_vexpand(True)

        # (col, row, w, h, label, css_class, key_id, callback)
        std_specs: list[tuple[int, int, int, int, str, str, str, Callable[[], Any]]] = [
            # Row 0: Memory
            (0, 0, 1, 1, "MC", "calc-mem", "MC", self.engine.mem_clear),
            (1, 0, 1, 1, "MR", "calc-mem", "MR", self.engine.mem_recall),
            (2, 0, 1, 1, "MS", "calc-mem", "MS", self.engine.mem_store),
            (3, 0, 1, 1, "M+", "calc-mem", "M+", self.engine.mem_add),
            (4, 0, 1, 1, "M-", "calc-mem", "M-", self.engine.mem_sub),
            # Row 1: Editing & Sign/Sqrt
            (0, 1, 1, 1, "←", "calc-op", "BS", self.engine.backspace),
            (1, 1, 1, 1, "CE", "calc-fn", "CE", self.engine.clear_entry),
            (2, 1, 1, 1, "C", "calc-fn", "C", self.engine.clear_all),
            (3, 1, 1, 1, "±", "calc-op", "NEG", self.engine.negate),
            (4, 1, 1, 1, "√", "calc-op", "SQRT", lambda: self.engine.apply_unary("sqrt")),
            # Row 2: 7 8 9 / %
            (0, 2, 1, 1, "7", "calc-digit", "7", lambda: self.engine.input_digit("7")),
            (1, 2, 1, 1, "8", "calc-digit", "8", lambda: self.engine.input_digit("8")),
            (2, 2, 1, 1, "9", "calc-digit", "9", lambda: self.engine.input_digit("9")),
            (3, 2, 1, 1, "/", "calc-op", "/", lambda: self.engine.input_operator("/")),
            (4, 2, 1, 1, "%", "calc-fn", "%", self.engine.percent),
            # Row 3: 4 5 6 * 1/x
            (0, 3, 1, 1, "4", "calc-digit", "4", lambda: self.engine.input_digit("4")),
            (1, 3, 1, 1, "5", "calc-digit", "5", lambda: self.engine.input_digit("5")),
            (2, 3, 1, 1, "6", "calc-digit", "6", lambda: self.engine.input_digit("6")),
            (3, 3, 1, 1, "*", "calc-op", "*", lambda: self.engine.input_operator("*")),
            (4, 3, 1, 1, "1/x", "calc-fn", "RECIP", lambda: self.engine.apply_unary("recip")),
            # Row 4: 1 2 3 - =(span 2 rows)
            (0, 4, 1, 1, "1", "calc-digit", "1", lambda: self.engine.input_digit("1")),
            (1, 4, 1, 1, "2", "calc-digit", "2", lambda: self.engine.input_digit("2")),
            (2, 4, 1, 1, "3", "calc-digit", "3", lambda: self.engine.input_digit("3")),
            (3, 4, 1, 1, "-", "calc-op", "-", lambda: self.engine.input_operator("-")),
            (4, 4, 1, 2, "=", "calc-eq", "=", self.engine.evaluate),
            # Row 5: 0(span 2 cols) . +
            (0, 5, 2, 1, "0", "calc-digit", "0", lambda: self.engine.input_digit("0")),
            (2, 5, 1, 1, ".", "calc-digit", ".", self.engine.input_decimal_point),
            (3, 5, 1, 1, "+", "calc-op", "+", lambda: self.engine.input_operator("+")),
        ]

        for col, row, w, h, lbl, css_cls, kid, cb in std_specs:
            btn = self._make_key(lbl, css_cls, cb, key_id=kid)
            if kid == ".":
                btn.add_css_class("calc-dot")
            self._std_buttons[kid] = btn
            self.std_grid.attach(btn, col, row, w, h)

        self.keypad_row.append(self.std_grid)

    # ------------------------------------------------------------------
    # Optional Right Side Panel (Unit Conversion & Date Calculation)
    # ------------------------------------------------------------------

    def _build_side_panel(self) -> None:
        self.side_panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.side_panel.add_css_class("calc-side-panel")
        self.side_panel.set_size_request(226, -1)
        self.side_panel.set_vexpand(True)
        self.side_panel.set_visible(False)

        # --- Unit Conversion Container ---
        self.unit_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.unit_box.set_vexpand(True)

        self.lbl_unit_header = Gtk.Label(label=self._t("unit.header"), xalign=0.0)
        self.lbl_unit_header.add_css_class("calc-side-title")
        self.lbl_unit_header.set_wrap(True)
        self.lbl_unit_header.set_max_width_chars(26)
        self.unit_box.append(self.lbl_unit_header)

        self.dd_unit_cat = Gtk.DropDown.new_from_strings([self._t(k) for k, _ in UNIT_CATEGORIES])
        self.dd_unit_cat.add_css_class("calc-dropdown")
        self.dd_unit_cat.connect("notify::selected", self._on_unit_cat_changed)
        self.unit_box.append(self.dd_unit_cat)

        # From Section
        from_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self.lbl_unit_from = Gtk.Label(label=self._t("unit.from"), xalign=0.0)
        self.lbl_unit_from.add_css_class("calc-side-label")
        self.lbl_unit_from.set_hexpand(True)
        from_hdr.append(self.lbl_unit_from)

        self.btn_unit_pull = Gtk.Button(label="←")
        self.btn_unit_pull.add_css_class("calc-mini-btn")
        self.btn_unit_pull.set_tooltip_text(self._t("unit.pull_tip"))
        self.btn_unit_pull.connect("clicked", self._on_unit_pull_from_lcd)
        from_hdr.append(self.btn_unit_pull)

        self.btn_unit_swap = Gtk.Button(label="⇅")
        self.btn_unit_swap.add_css_class("calc-mini-btn")
        self.btn_unit_swap.set_tooltip_text(self._t("unit.swap_tip"))
        self.btn_unit_swap.connect("clicked", self._on_unit_swap)
        from_hdr.append(self.btn_unit_swap)
        self.unit_box.append(from_hdr)

        self.ent_unit_from = Gtk.Entry()
        self.ent_unit_from.add_css_class("calc-side-entry")
        self.ent_unit_from.set_text("1")
        self.ent_unit_from.connect("changed", self._on_unit_from_changed)
        self.unit_box.append(self.ent_unit_from)

        self.dd_unit_from = Gtk.DropDown.new_from_strings([])
        self.dd_unit_from.add_css_class("calc-dropdown")
        self.dd_unit_from.connect("notify::selected", self._on_unit_selection_changed)
        self.unit_box.append(self.dd_unit_from)

        # To Section
        to_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self.lbl_unit_to = Gtk.Label(label=self._t("unit.to"), xalign=0.0)
        self.lbl_unit_to.add_css_class("calc-side-label")
        self.lbl_unit_to.set_hexpand(True)
        to_hdr.append(self.lbl_unit_to)

        self.btn_unit_push = Gtk.Button(label="→")
        self.btn_unit_push.add_css_class("calc-mini-btn")
        self.btn_unit_push.set_tooltip_text(self._t("unit.push_tip"))
        self.btn_unit_push.connect("clicked", self._on_unit_push_to_lcd)
        to_hdr.append(self.btn_unit_push)
        self.unit_box.append(to_hdr)

        self.ent_unit_to = Gtk.Entry()
        self.ent_unit_to.add_css_class("calc-side-entry")
        self.ent_unit_to.connect("changed", self._on_unit_to_changed)
        self.unit_box.append(self.ent_unit_to)

        self.dd_unit_to = Gtk.DropDown.new_from_strings([])
        self.dd_unit_to.add_css_class("calc-dropdown")
        self.dd_unit_to.connect("notify::selected", self._on_unit_selection_changed)
        self.unit_box.append(self.dd_unit_to)

        self._populate_unit_dropdowns(cat_idx=0, from_idx=4, to_idx=6)  # Meters -> Inches
        self.side_panel.append(self.unit_box)

        # --- Date Calculation Container ---
        self.date_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.date_box.set_vexpand(True)
        self.date_box.set_visible(False)

        self.lbl_date_header = Gtk.Label(label=self._t("date.header"), xalign=0.0)
        self.lbl_date_header.add_css_class("calc-side-title")
        self.lbl_date_header.set_wrap(True)
        self.lbl_date_header.set_max_width_chars(26)
        self.date_box.append(self.lbl_date_header)

        self.dd_date_mode = Gtk.DropDown.new_from_strings(
            [self._t("date.mode_diff"), self._t("date.mode_addsub")]
        )
        self.dd_date_mode.add_css_class("calc-dropdown")
        self.dd_date_mode.connect("notify::selected", self._on_date_mode_changed)
        self.date_box.append(self.dd_date_mode)

        # Difference Sub-view
        self.date_diff_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)

        self.lbl_date_from = Gtk.Label(label=self._t("date.from"), xalign=0.0)
        self.lbl_date_from.add_css_class("calc-side-label")
        self.date_diff_box.append(self.lbl_date_from)

        self.btn_date_from = self._make_date_picker_button(
            getter=lambda: self._date_from,
            setter=self._set_date_from,
        )
        self.date_diff_box.append(self.btn_date_from)

        self.lbl_date_to = Gtk.Label(label=self._t("date.to"), xalign=0.0)
        self.lbl_date_to.add_css_class("calc-side-label")
        self.date_diff_box.append(self.lbl_date_to)

        self.btn_date_to = self._make_date_picker_button(
            getter=lambda: self._date_to,
            setter=self._set_date_to,
        )
        self.date_diff_box.append(self.btn_date_to)

        self.lbl_date_diff_title = Gtk.Label(label=self._t("date.diff"), xalign=0.0)
        self.lbl_date_diff_title.add_css_class("calc-side-label")
        self.date_diff_box.append(self.lbl_date_diff_title)

        diff_res_frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        diff_res_frame.add_css_class("calc-result-box")
        self.lbl_date_diff_main = Gtk.Label(label="", xalign=0.0)
        self.lbl_date_diff_main.add_css_class("calc-result-main")
        self.lbl_date_diff_main.set_wrap(True)
        self.lbl_date_diff_main.set_max_width_chars(24)
        diff_res_frame.append(self.lbl_date_diff_main)

        self.lbl_date_diff_sub = Gtk.Label(label="", xalign=0.0)
        self.lbl_date_diff_sub.add_css_class("calc-result-sub")
        diff_res_frame.append(self.lbl_date_diff_sub)
        self.date_diff_box.append(diff_res_frame)

        self.date_box.append(self.date_diff_box)

        # Add/Subtract Sub-view
        self.date_add_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        self.date_add_box.set_visible(False)

        self.lbl_date_add_from = Gtk.Label(label=self._t("date.from"), xalign=0.0)
        self.lbl_date_add_from.add_css_class("calc-side-label")
        self.date_add_box.append(self.lbl_date_add_from)

        self.btn_date_add_base = self._make_date_picker_button(
            getter=lambda: self._date_add_base,
            setter=self._set_date_add_base,
        )
        self.date_add_box.append(self.btn_date_add_base)

        addsub_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        addsub_row.add_css_class("calc-radio-frame")
        self.rad_date_add = Gtk.CheckButton(label=self._t("date.add"))
        self.rad_date_add.add_css_class("calc-radio")
        self.rad_date_add.set_active(True)
        self.rad_date_add.connect("toggled", lambda _b: self._update_date_addsub())
        addsub_row.append(self.rad_date_add)

        self.rad_date_sub = Gtk.CheckButton(label=self._t("date.subtract"))
        self.rad_date_sub.add_css_class("calc-radio")
        self.rad_date_sub.set_group(self.rad_date_add)
        self.rad_date_sub.connect("toggled", lambda _b: self._update_date_addsub())
        addsub_row.append(self.rad_date_sub)
        self.date_add_box.append(addsub_row)

        spin_grid = Gtk.Grid()
        spin_grid.set_column_homogeneous(True)
        spin_grid.set_column_spacing(5)
        spin_grid.set_row_spacing(2)

        self.lbl_spin_y = Gtk.Label(label=self._t("date.years"), xalign=0.0)
        self.lbl_spin_y.add_css_class("calc-side-label")
        self.lbl_spin_m = Gtk.Label(label=self._t("date.months"), xalign=0.0)
        self.lbl_spin_m.add_css_class("calc-side-label")
        self.lbl_spin_d = Gtk.Label(label=self._t("date.days"), xalign=0.0)
        self.lbl_spin_d.add_css_class("calc-side-label")

        self.spin_years = Gtk.SpinButton.new_with_range(0, 999, 1)
        self.spin_years.add_css_class("calc-spin")
        self.spin_years.connect("value-changed", lambda _s: self._update_date_addsub())

        self.spin_months = Gtk.SpinButton.new_with_range(0, 999, 1)
        self.spin_months.add_css_class("calc-spin")
        self.spin_months.connect("value-changed", lambda _s: self._update_date_addsub())

        self.spin_days = Gtk.SpinButton.new_with_range(0, 9999, 1)
        self.spin_days.add_css_class("calc-spin")
        self.spin_days.connect("value-changed", lambda _s: self._update_date_addsub())

        spin_grid.attach(self.lbl_spin_y, 0, 0, 1, 1)
        spin_grid.attach(self.lbl_spin_m, 1, 0, 1, 1)
        spin_grid.attach(self.lbl_spin_d, 2, 0, 1, 1)
        spin_grid.attach(self.spin_years, 0, 1, 1, 1)
        spin_grid.attach(self.spin_months, 1, 1, 1, 1)
        spin_grid.attach(self.spin_days, 2, 1, 1, 1)
        self.date_add_box.append(spin_grid)

        self.lbl_date_res_title = Gtk.Label(label=self._t("date.result_date"), xalign=0.0)
        self.lbl_date_res_title.add_css_class("calc-side-label")
        self.date_add_box.append(self.lbl_date_res_title)

        add_res_frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        add_res_frame.add_css_class("calc-result-box")
        self.lbl_date_add_res = Gtk.Label(label="", xalign=0.0)
        self.lbl_date_add_res.add_css_class("calc-result-main")
        self.lbl_date_add_res.set_wrap(True)
        add_res_frame.append(self.lbl_date_add_res)
        self.date_add_box.append(add_res_frame)

        self.date_box.append(self.date_add_box)
        self.side_panel.append(self.date_box)

        # --- Windows 7 Worksheets Container (Mortgage / Vehicle Lease / Fuel Economy) ---
        self._build_worksheets_panel()
        self.side_panel.append(self.worksheet_box)

        self.root_body.append(self.side_panel)
        self._update_date_diff()
        self._update_date_addsub()

    def _build_worksheets_panel(self) -> None:
        self.worksheet_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.worksheet_box.add_css_class("calc-worksheet-box")
        self.worksheet_box.set_vexpand(True)
        self.worksheet_box.set_visible(False)

        self.lbl_ws_header = Gtk.Label(label="", xalign=0.0)
        self.lbl_ws_header.add_css_class("calc-side-title")
        self.lbl_ws_header.set_wrap(True)
        self.lbl_ws_header.set_max_width_chars(26)
        self.worksheet_box.append(self.lbl_ws_header)

        self._ws_field_rows: list[tuple[Gtk.Box, Gtk.Label, Gtk.Entry]] = []
        for _ in range(5):
            row_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            lbl = Gtk.Label(label="", xalign=0.0)
            lbl.add_css_class("calc-side-label")
            ent = Gtk.Entry()
            ent.add_css_class("calc-side-entry")
            ent.connect("activate", lambda _e: self._compute_active_worksheet())
            row_box.append(lbl)
            row_box.append(ent)
            self.worksheet_box.append(row_box)
            self._ws_field_rows.append((row_box, lbl, ent))

        btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.btn_ws_calc = Gtk.Button(label=self._t("ws.calculate"))
        self.btn_ws_calc.add_css_class("aero7-win7-btn")
        self.btn_ws_calc.add_css_class("primary")
        self.btn_ws_calc.set_hexpand(True)
        self.btn_ws_calc.connect("clicked", lambda _b: self._compute_active_worksheet())
        btn_row.append(self.btn_ws_calc)

        self.btn_ws_clear = Gtk.Button(label=self._t("ws.clear"))
        self.btn_ws_clear.add_css_class("aero7-win7-btn")
        self.btn_ws_clear.connect("clicked", lambda _b: self._clear_active_worksheet())
        btn_row.append(self.btn_ws_clear)

        self.btn_ws_push = Gtk.Button(label="→")
        self.btn_ws_push.add_css_class("calc-mini-btn")
        self.btn_ws_push.set_tooltip_text(self._t("unit.push_tip"))
        self.btn_ws_push.connect("clicked", self._on_ws_push_to_lcd)
        btn_row.append(self.btn_ws_push)
        self.worksheet_box.append(btn_row)

        ws_res_frame = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        ws_res_frame.add_css_class("calc-result-box")
        self.lbl_ws_res_title = Gtk.Label(label="", xalign=0.0)
        self.lbl_ws_res_title.add_css_class("calc-side-label")
        ws_res_frame.append(self.lbl_ws_res_title)

        self.lbl_ws_res_main = Gtk.Label(label="—", xalign=0.0)
        self.lbl_ws_res_main.add_css_class("calc-result-main")
        self.lbl_ws_res_main.set_wrap(True)
        ws_res_frame.append(self.lbl_ws_res_main)

        self.lbl_ws_res_sub = Gtk.Label(label="", xalign=0.0)
        self.lbl_ws_res_sub.add_css_class("calc-result-sub")
        self.lbl_ws_res_sub.set_wrap(True)
        ws_res_frame.append(self.lbl_ws_res_sub)
        self.worksheet_box.append(ws_res_frame)

        self._ws_last_value: str = ""

    def _configure_worksheet_ui(self, panel: str, *, reset_defaults: bool = False) -> None:
        specs: dict[str, tuple[str, str, list[tuple[str, str]]]] = {
            "mortgage": (
                "ws.mortgage.header",
                "ws.mortgage.monthly",
                [
                    ("ws.mortgage.price", "250000"),
                    ("ws.mortgage.down", "50000"),
                    ("ws.mortgage.term", "30"),
                    ("ws.mortgage.rate", "4.5"),
                ],
            ),
            "lease": (
                "ws.lease.header",
                "ws.lease.monthly",
                [
                    ("ws.lease.value", "30000"),
                    ("ws.lease.residual", "18000"),
                    ("ws.lease.period", "36"),
                    ("ws.lease.rate", "4.8"),
                    ("ws.lease.fees", "500"),
                ],
            ),
            "fuel_mpg": (
                "ws.fuel.mpg_header",
                "ws.fuel.mpg_header",
                [
                    ("ws.fuel.distance_mi", "300"),
                    ("ws.fuel.fuel_gal", "10"),
                ],
            ),
            "fuel_l100": (
                "ws.fuel.l100_header",
                "ws.fuel.l100_header",
                [
                    ("ws.fuel.distance_km", "500"),
                    ("ws.fuel.fuel_l", "40"),
                ],
            ),
        }
        spec = specs.get(panel)
        if spec is None:
            return
        hdr_key, res_key, fields = spec
        self.lbl_ws_header.set_text(self._t(hdr_key))
        self.lbl_ws_res_title.set_text(self._t(res_key))
        self.btn_ws_calc.set_label(self._t("ws.calculate"))
        self.btn_ws_clear.set_label(self._t("ws.clear"))
        self.btn_ws_push.set_tooltip_text(self._t("unit.push_tip"))
        for idx, (row_box, lbl, ent) in enumerate(self._ws_field_rows):
            if idx < len(fields):
                fkey, default_val = fields[idx]
                row_box.set_visible(True)
                lbl.set_text(self._t(fkey))
                if reset_defaults or not ent.get_text().strip():
                    ent.set_text(default_val)
            else:
                row_box.set_visible(False)
        self._compute_active_worksheet()

    def _clear_active_worksheet(self) -> None:
        for row_box, _lbl, ent in self._ws_field_rows:
            if row_box.get_visible():
                ent.set_text("")
        self._ws_last_value = ""
        self.lbl_ws_res_main.set_text("—")
        self.lbl_ws_res_sub.set_text("")

    def _on_ws_push_to_lcd(self, _btn: Gtk.Button) -> None:
        if self._ws_last_value and self.engine.paste_text(self._ws_last_value):
            self._refresh_display()

    def _compute_active_worksheet(self) -> None:
        panel = self.side_panel_mode
        if panel not in WORKSHEET_PANELS:
            return
        try:
            def _dec(idx: int, allow_empty: bool = False) -> Decimal:
                raw = self._ws_field_rows[idx][2].get_text().strip().replace(",", "")
                if not raw and allow_empty:
                    return Decimal(0)
                return Decimal(raw)

            if panel == "mortgage":
                res = calc_mortgage_payment(_dec(0), _dec(1, True), _dec(2), _dec(3, True))
                self._ws_last_value = str(res["monthly_payment"])
                self.lbl_ws_res_main.set_text(f"{res['monthly_payment']:,.2f}")
                self.lbl_ws_res_sub.set_text(
                    self._t("ws.mortgage.total_interest", val=f"{res['total_interest']:,.2f}")
                )
            elif panel == "lease":
                res = calc_vehicle_lease(_dec(0), _dec(1, True), _dec(2), _dec(3, True), fees=_dec(4, True))
                self._ws_last_value = str(res["monthly_payment"])
                self.lbl_ws_res_main.set_text(f"{res['monthly_payment']:,.2f}")
                self.lbl_ws_res_sub.set_text(
                    self._t("ws.lease.total", val=f"{res['total_payment']:,.2f}")
                )
            elif panel == "fuel_mpg":
                val = calc_fuel_economy(_dec(0), _dec(1), mode="mpg")
                txt = format_decimal_clean(val, max_sig=6)
                self._ws_last_value = txt
                self.lbl_ws_res_main.set_text(self._t("ws.fuel.result_mpg", val=txt))
                self.lbl_ws_res_sub.set_text("")
            elif panel == "fuel_l100":
                val = calc_fuel_economy(_dec(0), _dec(1), mode="l100")
                txt = format_decimal_clean(val, max_sig=6)
                self._ws_last_value = txt
                self.lbl_ws_res_main.set_text(self._t("ws.fuel.result_l100", val=txt))
                self.lbl_ws_res_sub.set_text("")
        except (CalcError, InvalidOperation, ValueError, DivisionByZero):
            self._ws_last_value = ""
            self.lbl_ws_res_main.set_text(self._t("ws.invalid"))
            self.lbl_ws_res_sub.set_text("")

    def _make_date_picker_button(
        self,
        getter: Callable[[], datetime.date],
        setter: Callable[[datetime.date], None],
    ) -> Gtk.Button:
        btn = Gtk.Button()
        btn.add_css_class("calc-date-btn")
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        lbl = Gtk.Label(label=getter().isoformat(), xalign=0.0)
        lbl.set_hexpand(True)
        arrow = Gtk.Label(label="▾", xalign=1.0)
        row.append(lbl)
        row.append(arrow)
        btn.set_child(row)
        btn._date_label = lbl  # type: ignore[attr-defined]
        btn.connect("clicked", lambda b: self._open_date_popover(b, getter, setter))
        return btn

    def _open_date_popover(
        self,
        anchor: Gtk.Button,
        getter: Callable[[], datetime.date],
        setter: Callable[[datetime.date], None],
    ) -> None:
        pop = self.make_popover(anchor)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)

        cal = Gtk.Calendar()
        cur = getter()
        # Use GTK 4.14+ property setters (zero deprecation warnings)
        cal.set_year(cur.year)
        cal.set_month(cur.month - 1)
        cal.set_day(cur.day)

        def on_day_selected(c: Gtk.Calendar) -> None:
            dt = c.get_date()
            picked = datetime.date(dt.get_year(), dt.get_month(), dt.get_day_of_month())
            setter(picked)

        cal.connect("day-selected", on_day_selected)
        box.append(cal)

        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        footer.set_halign(Gtk.Align.END)

        b_today = Gtk.Button(label=self._t("date.today"))
        b_today.add_css_class("aero7-win7-btn")

        def pick_today(_b: Gtk.Button) -> None:
            td = datetime.date.today()
            cal.set_year(td.year)
            cal.set_month(td.month - 1)
            cal.set_day(td.day)
            setter(td)
            pop.popdown()

        b_today.connect("clicked", pick_today)
        footer.append(b_today)

        b_ok = Gtk.Button(label=self._t("date.ok"))
        b_ok.add_css_class("aero7-win7-btn")
        b_ok.add_css_class("primary")
        b_ok.connect("clicked", lambda _b: pop.popdown())
        footer.append(b_ok)

        box.append(footer)
        pop.set_child(box)
        pop.popup()

    # ------------------------------------------------------------------
    # Menus (Win32MenuPopover) & About Dialog
    # ------------------------------------------------------------------

    def _close_active_win32_menu(self) -> None:
        if self._open_menu_btn is not None:
            self._open_menu_btn.remove_css_class("menu-open")
            self._open_menu_btn = None
        if self._active_win32_menu is not None:
            pop = self._active_win32_menu
            self._active_win32_menu = None
            try:
                pop.close_submenus()
                pop.popdown()
            except Exception:
                pass
            try:
                if pop.get_parent() is not None:
                    pop.unparent()
            except Exception:
                pass

    def _begin_win32_menu(self, anchor: Gtk.Widget, *, min_width: int = 196) -> Win32MenuPopover:
        self._close_active_win32_menu()
        pop = Win32MenuPopover(anchor, min_width=min_width)
        pop.set_position(Gtk.PositionType.BOTTOM)
        self._active_win32_menu = pop

        if isinstance(anchor, Gtk.Button) and anchor.has_css_class("aero7-menu-btn"):
            anchor.add_css_class("menu-open")
            self._open_menu_btn = anchor

            def _on_closed(_p: Gtk.Popover, btn: Gtk.Button = anchor) -> None:
                btn.remove_css_class("menu-open")
                if self._open_menu_btn is btn:
                    self._open_menu_btn = None

            pop.connect("closed", _on_closed)
        return pop

    def _build_view_menu(self, btn: Gtk.Button) -> Win32MenuPopover:
        self._close_active_win32_menu()
        pop = Win32MenuPopover(btn, min_width=216)
        pop.set_position(Gtk.PositionType.BOTTOM)

        pop.add_item(
            self._t("view.standard"),
            lambda: self.set_mode("standard"),
            shortcut="Alt+1",
            checked=(self.engine.mode == "standard"),
            radio=True,
        )
        pop.add_item(
            self._t("view.scientific"),
            lambda: self.set_mode("scientific"),
            shortcut="Alt+2",
            checked=(self.engine.mode == "scientific"),
            radio=True,
        )
        pop.add_item(
            self._t("view.programmer"),
            lambda: self.set_mode("programmer"),
            shortcut="Alt+3",
            checked=(self.engine.mode == "programmer"),
            radio=True,
        )
        pop.add_item(
            self._t("view.statistics"),
            lambda: self.set_mode("statistics"),
            shortcut="Alt+4",
            checked=(self.engine.mode == "statistics"),
            radio=True,
        )

        pop.add_separator()

        pop.add_item(
            self._t("view.history"),
            self._toggle_history_pane,
            shortcut="Ctrl+H",
            checked=self.show_history,
        )
        pop.add_item(
            self._t("view.digit_grouping"),
            self._toggle_digit_grouping,
            checked=self.engine.digit_grouping,
        )

        pop.add_separator()

        pop.add_item(
            self._t("view.basic"),
            lambda: self.set_side_panel("none"),
            shortcut="Ctrl+F4",
            checked=(self.side_panel_mode == "none"),
        )
        pop.add_item(
            self._t("view.unit"),
            lambda: self.set_side_panel("none" if self.side_panel_mode == "unit" else "unit"),
            shortcut="Ctrl+U",
            checked=(self.side_panel_mode == "unit"),
        )
        pop.add_item(
            self._t("view.date"),
            lambda: self.set_side_panel("none" if self.side_panel_mode == "date" else "date"),
            shortcut="Ctrl+E",
            checked=(self.side_panel_mode == "date"),
        )

        def _populate_worksheets(sub: Win32MenuPopover) -> None:
            for pid, ikey in (
                ("mortgage", "view.mortgage"),
                ("lease", "view.lease"),
                ("fuel_mpg", "view.fuel_mpg"),
                ("fuel_l100", "view.fuel_l100"),
            ):
                sub.add_item(
                    self._t(ikey),
                    lambda p=pid: self.set_side_panel("none" if self.side_panel_mode == p else p),
                    checked=(self.side_panel_mode == pid),
                    radio=True,
                )

        pop.add_submenu(self._t("view.worksheets"), _populate_worksheets, min_width=192)
        return pop

    def _on_view_menu(self, _btn: Gtk.Button) -> None:
        self.menu_bar_ctrl.open_index(0, focus_first=False)

    def _build_edit_menu(self, btn: Gtk.Button) -> Win32MenuPopover:
        self._close_active_win32_menu()
        pop = Win32MenuPopover(btn, min_width=196)
        pop.set_position(Gtk.PositionType.BOTTOM)
        pop.add_item(self._t("edit.copy"), self._do_copy, shortcut="Ctrl+C")
        pop.add_item(self._t("edit.paste"), self._do_paste, shortcut="Ctrl+V")
        pop.add_separator()
        has_hist = bool(self.engine.history_text or self.engine.history_entries)
        pop.add_item(
            self._t("edit.clear_history"),
            self._do_clear_history,
            shortcut="Ctrl+Shift+D",
            sensitive=has_hist,
        )
        return pop

    def _on_edit_menu(self, _btn: Gtk.Button) -> None:
        self.menu_bar_ctrl.open_index(1, focus_first=False)

    def _on_lcd_context_menu(self, _gesture: Gtk.GestureClick, _n: int, x: float, y: float) -> None:
        pop = self._begin_win32_menu(self.lcd_frame, min_width=184)
        pop.add_item(self._t("edit.copy"), self._do_copy, shortcut="Ctrl+C")
        pop.add_item(self._t("edit.paste"), self._do_paste, shortcut="Ctrl+V")
        pop.add_separator()
        has_hist = bool(self.engine.history_text or self.engine.history_entries)
        pop.add_item(
            self._t("edit.clear_history"),
            self._do_clear_history,
            shortcut="Ctrl+Shift+D",
            sensitive=has_hist,
        )
        pop.popup_at(x, y)

    def _build_help_menu(self, btn: Gtk.Button) -> Win32MenuPopover:
        self._close_active_win32_menu()
        pop = Win32MenuPopover(btn, min_width=188)
        pop.set_position(Gtk.PositionType.BOTTOM)
        pop.add_item(self._t("help.about"), self._show_about_dialog)
        return pop

    def _on_help_menu(self, _btn: Gtk.Button) -> None:
        self.menu_bar_ctrl.open_index(2, focus_first=False)

    def _show_about_dialog(self) -> None:
        show_about_windows_dialog(self, i18n=self.i18n)

    # ------------------------------------------------------------------
    # Mode / Panel Switching & Dynamic Sizing
    # ------------------------------------------------------------------

    def set_mode(self, mode: str) -> None:
        if mode not in VALID_MODES:
            return
        self.engine.set_mode(mode)
        self.sci_box.set_visible(mode == "scientific")
        self.prog_box.set_visible(mode == "programmer")
        self.bit_panel.set_visible(mode == "programmer")
        self.stat_box.set_visible(mode == "statistics")
        self.stat_dataset_box.set_visible(mode == "statistics")
        if mode == "statistics":
            self._refresh_stat_dataset()
        if self._lcd_bg_pic is not None:
            want = "calc-img-170.png" if mode in ("scientific", "programmer") else "calc-img-165.png"
            ap = self._calc_assets.get(want) or self._calc_assets.get("calc-img-165.png")
            if ap is not None:
                try:
                    self._lcd_bg_pic.set_filename(str(ap))
                except Exception:
                    pass
        self._sync_inv_labels()
        self._sync_fe_style()
        self._sync_key_sensitivities()
        self._update_window_size()
        self._refresh_display()
        self._save_prefs()

    def set_side_panel(self, panel: str) -> None:
        norm = "unit" if panel == "conversion" else panel
        if norm not in VALID_PANELS:
            return
        prev = self.side_panel_mode
        self.side_panel_mode = norm
        self.side_panel.set_visible(norm != "none")
        self.unit_box.set_visible(norm == "unit")
        self.date_box.set_visible(norm == "date")
        is_ws = norm in WORKSHEET_PANELS
        self.worksheet_box.set_visible(is_ws)
        if is_ws:
            self._configure_worksheet_ui(norm, reset_defaults=(prev != norm))
        self._update_window_size()
        self._save_prefs()

    def _toggle_history_pane(self) -> None:
        self.show_history = not self.show_history
        self.history_scroll.set_visible(self.show_history)
        if self.show_history:
            self._refresh_history_pane()
        self._update_window_size()
        self._save_prefs()

    def _update_window_size(self) -> None:
        # Calibrated to Win7 Ultimate SP1 125% UI baseline on 100% integer screen (ADR-0003):
        # Standard 278x376, Scientific 524x376, Programmer 524x464, Statistics 424x464
        has_side = self.side_panel_mode != "none"
        side_w = 236 if has_side else 0
        hist_h = 82 if self.show_history else 0
        if self.engine.mode == "standard":
            w = 278 + side_w
            h = (394 if has_side else 376) + hist_h
        elif self.engine.mode == "scientific":
            w = 524 + side_w
            h = (394 if has_side else 376) + hist_h
        elif self.engine.mode == "statistics":
            w = 424 + side_w
            h = 464 + hist_h
        else:
            w = 524 + side_w
            h = 464 + hist_h
        sw = snap_logical_dimension(w)
        sh = snap_logical_dimension(h)
        self.set_size_request(sw, sh)
        self.set_default_size(sw, sh)

    def _toggle_digit_grouping(self) -> None:
        self.engine.digit_grouping = not self.engine.digit_grouping
        self._refresh_display()
        if self.engine.mode == "statistics":
            self._refresh_stat_dataset()
        self._save_prefs()

    # ------------------------------------------------------------------
    # Calculator Actions & Visual Refresh
    # ------------------------------------------------------------------

    def _invoke_action(self, callback: Callable[[], Any]) -> None:
        if self._focus_is_text_entry():
            self.set_focus(None)
        callback()
        self._sync_inv_labels()
        self._sync_fe_style()
        self._refresh_display()
        if len(self.engine.history_entries) != self._last_saved_hist_len:
            self._save_prefs()

    def _run_sci_unary(self, fn: str) -> None:
        self.engine.apply_unary(fn)

    def _run_sci_const(self, name: str) -> None:
        self.engine.insert_constant(name)

    def _toggle_inv(self) -> None:
        self.engine.inv_mode = not self.engine.inv_mode
        self._sync_inv_labels()

    def _toggle_fe(self) -> None:
        self.engine.fe_mode = not self.engine.fe_mode
        self._sync_fe_style()

    def _sync_inv_labels(self) -> None:
        inv = self.engine.inv_mode
        if inv:
            self.btn_inv.add_css_class("calc-toggle-on")
        else:
            self.btn_inv.remove_css_class("calc-toggle-on")
        for _kid, (btn, base_lbl, inv_lbl) in self._sci_inv_buttons.items():
            btn.set_label(inv_lbl if inv else base_lbl)

    def _sync_fe_style(self) -> None:
        if self.engine.fe_mode:
            self.btn_fe.add_css_class("calc-toggle-on")
        else:
            self.btn_fe.remove_css_class("calc-toggle-on")

    def _on_angle_toggled(self, btn: Gtk.CheckButton, angle: str) -> None:
        if btn.get_active():
            self.engine.angle_mode = angle
            self._save_prefs()

    def _on_base_toggled(self, btn: Gtk.CheckButton, base: int) -> None:
        if btn.get_active():
            self.engine.set_prog_base(base)
            self._sync_key_sensitivities()
            self._refresh_display()
            self._save_prefs()

    def _on_word_toggled(self, btn: Gtk.CheckButton, bits: int) -> None:
        if btn.get_active():
            self.engine.set_prog_bits(bits)
            self._refresh_display()
            self._save_prefs()

    def _on_bit_toggle(self, bit_idx: int) -> None:
        if self._focus_is_text_entry():
            self.set_focus(None)
        self.engine.toggle_bit(bit_idx)
        self._refresh_display()

    def _sync_key_sensitivities(self) -> None:
        is_prog = self.engine.mode == "programmer"
        base = self.engine.prog_base if is_prog else 10

        for d_ch in "0123456789":
            b = self._std_buttons.get(d_ch)
            if b is not None:
                b.set_sensitive((not is_prog) or (int(d_ch) < base))

        for h_ch, b in self._hex_buttons.items():
            b.set_sensitive(is_prog and base == 16)

        for non_prog_key in (".", "SQRT", "%", "RECIP"):
            b = self._std_buttons.get(non_prog_key)
            if b is not None:
                b.set_sensitive(not is_prog)

    def _refresh_display(self) -> None:
        raw = self.engine.get_display_text()
        if self.engine.error_key is not None:
            disp = self._t(raw)
        else:
            disp = raw

        self.lbl_value.set_text(disp)
        self.lbl_history.set_text(self.engine.get_history_text())
        self.lbl_mem.set_text("M" if self.engine.has_memory() else "")
        if self.show_history:
            self._refresh_history_pane()

        # Auto-shrink LCD readout font smoothly based on mode width and text length
        for cls in ("lcd-sz-xl", "lcd-sz-lg", "lcd-sz-md", "lcd-sz-sm", "lcd-sz-xs"):
            self.lbl_value.remove_css_class(cls)
        n = len(disp)
        wide = self.engine.mode != "standard"
        if self.engine.error_key is not None:
            sz = "lcd-sz-md" if not wide else "lcd-sz-lg"
        elif not wide:
            if n <= 13:
                sz = "lcd-sz-xl"
            elif n <= 16:
                sz = "lcd-sz-lg"
            elif n <= 20:
                sz = "lcd-sz-md"
            elif n <= 25:
                sz = "lcd-sz-sm"
            else:
                sz = "lcd-sz-xs"
        else:
            if n <= 25:
                sz = "lcd-sz-xl"
            elif n <= 32:
                sz = "lcd-sz-lg"
            elif n <= 40:
                sz = "lcd-sz-md"
            elif n <= 52:
                sz = "lcd-sz-sm"
            else:
                sz = "lcd-sz-xs"
        self.lbl_value.add_css_class(sz)

        # Refresh 64-bit interactive bit-panel if in Programmer mode
        if self.engine.mode == "programmer":
            u = self.engine.get_unsigned_int()
            bits = self.engine.prog_bits
            for i, btn in enumerate(self._bit_buttons):
                enabled = i < bits
                btn.set_sensitive(enabled)
                bit_val = ((u >> i) & 1) if enabled else 0
                btn.set_label("1" if bit_val else "0")
                if bit_val and enabled:
                    btn.add_css_class("bit-one")
                else:
                    btn.remove_css_class("bit-one")

    # ------------------------------------------------------------------
    # Clipboard & Clear History
    # ------------------------------------------------------------------

    def _copy_text_to_clipboard(self, text: str) -> None:
        if not text:
            return
        try:
            self.get_clipboard().set(text)
        except Exception:
            pass

    def _do_copy(self) -> None:
        self._copy_text_to_clipboard(self.engine.get_copy_text())

    def _do_paste(self) -> None:
        try:
            self.get_clipboard().read_text_async(None, self._on_paste_ready)
        except Exception:
            pass

    def _on_paste_ready(self, clipboard: Gdk.Clipboard, result: Gio.AsyncResult) -> None:
        try:
            text = clipboard.read_text_finish(result)
        except Exception:
            return
        if text and self.engine.paste_text(text):
            self._refresh_display()

    def _do_clear_history(self) -> None:
        self._editing_history_idx = None
        self.engine.clear_history_only()
        self._refresh_display()
        self._save_prefs()

    # ------------------------------------------------------------------
    # Keyboard Controller & Physical Key Flash
    # ------------------------------------------------------------------

    def _flash_key(self, key_id: str) -> None:
        btn = self._key_buttons.get(key_id)
        if btn is None or not btn.get_sensitive():
            return
        btn.add_css_class("key-pressed")

        def unflash() -> bool:
            btn.remove_css_class("key-pressed")
            return False

        GLib.timeout_add(95, unflash)

    def _focus_is_text_entry(self) -> bool:
        w = self.get_focus()
        while w is not None:
            if isinstance(w, (Gtk.Text, Gtk.Entry, Gtk.SpinButton)):
                return True
            w = w.get_parent()
        return False

    def _setup_keyboard(self) -> None:
        ctrl = Gtk.EventControllerKey()
        ctrl.connect("key-pressed", self._on_key_pressed)
        self.add_controller(ctrl)

    def _on_key_pressed(
        self,
        _ctrl: Gtk.EventControllerKey,
        keyval: int,
        _keycode: int,
        state: Gdk.ModifierType,
    ) -> bool:
        alt = bool(state & Gdk.ModifierType.ALT_MASK)
        mod_ctrl = bool(state & Gdk.ModifierType.CONTROL_MASK)

        # Global View / Panel & Menubar Mnemonic Accelerators
        if alt and not mod_ctrl:
            lk = Gdk.keyval_to_lower(keyval)
            if keyval in (Gdk.KEY_1, Gdk.KEY_KP_1):
                self.set_mode("standard")
                return True
            if keyval in (Gdk.KEY_2, Gdk.KEY_KP_2):
                self.set_mode("scientific")
                return True
            if keyval in (Gdk.KEY_3, Gdk.KEY_KP_3):
                self.set_mode("programmer")
                return True
            if keyval in (Gdk.KEY_4, Gdk.KEY_KP_4):
                self.set_mode("statistics")
                return True
            if lk == Gdk.KEY_v:
                self._on_view_menu(self.btn_view)
                return True
            if lk == Gdk.KEY_e:
                self._on_edit_menu(self.btn_edit)
                return True
            if lk == Gdk.KEY_h:
                self._on_help_menu(self.btn_help)
                return True

        if mod_ctrl and not alt:
            shift = bool(state & Gdk.ModifierType.SHIFT_MASK)
            lk = Gdk.keyval_to_lower(keyval)
            if keyval == Gdk.KEY_F4:
                self.set_side_panel("none")
                return True
            if lk == Gdk.KEY_h and not shift:
                self._toggle_history_pane()
                return True
            if lk == Gdk.KEY_d and shift:
                self._do_clear_history()
                return True
            if lk == Gdk.KEY_u:
                self.set_side_panel("none" if self.side_panel_mode == "unit" else "unit")
                return True
            if lk == Gdk.KEY_e:
                self.set_side_panel("none" if self.side_panel_mode == "date" else "date")
                return True
            if not self._focus_is_text_entry():
                if lk == Gdk.KEY_c:
                    self._do_copy()
                    return True
                if lk == Gdk.KEY_v:
                    self._do_paste()
                    return True
                if lk == Gdk.KEY_l:
                    self._flash_key("MC")
                    self._invoke_action(self.engine.mem_clear)
                    return True
                if lk == Gdk.KEY_r:
                    self._flash_key("MR")
                    self._invoke_action(self.engine.mem_recall)
                    return True
                if lk == Gdk.KEY_m:
                    self._flash_key("MS")
                    self._invoke_action(self.engine.mem_store)
                    return True
                if lk == Gdk.KEY_p:
                    self._flash_key("M+")
                    self._invoke_action(self.engine.mem_add)
                    return True
                if lk == Gdk.KEY_q:
                    self._flash_key("M-")
                    self._invoke_action(self.engine.mem_sub)
                    return True

        # Do not hijack typing when user is focused in Unit/Date entries
        if self._focus_is_text_entry() or alt or mod_ctrl:
            return False

        # Digits 0-9 (main row + numpad)
        digit_map = {
            Gdk.KEY_0: "0", Gdk.KEY_KP_0: "0",
            Gdk.KEY_1: "1", Gdk.KEY_KP_1: "1",
            Gdk.KEY_2: "2", Gdk.KEY_KP_2: "2",
            Gdk.KEY_3: "3", Gdk.KEY_KP_3: "3",
            Gdk.KEY_4: "4", Gdk.KEY_KP_4: "4",
            Gdk.KEY_5: "5", Gdk.KEY_KP_5: "5",
            Gdk.KEY_6: "6", Gdk.KEY_KP_6: "6",
            Gdk.KEY_7: "7", Gdk.KEY_KP_7: "7",
            Gdk.KEY_8: "8", Gdk.KEY_KP_8: "8",
            Gdk.KEY_9: "9", Gdk.KEY_KP_9: "9",
        }
        if keyval in digit_map:
            d = digit_map[keyval]
            self._flash_key(d)
            self._invoke_action(lambda ch=d: self.engine.input_digit(ch))
            return True

        # Hex digits A-F in Programmer Hex mode
        if self.engine.mode == "programmer" and self.engine.prog_base == 16:
            ch = chr(Gdk.keyval_to_unicode(keyval)).upper() if Gdk.keyval_to_unicode(keyval) else ""
            if ch in "ABCDEF":
                self._flash_key(f"hex:{ch}")
                self._invoke_action(lambda c=ch: self.engine.input_digit(c))
                return True

        if keyval in (Gdk.KEY_period, Gdk.KEY_KP_Decimal):
            self._flash_key(".")
            self._invoke_action(self.engine.input_decimal_point)
            return True

        op_map = {
            Gdk.KEY_plus: "+", Gdk.KEY_KP_Add: "+",
            Gdk.KEY_minus: "-", Gdk.KEY_KP_Subtract: "-",
            Gdk.KEY_asterisk: "*", Gdk.KEY_KP_Multiply: "*",
            Gdk.KEY_slash: "/", Gdk.KEY_KP_Divide: "/",
        }
        if keyval in op_map:
            op = op_map[keyval]
            self._flash_key(op)
            self._invoke_action(lambda o=op: self.engine.input_operator(o))
            return True

        if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_equal, Gdk.KEY_KP_Equal):
            self._flash_key("=")
            self._invoke_action(self.engine.evaluate)
            return True

        if keyval == Gdk.KEY_BackSpace:
            self._flash_key("BS")
            self._invoke_action(self.engine.backspace)
            return True

        if keyval == Gdk.KEY_Delete:
            self._flash_key("CE")
            self._invoke_action(self.engine.clear_entry)
            return True

        if keyval == Gdk.KEY_Escape:
            self._flash_key("C")
            self._invoke_action(self.engine.clear_all)
            return True

        if keyval == Gdk.KEY_percent:
            self._flash_key("%")
            self._invoke_action(self.engine.percent)
            return True

        if keyval == Gdk.KEY_F9:
            self._flash_key("NEG")
            self._invoke_action(self.engine.negate)
            return True

        if keyval == Gdk.KEY_parenleft and self.engine.mode != "standard":
            self._flash_key("sci:(" if self.engine.mode == "scientific" else "prog:(")
            self._invoke_action(self.engine.input_open_paren)
            return True

        if keyval == Gdk.KEY_parenright and self.engine.mode != "standard":
            self._flash_key("sci:)" if self.engine.mode == "scientific" else "prog:)")
            self._invoke_action(self.engine.input_close_paren)
            return True

        if keyval == Gdk.KEY_asciicircum and self.engine.mode == "scientific":
            self._flash_key("sci:pow")
            self._invoke_action(lambda: self.engine.input_operator("pow"))
            return True

        if keyval == Gdk.KEY_exclam and self.engine.mode == "scientific":
            self._flash_key("sci:fact")
            self._invoke_action(lambda: self.engine.apply_unary("fact"))
            return True

        if keyval == Gdk.KEY_at and self.engine.mode != "programmer":
            self._flash_key("SQRT")
            self._invoke_action(lambda: self.engine.apply_unary("sqrt"))
            return True

        if Gdk.keyval_to_lower(keyval) == Gdk.KEY_r and self.engine.mode != "programmer":
            self._flash_key("RECIP")
            self._invoke_action(lambda: self.engine.apply_unary("recip"))
            return True

        lk_plain = Gdk.keyval_to_lower(keyval)

        # Win7 Programmer mode shortcuts (F2-F8, F12, &, |, ~, ^, <, >)
        if self.engine.mode == "programmer":
            prog_word_keys = {
                Gdk.KEY_F12: 64,
                Gdk.KEY_F2: 32,
                Gdk.KEY_F3: 16,
                Gdk.KEY_F4: 8,
            }
            if keyval in prog_word_keys:
                bits = prog_word_keys[keyval]
                self._word_radios[bits].set_active(True)
                return True
            prog_base_keys = {
                Gdk.KEY_F5: 16,
                Gdk.KEY_F6: 10,
                Gdk.KEY_F7: 8,
                Gdk.KEY_F8: 2,
            }
            if keyval in prog_base_keys:
                base = prog_base_keys[keyval]
                self._base_radios[base].set_active(True)
                return True
            if keyval == Gdk.KEY_ampersand:
                self._flash_key("prog:and")
                self._invoke_action(lambda: self.engine.input_operator("And"))
                return True
            if keyval == Gdk.KEY_bar:
                self._flash_key("prog:or")
                self._invoke_action(lambda: self.engine.input_operator("Or"))
                return True
            if keyval == Gdk.KEY_asciitilde:
                self._flash_key("prog:not")
                self._invoke_action(lambda: self.engine.apply_unary("Not"))
                return True
            if keyval == Gdk.KEY_asciicircum:
                self._flash_key("prog:xor")
                self._invoke_action(lambda: self.engine.input_operator("Xor"))
                return True
            if keyval == Gdk.KEY_less:
                self._flash_key("prog:lsh")
                self._invoke_action(lambda: self.engine.input_operator("Lsh"))
                return True
            if keyval == Gdk.KEY_greater:
                self._flash_key("prog:rsh")
                self._invoke_action(lambda: self.engine.input_operator("Rsh"))
                return True

        # Win7 Scientific mode shortcuts (F3-F5, i, v, s, o, t, n, l, p, y, #)
        if self.engine.mode == "scientific":
            if keyval == Gdk.KEY_F3:
                self.rad_deg.set_active(True)
                return True
            if keyval == Gdk.KEY_F4:
                self.rad_rad.set_active(True)
                return True
            if keyval == Gdk.KEY_F5:
                self.rad_grad.set_active(True)
                return True
            if lk_plain == Gdk.KEY_i:
                self._flash_key("sci:inv")
                self._invoke_action(self._toggle_inv)
                return True
            if lk_plain == Gdk.KEY_v:
                self._flash_key("sci:fe")
                self._invoke_action(self._toggle_fe)
                return True
            if lk_plain == Gdk.KEY_s:
                self._flash_key("sci:sin")
                self._invoke_action(lambda: self._run_sci_unary("sin"))
                return True
            if lk_plain == Gdk.KEY_o:
                self._flash_key("sci:cos")
                self._invoke_action(lambda: self._run_sci_unary("cos"))
                return True
            if lk_plain == Gdk.KEY_t:
                self._flash_key("sci:tan")
                self._invoke_action(lambda: self._run_sci_unary("tan"))
                return True
            if lk_plain == Gdk.KEY_n:
                self._flash_key("sci:ln")
                self._invoke_action(lambda: self._run_sci_unary("ln"))
                return True
            if lk_plain == Gdk.KEY_l:
                self._flash_key("sci:log")
                self._invoke_action(lambda: self._run_sci_unary("log"))
                return True
            if lk_plain == Gdk.KEY_p:
                self._flash_key("sci:pi")
                self._invoke_action(lambda: self._run_sci_const("pi"))
                return True
            if lk_plain == Gdk.KEY_y:
                self._flash_key("sci:pow")
                self._invoke_action(lambda: self.engine.input_operator("pow"))
                return True
            if keyval == Gdk.KEY_numbersign:
                self._flash_key("sci:cube")
                self._invoke_action(lambda: self._run_sci_unary("cube"))
                return True

        # Win7 Statistics mode shortcuts (Insert=Add, d=CAD, a=Mean, s=Sum)
        if self.engine.mode == "statistics":
            if keyval in (Gdk.KEY_Insert, Gdk.KEY_KP_Insert):
                self._flash_key("stat:add")
                self._invoke_action(self._on_stat_add)
                return True
            if lk_plain == Gdk.KEY_d:
                self._flash_key("stat:cad")
                self._invoke_action(lambda: self._run_stat_op("cad"))
                return True
            if lk_plain == Gdk.KEY_a:
                self._flash_key("stat:mean")
                self._invoke_action(lambda: self._run_stat_op("mean"))
                return True
            if lk_plain == Gdk.KEY_s:
                self._flash_key("stat:sum_x")
                self._invoke_action(lambda: self._run_stat_op("sum_x"))
                return True

        return False

    # ------------------------------------------------------------------
    # Unit Conversion Handlers
    # ------------------------------------------------------------------

    def _populate_unit_dropdowns(self, cat_idx: int, from_idx: int = 0, to_idx: int = 1) -> None:
        self._unit_updating = True
        try:
            _, units = UNIT_CATEGORIES[cat_idx]
            labels = [self._t(uk) for uk, _ in units]
            self.dd_unit_from.set_model(Gtk.StringList.new(labels))
            self.dd_unit_to.set_model(Gtk.StringList.new(labels))
            self.dd_unit_from.set_selected(min(from_idx, len(labels) - 1))
            self.dd_unit_to.set_selected(min(to_idx, len(labels) - 1))
        finally:
            self._unit_updating = False
        self._convert_from_to()

    def _on_unit_cat_changed(self, _dd: Gtk.DropDown, _pspec: Any) -> None:
        if self._unit_updating:
            return
        cat_idx = self.dd_unit_cat.get_selected()
        if cat_idx >= len(UNIT_CATEGORIES):
            return
        # Pick sensible popular default pairs per category
        defaults = {
            0: (4, 6),  # Length: m -> in
            1: (2, 5),  # Weight: kg -> lb
            2: (0, 1),  # Temp: C -> F
            3: (2, 6),  # Area: m² -> ft²
            4: (1, 9),  # Volume: L -> gal
            5: (1, 2),  # Speed: km/h -> mph
            6: (3, 2),  # Time: hr -> min
            7: (4, 3),  # Data: GB -> MB
        }
        fi, ti = defaults.get(cat_idx, (0, 1))
        self._populate_unit_dropdowns(cat_idx, fi, ti)

    def _on_unit_selection_changed(self, _dd: Gtk.DropDown, _pspec: Any) -> None:
        if self._unit_updating:
            return
        self._convert_from_to()

    def _on_unit_from_changed(self, _entry: Gtk.Entry) -> None:
        if self._unit_updating:
            return
        self._convert_from_to()

    def _on_unit_to_changed(self, _entry: Gtk.Entry) -> None:
        if self._unit_updating:
            return
        self._convert_to_from()

    def _parse_side_decimal(self, raw: str) -> Decimal | None:
        s = raw.strip().replace(",", "")
        if not s or s in ("-", "+", ".", "-.", "+."):
            return None
        try:
            return Decimal(s)
        except InvalidOperation:
            return None

    def _convert_from_to(self) -> None:
        self._unit_updating = True
        try:
            cat_idx = self.dd_unit_cat.get_selected()
            fi = self.dd_unit_from.get_selected()
            ti = self.dd_unit_to.get_selected()
            if cat_idx >= len(UNIT_CATEGORIES):
                return
            units = UNIT_CATEGORIES[cat_idx][1]
            if fi >= len(units) or ti >= len(units):
                return
            val = self._parse_side_decimal(self.ent_unit_from.get_text())
            if val is None:
                self.ent_unit_to.set_text("")
                return
            res = convert_unit_value(cat_idx, fi, ti, val)
            self.ent_unit_to.set_text(format_decimal_clean(res, max_sig=12))
        except Exception:
            self.ent_unit_to.set_text("")
        finally:
            self._unit_updating = False

    def _convert_to_from(self) -> None:
        self._unit_updating = True
        try:
            cat_idx = self.dd_unit_cat.get_selected()
            fi = self.dd_unit_from.get_selected()
            ti = self.dd_unit_to.get_selected()
            if cat_idx >= len(UNIT_CATEGORIES):
                return
            units = UNIT_CATEGORIES[cat_idx][1]
            if fi >= len(units) or ti >= len(units):
                return
            val = self._parse_side_decimal(self.ent_unit_to.get_text())
            if val is None:
                self.ent_unit_from.set_text("")
                return
            res = convert_unit_value(cat_idx, ti, fi, val)
            self.ent_unit_from.set_text(format_decimal_clean(res, max_sig=12))
        except Exception:
            self.ent_unit_from.set_text("")
        finally:
            self._unit_updating = False

    def _on_unit_swap(self, _btn: Gtk.Button) -> None:
        fi = self.dd_unit_from.get_selected()
        ti = self.dd_unit_to.get_selected()
        self._unit_updating = True
        try:
            self.dd_unit_from.set_selected(ti)
            self.dd_unit_to.set_selected(fi)
        finally:
            self._unit_updating = False
        self._convert_from_to()

    def _on_unit_pull_from_lcd(self, _btn: Gtk.Button) -> None:
        if self.engine.error_key is not None:
            return
        val = Decimal(self.engine.current_int) if self.engine.mode == "programmer" else self.engine.current_dec
        self.ent_unit_from.set_text(format_decimal_clean(val, max_sig=14))

    def _on_unit_push_to_lcd(self, _btn: Gtk.Button) -> None:
        txt = self.ent_unit_to.get_text().strip()
        if txt and self.engine.paste_text(txt):
            self._refresh_display()

    # ------------------------------------------------------------------
    # Date Calculation Handlers
    # ------------------------------------------------------------------

    def _on_date_mode_changed(self, _dd: Gtk.DropDown, _pspec: Any) -> None:
        if self._date_updating:
            return
        idx = self.dd_date_mode.get_selected()
        self.date_diff_box.set_visible(idx == 0)
        self.date_add_box.set_visible(idx == 1)

    def _set_date_from(self, d: datetime.date) -> None:
        self._date_from = d
        self.btn_date_from._date_label.set_text(d.isoformat())  # type: ignore[attr-defined]
        self._update_date_diff()

    def _set_date_to(self, d: datetime.date) -> None:
        self._date_to = d
        self.btn_date_to._date_label.set_text(d.isoformat())  # type: ignore[attr-defined]
        self._update_date_diff()

    def _set_date_add_base(self, d: datetime.date) -> None:
        self._date_add_base = d
        self.btn_date_add_base._date_label.set_text(d.isoformat())  # type: ignore[attr-defined]
        self._update_date_addsub()

    def _update_date_diff(self) -> None:
        y, m, w, d, total = compute_date_diff(self._date_from, self._date_to)
        if total == 0:
            self.lbl_date_diff_main.set_text(self._t("date.same"))
            self.lbl_date_diff_sub.set_text("")
            return
        is_cjk = self.i18n.lang in ("zh-CN", "zh-TW", "ja", "ko")
        sep = " " if is_cjk else ", "
        parts: list[str] = []
        if y:
            u = self._t("date.u_year" if y == 1 else "date.u_years")
            parts.append(f"{y}{u}" if is_cjk else f"{y} {u}")
        if m:
            u = self._t("date.u_month" if m == 1 else "date.u_months")
            parts.append(f"{m}{u}" if is_cjk else f"{m} {u}")
        if w:
            u = self._t("date.u_week" if w == 1 else "date.u_weeks")
            parts.append(f"{w}{u}" if is_cjk else f"{w} {u}")
        if d:
            u = self._t("date.u_day" if d == 1 else "date.u_days")
            parts.append(f"{d}{u}" if is_cjk else f"{d} {u}")
        self.lbl_date_diff_main.set_text(sep.join(parts))
        total_txt = self._t("date.total_day_one") if total == 1 else self._t("date.total_days", n=f"{total:,}")
        self.lbl_date_diff_sub.set_text(total_txt)

    def _update_date_addsub(self) -> None:
        res = add_or_subtract_date(
            self._date_add_base,
            self.spin_years.get_value_as_int(),
            self.spin_months.get_value_as_int(),
            self.spin_days.get_value_as_int(),
            add=self.rad_date_add.get_active(),
        )
        wdays = self._t("date.weekdays").split(",")
        wd = wdays[res.weekday()] if len(wdays) == 7 else ""
        self.lbl_date_add_res.set_text(f"{res.isoformat()} ({wd})" if wd else res.isoformat())

    # ------------------------------------------------------------------
    # Live 5-Language Reload (Aero7 Glass GSettings Bridge)
    # ------------------------------------------------------------------

    def _on_lang_changed(self, *_args: Any) -> None:
        self.i18n.refresh()
        self._apply_language()

    def _apply_language(self) -> None:
        self.set_aero_title(self._t("app.title"))
        self.btn_view.set_label(self._t("menu.view"))
        self.btn_edit.set_label(self._t("menu.edit"))
        self.btn_help.set_label(self._t("menu.help"))

        self.rad_deg.set_label(self._t("sci.deg"))
        self.rad_rad.set_label(self._t("sci.rad"))
        self.rad_grad.set_label(self._t("sci.grad"))

        for base_val, key in ((16, "prog.hex"), (10, "prog.dec"), (8, "prog.oct"), (2, "prog.bin")):
            self._base_radios[base_val].set_label(self._t(key))
        for bit_val, key in ((64, "prog.qword"), (32, "prog.dword"), (16, "prog.word"), (8, "prog.byte")):
            self._word_radios[bit_val].set_label(self._t(key))

        # Unit panel labels & dropdowns (preserving selection)
        self.lbl_unit_header.set_text(self._t("unit.header"))
        self.lbl_unit_from.set_text(self._t("unit.from"))
        self.lbl_unit_to.set_text(self._t("unit.to"))
        self.btn_unit_swap.set_tooltip_text(self._t("unit.swap_tip"))
        self.btn_unit_pull.set_tooltip_text(self._t("unit.pull_tip"))
        self.btn_unit_push.set_tooltip_text(self._t("unit.push_tip"))

        cur_cat = self.dd_unit_cat.get_selected()
        cur_fi = self.dd_unit_from.get_selected()
        cur_ti = self.dd_unit_to.get_selected()
        self._unit_updating = True
        try:
            self.dd_unit_cat.set_model(Gtk.StringList.new([self._t(k) for k, _ in UNIT_CATEGORIES]))
            self.dd_unit_cat.set_selected(min(cur_cat, len(UNIT_CATEGORIES) - 1))
        finally:
            self._unit_updating = False
        self._populate_unit_dropdowns(min(cur_cat, len(UNIT_CATEGORIES) - 1), cur_fi, cur_ti)

        # Date panel labels & dropdowns (preserving selection)
        self.lbl_date_header.set_text(self._t("date.header"))
        self.lbl_date_from.set_text(self._t("date.from"))
        self.lbl_date_to.set_text(self._t("date.to"))
        self.lbl_date_diff_title.set_text(self._t("date.diff"))
        self.lbl_date_add_from.set_text(self._t("date.from"))
        self.rad_date_add.set_label(self._t("date.add"))
        self.rad_date_sub.set_label(self._t("date.subtract"))
        self.lbl_spin_y.set_text(self._t("date.years"))
        self.lbl_spin_m.set_text(self._t("date.months"))
        self.lbl_spin_d.set_text(self._t("date.days"))
        self.lbl_date_res_title.set_text(self._t("date.result_date"))

        cur_dmode = self.dd_date_mode.get_selected()
        self._date_updating = True
        try:
            self.dd_date_mode.set_model(
                Gtk.StringList.new([self._t("date.mode_diff"), self._t("date.mode_addsub")])
            )
            self.dd_date_mode.set_selected(min(cur_dmode, 1))
        finally:
            self._date_updating = False

        self._update_date_diff()
        self._update_date_addsub()
        if self.side_panel_mode in WORKSHEET_PANELS:
            self._configure_worksheet_ui(self.side_panel_mode, reset_defaults=False)
        self.btn_stat_add.set_label(self._t("stat.add"))
        self.btn_stat_cad.set_label(self._t("stat.cad"))
        self._refresh_stat_dataset()
        self._refresh_display()


# ---------------------------------------------------------------------------
# GTK4 Application Entry Point (CLI --mode & --panel support)
# ---------------------------------------------------------------------------

_CLI_MODE_ALIASES: dict[str, str] = {
    "standard": "standard",
    "std": "standard",
    "scientific": "scientific",
    "sci": "scientific",
    "programmer": "programmer",
    "prog": "programmer",
    "statistics": "statistics",
    "stat": "statistics",
    "stats": "statistics",
}

_CLI_PANEL_ALIASES: dict[str, str] = {
    "none": "none",
    "basic": "none",
    "conversion": "unit",
    "unit": "unit",
    "date": "date",
    "mortgage": "mortgage",
    "lease": "lease",
    "fuel": "fuel_mpg",
    "fuel_mpg": "fuel_mpg",
    "fuel_l100": "fuel_l100",
}


def _parse_cli_args(argv: list[str]) -> tuple[str | None, str | None]:
    mode: str | None = None
    panel: str | None = None
    i = 0
    while i < len(argv):
        arg = argv[i].strip()
        if arg.startswith("--mode="):
            val = arg.split("=", 1)[1].strip().lower()
            if val in _CLI_MODE_ALIASES:
                mode = _CLI_MODE_ALIASES[val]
        elif arg == "--mode" and i + 1 < len(argv):
            val = argv[i + 1].strip().lower()
            if val in _CLI_MODE_ALIASES:
                mode = _CLI_MODE_ALIASES[val]
            i += 1
        elif arg.startswith("--panel="):
            val = arg.split("=", 1)[1].strip().lower()
            if val in _CLI_PANEL_ALIASES:
                panel = _CLI_PANEL_ALIASES[val]
        elif arg == "--panel" and i + 1 < len(argv):
            val = argv[i + 1].strip().lower()
            if val in _CLI_PANEL_ALIASES:
                panel = _CLI_PANEL_ALIASES[val]
            i += 1
        i += 1
    return mode, panel


class Aero7CalculatorApp(Gtk.Application):
    def __init__(self) -> None:
        super().__init__(
            application_id=APP_ID,
            flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE,
        )
        self._win: Aero7CalculatorWindow | None = None

    def do_activate(self) -> None:
        if self._win is None:
            self._win = Aero7CalculatorWindow(self)
            self._win.connect("destroy", self._on_win_destroy)
        self._win.present()

    def do_command_line(self, command_line: Gio.ApplicationCommandLine) -> int:
        argv = command_line.get_arguments()[1:]
        mode, panel = _parse_cli_args(argv)
        if self._win is None:
            self._win = Aero7CalculatorWindow(
                self,
                initial_mode=mode,
                initial_panel=panel,
            )
            self._win.connect("destroy", self._on_win_destroy)
        else:
            if mode is not None:
                self._win.set_mode(mode)
            if panel is not None:
                self._win.set_side_panel(panel)
        self._win.present()
        return 0

    def _on_win_destroy(self, *_args: Any) -> None:
        self._win = None


def main() -> int:
    app = Aero7CalculatorApp()
    return app.run(sys.argv)


if __name__ == "__main__":
    raise SystemExit(main())
