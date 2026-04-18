from __future__ import annotations

import html
import json
import os
import sys
import threading
import time
import webbrowser
import xml.etree.ElementTree as ET
import tkinter as tk
from dataclasses import dataclass
from datetime import date, datetime, timedelta, time as dt_time
from tkinter import messagebox, ttk
from typing import Dict, List, Optional, Tuple

import urllib.error
import urllib.parse
import urllib.request
import re

try:
    from PIL import Image, ImageTk  # type: ignore
except Exception:  # Pillow may be absent in dev runs
    Image = None  # type: ignore
    ImageTk = None  # type: ignore


FRANKFURTER_API = "https://api.frankfurter.dev/v2"
OPEN_ER_API = "https://open.er-api.com/v6/latest/USD"
APP_TITLE = "汇率查看与换算（Windows 试错版）"
# 窗口标题带上构建标记，便于确认 exe 是否为最新打包版本
APP_BUILD_TAG = "2026-04-20c"

# 下拉列表置顶：美元、卢布、人民币（与界面习惯一致）
PINNED_CURRENCY_ORDER = ("USD", "RUB", "CNY")
PINNED_SEARCH_RANK = {"USD": 0, "RUB": 1, "CNY": 2}

# 常见币种中文（不全；其余使用英文名兜底）
COMMON_CURRENCY_CN: Dict[str, str] = {
    "CNY": "人民币",
    "CNH": "离岸人民币",
    "USD": "美元",
    "EUR": "欧元",
    "GBP": "英镑",
    "RUB": "俄罗斯卢布",
    "JPY": "日元",
    "KRW": "韩元",
    "HKD": "港币",
    "TWD": "新台币",
    "SGD": "新加坡元",
    "AUD": "澳元",
    "CAD": "加元",
    "CHF": "瑞士法郎",
    "SEK": "瑞典克朗",
    "NOK": "挪威克朗",
    "DKK": "丹麦克朗",
    "INR": "印度卢比",
    "THB": "泰铢",
    "TRY": "土耳其里拉",
    "AED": "阿联酋迪拉姆",
    "SAR": "沙特里亚尔",
    "SCR": "塞舌尔卢比",
    "AOA": "安哥拉宽扎",
    "BRL": "巴西雷亚尔",
    "MXN": "墨西哥比索",
    "ZAR": "南非兰特",
    "PLN": "波兰兹罗提",
    "CZK": "捷克克朗",
    "HUF": "匈牙利福林",
    "NZD": "新西兰元",
    "PHP": "菲律宾比索",
    "IDR": "印尼盾",
    "MYR": "马来西亚林吉特",
    "VND": "越南盾",
    "ILS": "以色列新谢克尔",
    "EGP": "埃及镑",
    "PKR": "巴基斯坦卢比",
    "BDT": "孟加拉塔卡",
    "NGN": "尼日利亚奈拉",
    "UAH": "乌克兰格里夫纳",
    "KZT": "哈萨克斯坦坚戈",
    "UZS": "乌兹别克斯坦苏姆",
}


def _parse_iso_date(s: str) -> Optional[date]:
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except Exception:
        return None


_EN_MON = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def _fmt_en_date(di: date) -> str:
    return f"{_EN_MON[di.month - 1]} {di.day}, {di.year}"


def _fmt_en_datetime(dt: datetime) -> str:
    return f"{_EN_MON[dt.month - 1]} {dt.day}, {dt.year} {dt.hour:02d}:{dt.minute:02d}"


def _nice_step(raw_step: float) -> float:
    """
    Choose a "nice" step size close to raw_step.
    """
    if raw_step <= 0:
        return 1.0
    import math

    exp = math.floor(math.log10(raw_step))
    f = raw_step / (10**exp)
    if f <= 1:
        nf = 1
    elif f <= 2:
        nf = 2
    elif f <= 5:
        nf = 5
    else:
        nf = 10
    return nf * (10**exp)


def _nice_bounds(y_min: float, y_max: float, ticks: int = 5) -> Tuple[float, float, float]:
    """
    Returns (nice_min, nice_max, step). Ensures nice_max >= y_max with padding.
    """
    if y_min == y_max:
        y_min -= 1
        y_max += 1
    span = y_max - y_min
    pad = span * 0.10  # leave headroom so the line rarely clips the top border
    y0 = y_min - pad
    y1 = y_max + pad
    raw_step = (y1 - y0) / max(2, ticks)
    step = _nice_step(raw_step)
    import math

    nice_min = math.floor(y0 / step) * step
    nice_max = math.ceil(y1 / step) * step
    # Safety: never clamp below data max
    if nice_max < y_max:
        nice_max = math.ceil(y_max / step) * step
    return nice_min, nice_max, step


def _currency_display_line(code: str, en: str, sym: str, mark_common: bool = False) -> str:
    code = (code or "").upper().strip()
    cn = COMMON_CURRENCY_CN.get(code, "")
    sym = (sym or "").strip()
    if not sym:
        sym = "·"
    if cn:
        base = f"{code} {sym} - {cn}"
    elif en:
        base = f"{code} {sym} - {en}"
    else:
        base = code
    if mark_common:
        return f"{base} 【常用】"
    return base


def _code_from_display_line(line: str) -> Optional[str]:
    line = (line or "").strip()
    if len(line) < 3:
        return None
    token = line.split()[0].strip().upper()
    if len(token) == 3 and token.isalpha():
        return token
    return None


def _has_cjk(s: str) -> bool:
    return any("\u4e00" <= c <= "\u9fff" for c in (s or ""))


def _display_tail(line: str) -> str:
    """币种展示行里「-」后面的名称（中文或英文）。"""
    ln = (line or "").strip()
    if " - " in ln:
        tail = ln.split(" - ", 1)[1].strip()
        # 去掉置顶标记，便于中文搜索匹配名称
        for suf in (" 【常用】", "【常用】"):
            if tail.endswith(suf):
                tail = tail[: -len(suf)].rstrip()
                break
        return tail
    return ""


def _iso_from_display_line(line: str) -> str:
    tok = (line or "").strip().split()
    return tok[0].upper() if tok else ""


def _sort_currency_search_hits(hits: List[str]) -> List[str]:
    """常用币种（USD/RUB/CNY）在命中结果中排在前面，其余按代码排序。"""

    def key(ln: str) -> Tuple[int, str]:
        code = _iso_from_display_line(ln)
        return (PINNED_SEARCH_RANK.get(code, 50), code)

    return sorted(hits, key=key)


def _search_currency_lines(lines: List[str], query: str) -> List[str]:
    """
    搜索规则：
    - 空：全部（列表顺序由加载时决定，常用币种已在顶部）
    - 已是列表中的完整一行：返回全部（下拉展开时需看到所有币种，否则会「有字时下拉为空」）
    - ¥ / ￥ / 元 / 块：仅 CNY
    - 纯拉丁字母（任意长度）：仅按 ISO4217 三字母代码前缀过滤
    - 含汉字：按「-」后名称首字或子串匹配
    - 若含汉字的窄匹配无结果：回退到整行子串匹配
    - 其它：整行不区分大小写子串
    """
    q = (query or "").strip()
    if not q:
        return list(lines)

    # 当前框里就是某一行的完整文案（含「常用」标记）：展开下列表应显示全部选项
    if q in lines:
        return list(lines)

    # 人民币快捷入口
    if q in ("¥", "￥", "元", "块"):
        return [ln for ln in lines if _iso_from_display_line(ln) == "CNY"]

    # 纯拉丁字母：只匹配代码前缀，可连续输入多字母收窄结果
    if q.isascii() and q.isalpha():
        qu = q.upper()
        hits = [ln for ln in lines if _iso_from_display_line(ln).startswith(qu)]
        return _sort_currency_search_hits(hits)

    if _has_cjk(q):
        hits_c: List[str] = []
        for ln in lines:
            tail = _display_tail(ln)
            if not tail:
                continue
            if len(q) == 1:
                if tail.startswith(q):
                    hits_c.append(ln)
            else:
                if q in tail or tail.startswith(q):
                    hits_c.append(ln)
        if hits_c:
            return _sort_currency_search_hits(hits_c)
        # 整行里含代码+「 - 」+ 中文时，上面的匹配会把 q 当「名称子串」而失败，
        # 回退为按整行子串匹配（与 loose 一致）
        ql = q.lower()
        loose_cjk = [ln for ln in lines if ql in ln.lower() or q in ln]
        if loose_cjk:
            return _sort_currency_search_hits(loose_cjk)

    ql = q.lower()
    loose = [ln for ln in lines if ql in ln.lower() or q.upper() in ln.upper()]
    return _sort_currency_search_hits(loose) if loose else []


def _parse_series_ts(s: str) -> Optional[datetime]:
    s = (s or "").strip()
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


def _densify_daily_series_15m(
    series: List[Tuple[str, float]],
    range_id: str,
    step_minutes: int = 15,
) -> List[Tuple[str, float]]:
    """
    将 Frankfurter 的「按日」点，在 1日/5日 视图内按固定步长展开，数值采用「当日有效日终价」在日内常值延伸，
    仅用于增加悬停刻度（非真实 15 分钟市场成交数据）。
    """
    if range_id not in ("1D", "5D") or len(series) < 1:
        return series

    day_pairs: List[Tuple[date, float]] = []
    for ds, v in series:
        d = _parse_iso_date(str(ds).split()[0])
        if d:
            day_pairs.append((d, float(v)))
    if not day_pairs:
        return series
    day_pairs.sort(key=lambda x: x[0])

    end_d = _today()
    if range_id == "1D":
        start_d = end_d - timedelta(days=1)
    else:
        start_d = end_d - timedelta(days=4)

    start_dt = datetime.combine(start_d, dt_time.min)
    end_dt = datetime.combine(end_d, dt_time(23, 45))

    def rate_on_day(td: date) -> float:
        if td < day_pairs[0][0]:
            return day_pairs[0][1]
        last = day_pairs[0][1]
        for d, vv in day_pairs:
            if d > td:
                break
            last = vv
        return last

    out: List[Tuple[str, float]] = []
    cur = start_dt
    while cur <= end_dt:
        out.append((cur.strftime("%Y-%m-%d %H:%M"), rate_on_day(cur.date())))
        cur += timedelta(minutes=step_minutes)

    return out if len(out) >= 8 else series


def _series_to_sorted_knots(series: List[Tuple[str, float]]) -> List[Tuple[datetime, float]]:
    """将 (日期字符串, 汇率) 转为按时间排序的节点，用于插值。"""
    knots: List[Tuple[datetime, float]] = []
    for ds, v in series:
        raw = str(ds).strip().split()[0]
        dt = _parse_series_ts(str(ds).strip())
        if dt is None:
            d = _parse_iso_date(raw)
            if d:
                dt = datetime.combine(d, dt_time.min)
        if dt is None:
            continue
        knots.append((dt, float(v)))
    knots.sort(key=lambda x: x[0])
    return knots


def _lerp_value_at(t: datetime, knots: List[Tuple[datetime, float]]) -> float:
    if not knots:
        return 0.0
    if t <= knots[0][0]:
        return knots[0][1]
    for i in range(1, len(knots)):
        t0, v0 = knots[i - 1]
        t1, v1 = knots[i]
        if t <= t1:
            if t1 <= t0:
                return v1
            a = (t - t0).total_seconds() / max(1e-9, (t1 - t0).total_seconds())
            return v0 + a * (v1 - v0)
    return knots[-1][1]


def _linear_interpolate_series(series: List[Tuple[str, float]], step: timedelta) -> List[Tuple[str, float]]:
    """
    在相邻 API 数据点之间做线性插值，按固定时间步长生成序列，仅用于十字线/悬停更平滑。
    """
    knots = _series_to_sorted_knots(series)
    if len(knots) < 2:
        return list(series)
    t0, t1 = knots[0][0], knots[-1][0]
    if t1 <= t0:
        return list(series)
    out: List[Tuple[str, float]] = []
    t = t0
    while t <= t1:
        out.append((t.strftime("%Y-%m-%d %H:%M"), _lerp_value_at(t, knots)))
        t += step
    # 明显比原始点密才采用，否则退回原始（避免异常短序列）
    return out if len(out) >= len(series) + 5 else list(series)


def _x_tick_indices_time_uniform(n: int, dts: List[Optional[datetime]], tick_count: int) -> List[int]:
    """在时间上均匀取刻度索引，避免同一横坐标标签重复。"""
    if n < 2:
        return [0]
    tick_count = max(2, tick_count)
    valid_i = [i for i in range(n) if dts[i] is not None]
    if len(valid_i) < 2:
        return sorted({int(round(j * (n - 1) / max(1, tick_count - 1))) for j in range(tick_count)})

    t0 = dts[valid_i[0]]
    t1 = dts[valid_i[-1]]
    assert t0 is not None and t1 is not None
    span = max(1.0, (t1 - t0).total_seconds())
    idxs: List[int] = []
    for k in range(tick_count):
        target = t0 + timedelta(seconds=span * k / max(1, tick_count - 1))
        best_i = valid_i[0]
        best_d = 1e30
        for i in valid_i:
            di = dts[i]
            if di is None:
                continue
            dd = abs((di - target).total_seconds())
            if dd < best_d:
                best_d = dd
                best_i = i
        idxs.append(best_i)
    # 去重且保证含首尾
    out = sorted(set(idxs))
    if 0 not in out:
        out = [0] + out
    if (n - 1) not in out:
        out = out + [n - 1]
    return sorted(set(out))


def _app_data_dir() -> str:
    """
    缓存目录：开发版用 %APPDATA%；PyInstaller 单文件版勿用 __file__（多在临时解压目录），
    否则重启后缓存丢失或路径异常。
    """
    if getattr(sys, "frozen", False):
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") or os.path.expanduser("~")
    else:
        base = os.environ.get("APPDATA") or os.path.join(os.path.dirname(os.path.abspath(__file__)), ".appdata")
    path = os.path.join(base, "ExchangeRatesTrial")
    os.makedirs(path, exist_ok=True)
    return path


def _cache_path() -> str:
    return os.path.join(_app_data_dir(), "rates_cache.json")


def _now_ts() -> int:
    return int(time.time())


@dataclass(frozen=True)
class RatesSnapshot:
    base: str
    quote: str
    as_of: str
    rate: float

    @property
    def updated_local_str(self) -> str:
        return self.as_of


class RatesClient:
    def __init__(self, timeout_s: int = 20) -> None:
        self._timeout_s = timeout_s

    def _get_json(self, url: str):
        req = urllib.request.Request(
            url,
            headers={
                # Some environments get 403 without a browser-like UA.
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) ExchangeRatesTrial/1.2",
                "Accept": "application/json",
            },
            method="GET",
        )
        try:
            with urllib.request.urlopen(req, timeout=self._timeout_s) as resp:
                raw = resp.read()
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"HTTP错误：{e.code}") from e
        except urllib.error.URLError as e:
            raise RuntimeError(f"网络错误：{e.reason}") from e

        try:
            data = json.loads(raw.decode("utf-8"))
        except Exception as e:
            raise RuntimeError("解析JSON失败") from e
        if isinstance(data, dict) and "message" in data:
            raise RuntimeError(str(data.get("message")))
        return data

    def fetch_currencies(self) -> List[dict]:
        url = f"{FRANKFURTER_API}/currencies"
        data = self._get_json(url)
        if isinstance(data, list):
            return data
        raise RuntimeError("货币列表返回格式异常")

    def fetch_rate(self, base: str, quote: str) -> RatesSnapshot:
        base = base.upper().strip()
        quote = quote.upper().strip()
        url = f"{FRANKFURTER_API}/rate/{base}/{quote}"
        data = self._get_json(url)
        r = data.get("rate")
        if r is None:
            raise RuntimeError("API未返回rate")
        as_of = str(data.get("date") or "")
        return RatesSnapshot(base=base, quote=quote, as_of=as_of, rate=float(r))

    def fetch_timeseries(
        self,
        base: str,
        quote: str,
        from_date: str,
        to_date: str,
        group: Optional[str] = None,
    ) -> List[Tuple[str, float]]:
        base = base.upper().strip()
        quote = quote.upper().strip()
        # Frankfurter v2 time-series returns a list of {date, base, quote, rate}
        # when querying a single pair (base+quote) over a date range.
        params = f"base={base}&quotes={quote}&from={from_date}&to={to_date}"
        if group:
            params += f"&group={group}"
        url = f"{FRANKFURTER_API}/rates?{params}"
        data = self._get_json(url)
        if isinstance(data, list):
            out: List[Tuple[str, float]] = []
            for item in data:
                if not isinstance(item, dict):
                    continue
                d = item.get("date")
                r = item.get("rate")
                if d and r is not None:
                    out.append((str(d), float(r)))
            out.sort(key=lambda x: x[0])
            return out

        # Backward-compatible parsing (in case API shape differs)
        if isinstance(data, dict) and isinstance(data.get("rates"), dict):
            rates = data["rates"]
            out2: List[Tuple[str, float]] = []
            for d, v in rates.items():
                if isinstance(v, dict) and quote in v:
                    out2.append((str(d), float(v[quote])))
            out2.sort(key=lambda x: x[0])
            return out2

        raise RuntimeError("time series 返回格式异常")

    def fetch_open_er_cross(self, base: str, quote: str) -> Optional[Tuple[float, str]]:
        """
        使用 open.er-api（USD 基准）计算任意两币种的交叉汇率，数值通常更接近搜索/牌价展示，
        与 Frankfurter 官方日终参考价可能不同（与 Edge/LSEG 等也不保证一致）。
        """
        base = base.upper().strip()
        quote = quote.upper().strip()
        if base == quote:
            return None
        req = urllib.request.Request(
            OPEN_ER_API,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) ExchangeRatesTrial/1.3",
                "Accept": "application/json",
            },
            method="GET",
        )
        try:
            with urllib.request.urlopen(req, timeout=max(self._timeout_s, 30)) as resp:
                raw = resp.read()
        except Exception:
            return None
        try:
            data = json.loads(raw.decode("utf-8"))
        except Exception:
            return None
        if not isinstance(data, dict) or data.get("result") != "success":
            return None
        rates = data.get("rates")
        if not isinstance(rates, dict):
            return None
        try:
            rb = float(rates.get(base, 0))
            rq = float(rates.get(quote, 0))
        except (TypeError, ValueError):
            return None
        if rb <= 0 or rq <= 0:
            return None
        # 1 USD = rb base, 1 USD = rq quote  =>  1 base = rq/rb quote
        rate = rq / rb
        meta = str(data.get("time_last_update_utc") or "")
        return (rate, meta)


class RatesCache:
    def load(self) -> Optional[RatesSnapshot]:
        path = _cache_path()
        if not os.path.exists(path):
            return None
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                return None
            return RatesSnapshot(
                base=str(data.get("base") or "CNY"),
                quote=str(data.get("quote") or "RUB"),
                as_of=str(data.get("as_of") or "-"),
                rate=float(data.get("rate") or 0.0),
            )
        except Exception:
            return None

    def save(self, snap: RatesSnapshot) -> None:
        path = _cache_path()
        tmp = path + ".tmp"
        payload = {
            "saved_at_unix": _now_ts(),
            "base": snap.base,
            "quote": snap.quote,
            "as_of": snap.as_of,
            "rate": snap.rate,
        }
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False)
        os.replace(tmp, path)


def _fmt_num(x: float) -> str:
    s = f"{x:,.6f}".rstrip("0").rstrip(".")
    return s if s else "0"


def safe_float(s: str) -> Optional[float]:
    try:
        s2 = s.strip()
        if not s2:
            return None
        return float(s2)
    except Exception:
        return None


def _today() -> date:
    return datetime.now().date()


def _range_to_dates(r: str) -> Tuple[str, str, Optional[str]]:
    """
    Returns (from, to, group) where group optionally downsamples.
    """
    end = _today()
    # 与界面文案一致：1日≈1个日历日窗口、5日≈5个日历日（外汇按日，周末可能无新点）
    if r == "1D":
        start = end - timedelta(days=1)
        group = None
    elif r == "5D":
        start = end - timedelta(days=4)
        group = None
    elif r == "1M":
        start = end - timedelta(days=30)
        group = None
    elif r == "1Y":
        start = end - timedelta(days=365)
        group = "week"
    elif r == "5Y":
        start = end - timedelta(days=365 * 5)
        group = "month"
    elif r == "MAX":
        # 「最大」= 在接口允许范围内尽量长的历史。从 1990+quarter 起请求易触发 HTTP 422，
        # 改为约 30 年 + 按年聚合，稳定可加载。
        start = end - timedelta(days=365 * 30)
        group = "year"
    else:
        start = end - timedelta(days=365)
        group = "week"
    return (start.isoformat(), end.isoformat(), group)


# --- 财经 RSS（第三方聚合；版面内仅显示标题+来源名称，整链在浏览器打开）---
RSS_FEEDS: List[Tuple[str, str]] = [
    (
        "Google 新闻 · 外汇/汇率",
        "https://news.google.com/rss/search?q=forex+OR+FX+OR+%E6%B1%87%E7%8E%87&hl=zh-CN&gl=CN&ceid=CN:zh-Hans",
    ),
    (
        "Google 新闻 · 股市/公司",
        "https://news.google.com/rss/search?q=%E8%82%A1%E5%B8%82+OR+stock+market+OR+IPO&hl=zh-CN&gl=CN&ceid=CN:zh-Hans",
    ),
    ("纽约时报 · 商业", "https://rss.nytimes.com/services/xml/rss/nyt/Business.xml"),
    ("BBC · 商业", "http://feeds.bbci.co.uk/news/business/rss.xml"),
    ("Yahoo Finance · 头条", "https://finance.yahoo.com/news/rssindex"),
    ("CNBC · 头条", "https://www.cnbc.com/id/100003114/device/rss/rss.html"),
    ("MarketWatch · 头条", "https://feeds.marketwatch.com/marketwatch/topstories/"),
    (
        "Google 新闻 · 宏观/央行",
        "https://news.google.com/rss/search?q=%E5%A4%AE%E8%A1%8C+OR+GDP+OR+inflation+OR+%E9%99%8D%E6%81%AF&hl=zh-CN&gl=CN&ceid=CN:zh-Hans",
    ),
]


@dataclass
class RssEntry:
    title: str
    link: str
    pub: str
    image_url: str = ""


def _http_get(url: str, timeout_s: int = 22, accept: str = "application/rss+xml, application/xml, text/xml, */*") -> bytes:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) ExchangeRatesTrial/1.4",
            "Accept": accept,
        },
        method="GET",
    )
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        return resp.read()


def _extract_og_image_url(html_bytes: bytes, page_url: str) -> str:
    """
    尝试从网页抓取 og:image / twitter:image，用于 RSS 未提供缩略图时的焦点图。
    只做轻量正则，不引入解析依赖。
    """
    try:
        text = html_bytes.decode("utf-8", errors="ignore")
    except Exception:
        return ""
    # common meta tags
    patterns = [
        r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']',
        r'<meta[^>]+name=["\']twitter:image["\'][^>]+content=["\']([^"\']+)["\']',
        r'<meta[^>]+name=["\']twitter:image:src["\'][^>]+content=["\']([^"\']+)["\']',
    ]
    for pat in patterns:
        m = re.search(pat, text, flags=re.IGNORECASE)
        if m:
            u = (m.group(1) or "").strip()
            if u:
                return urllib.parse.urljoin(page_url, u)
    return ""


def _photo_from_bytes(image_bytes: bytes, max_w: int, max_h: int) -> Optional[tk.PhotoImage]:
    """
    将图片 bytes 变成可用于 Tk 的 PhotoImage。
    - 优先 Pillow（支持 JPEG/PNG/WebP 等并可缩放）
    - 退回 Tk 原生 PhotoImage（通常仅 PNG/GIF）
    """
    if not image_bytes:
        return None
    if Image is not None and ImageTk is not None:
        try:
            from io import BytesIO

            im = Image.open(BytesIO(image_bytes))
            im = im.convert("RGB") if im.mode not in ("RGB", "RGBA") else im
            im.thumbnail((max_w, max_h))
            return ImageTk.PhotoImage(im)
        except Exception:
            pass
    try:
        ph = tk.PhotoImage(data=image_bytes)
        for _ in range(6):
            if ph.width() <= max_w and ph.height() <= max_h:
                break
            ph = ph.subsample(2, 2)
        return ph
    except Exception:
        return None

def _rss_item_image_url(item: ET.Element) -> str:
    """从 RSS item 中尽量提取缩略图 URL（media / enclosure）。"""
    for el in item.iter():
        tag = el.tag.split("}")[-1] if "}" in el.tag else el.tag
        if tag == "thumbnail" and el.get("url"):
            return (el.get("url") or "").strip()
        if tag == "content":
            if (el.get("medium") or "").lower() == "image" and el.get("url"):
                return (el.get("url") or "").strip()
            typ = (el.get("type") or "").lower()
            if typ.startswith("image/") and el.get("url"):
                return (el.get("url") or "").strip()
        if tag == "enclosure":
            typ = (el.get("type") or "").lower()
            if typ.startswith("image/"):
                u = (el.get("url") or "").strip()
                if u:
                    return u
    return ""


def _link_site_label(url: str) -> str:
    """用于界面展示的来源名称（不显示整段 URL）。"""
    if not (url or "").strip():
        return "原文"
    try:
        p = urllib.parse.urlparse(url.strip())
        host = (p.netloc or "").lower()
    except Exception:
        return "原文"
    if host.startswith("www."):
        host = host[4:]
    if not host:
        return "原文"
    aliases = {
        "news.google.com": "Google 新闻",
        "www.nytimes.com": "纽约时报",
        "nytimes.com": "纽约时报",
        "bbc.co.uk": "BBC",
        "bbc.com": "BBC",
        "yahoo.com": "Yahoo Finance",
        "finance.yahoo.com": "Yahoo Finance",
        "cnbc.com": "CNBC",
        "marketwatch.com": "MarketWatch",
        "ft.com": "金融时报",
        "reuters.com": "路透",
        "thepaper.cn": "澎湃新闻",
        "wallstreetcn.com": "华尔街见闻",
    }
    for k, v in aliases.items():
        if host == k or host.endswith("." + k):
            return v
    return host


def _hero_score(e: RssEntry) -> int:
    t = (e.title or "") + " " + (e.link or "")
    low = t.lower()
    score = 0
    for kw in ("汇率", "人民币", "美元", "外汇", "换汇", "Forex", "FX", "降息", "央行", "加息", "日元", "欧元"):
        if kw in t or kw.lower() in low:
            score += 4
    for kw in ("股市", "纳指", "标普", "证券", "stock", "IPO", "Nasdaq"):
        if kw in t or kw.lower() in low:
            score += 2
    return score


def _primary_category(title: str) -> str:
    t = title or ""
    low = t.lower()
    fx = ("汇率", "外汇", "换汇", "美元", "人民币", "欧元", "日元", "英镑", "forex", "fx ", "cny", "usd", "eur/")
    if any(k in t for k in fx[:8]) or any(k in low for k in ("forex", "currency", "exchange rate")):
        return "汇市·汇率"
    st = ("股市", "股票", "纳指", "标普", "证券", "IPO", "财报", "stock", "nasdaq", "s&p", "equity")
    if any(k in t for k in st[:7]) or any(k in low for k in ("stock market", "stocks ", "share price")):
        return "股市·公司"
    ma = ("央行", "降息", "加息", "通胀", "GDP", "赤字", "财政", "货币", "fed ", "ecb ", "利率", "宏观")
    if any(k in t for k in ma) or any(k in low for k in ("inflation", "interest rate", "central bank")):
        return "宏观·政策"
    return "国际·全景"


def _strip_cdata(s: str) -> str:
    s = (s or "").strip()
    if s.startswith("<![CDATA[") and s.endswith("]]>"):
        return s[9:-3].strip()
    return s


def _parse_rss_entries(xml_bytes: bytes, limit: int) -> List[RssEntry]:
    """解析 RSS 2.0 / Atom，返回 RssEntry（含可选缩略图）。"""
    text = xml_bytes.decode("utf-8", errors="replace").lstrip("\ufeff")
    root = ET.fromstring(text)
    out: List[RssEntry] = []
    channel = root.find("channel")
    if channel is not None:
        for item in channel.findall("item"):
            if len(out) >= limit:
                break
            title_el = item.find("title")
            link_el = item.find("link")
            pub_el = item.find("pubDate")
            title = _strip_cdata((title_el.text if title_el is not None else "") or "")
            title = html.unescape(title)
            link = ((link_el.text if link_el is not None else "") or "").strip()
            pub = ((pub_el.text if pub_el is not None else "") or "").strip()
            img = _rss_item_image_url(item)
            if title:
                out.append(RssEntry(title=title, link=link, pub=pub, image_url=img))
        return out
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    for entry in root.findall("atom:entry", ns):
        if len(out) >= limit:
            break
        t_el = entry.find("atom:title", ns)
        title = html.unescape(_strip_cdata((t_el.text if t_el is not None else "") or ""))
        link = ""
        for le in entry.findall("atom:link", ns):
            if (le.get("rel") or "alternate") == "alternate" and le.get("href"):
                link = (le.get("href") or "").strip()
                break
        if not link:
            le = entry.find("atom:link", ns)
            if le is not None and le.get("href"):
                link = (le.get("href") or "").strip()
        if not link:
            alt = entry.find("atom:id", ns)
            if alt is not None and alt.text:
                link = alt.text.strip()
        u_el = entry.find("atom:updated", ns)
        pub = (u_el.text if u_el is not None else "") or ""
        img = _rss_item_image_url(entry)
        if title:
            out.append(RssEntry(title=title, link=link, pub=pub, image_url=img))
    return out


def _fetch_rss_combined() -> Tuple[List[RssEntry], List[str]]:
    """聚合多路 RSS，供「财经资讯」与「走势推演」共用。"""
    combined: List[RssEntry] = []
    seen: set[str] = set()
    errors: List[str] = []
    per_feed = 28
    for src_name, url in RSS_FEEDS:
        try:
            data = _http_get(url, 28)
            rows = _parse_rss_entries(data, per_feed)
            for e in rows:
                key = (e.title or "")[:220]
                if not key or key in seen:
                    continue
                seen.add(key)
                combined.append(e)
        except Exception as ex:
            errors.append(f"{src_name}：{ex}")
    return combined[:120], errors


# 标题措辞粗分（中英常见媒体用词；与汇率数值无关，非线性外推）
_FOREX_TONE_POS = (
    "升值",
    "走强",
    "上涨",
    "升息",
    "鹰派",
    "hawkish",
    "rally",
    "surge",
    "gain",
    "strength",
    "stronger",
    "突破",
    "利好",
)
_FOREX_TONE_NEG = (
    "贬值",
    "走弱",
    "下跌",
    "降息",
    "鸽派",
    "dovish",
    "slump",
    "plunge",
    "weakness",
    "weaker",
    "tumble",
    "跌破",
    "利空",
)


def _forecast_title_tone_delta(title: str) -> int:
    t = (title or "").lower()
    p = sum(1 for w in _FOREX_TONE_POS if w.lower() in t)
    n = sum(1 for w in _FOREX_TONE_NEG if w.lower() in t)
    if p == 0 and n == 0:
        return 0
    if p > n:
        return 1
    if n > p:
        return -1
    return 0


def _forecast_match_terms_for_pair(base: str, quote: str) -> List[str]:
    b, q = (base or "").upper().strip(), (quote or "").upper().strip()
    terms: List[str] = []
    for code in (b, q):
        if not code:
            continue
        terms.append(code)
        cn = COMMON_CURRENCY_CN.get(code, "")
        if cn:
            terms.append(cn)
        if code == "USD":
            terms.extend(["dollar", "美元", "Fed", "美联储"])
        if code == "EUR":
            terms.extend(["euro", "欧元", "ecb", "欧洲央行"])
        if code == "GBP":
            terms.extend(["pound", "英镑", "boe"])
        if code == "JPY":
            terms.extend(["yen", "日元", "boj"])
        if code in ("CNY", "CNH"):
            terms.extend(["人民币", "yuan", "rmb", "在岸", "离岸", "中国央行"])
        if code == "RUB":
            terms.extend(["卢布", "ruble", "俄国", "俄罗斯"])
        if code == "HKD":
            terms.extend(["港币", "港元", "Hong Kong"])
    terms.extend(["forex", "fx", "汇率", "foreign exchange", "currency"])
    # 稳定去重，保留顺序
    out: List[str] = []
    seen: set[str] = set()
    for t in terms:
        tx = t.strip()
        if not tx or tx.lower() in seen:
            continue
        seen.add(tx.lower())
        out.append(tx)
    return out


def _forecast_relevance_score(title: str, terms: List[str]) -> int:
    t = (title or "").lower()
    s = 0
    for w in terms:
        if w and w.lower() in t:
            s += 2
    return s


def _forecast_pick_related_entries(
    entries: List[RssEntry], base: str, quote: str, limit: int
) -> Tuple[List[RssEntry], bool]:
    """
    返回与货币对更相关的标题（按关键词命中排序）。若无命中则退回展示广谱条目。
    """
    terms = _forecast_match_terms_for_pair(base, quote)
    scored: List[Tuple[int, RssEntry]] = [(_forecast_relevance_score(e.title, terms), e) for e in entries]
    scored.sort(key=lambda it: -it[0])
    matched = [e for sc, e in scored if sc > 0][:limit]
    if matched:
        return matched, True
    return [e for _, e in scored[:limit]], False


def _heuristic_scenario_rate_band(
    anchor: float,
    pos: int,
    neg: int,
    neu: int,
    horizon_days: int,
) -> Optional[Tuple[float, float, float, float]]:
    """
    将标题多空词频占比映射为围绕「当前锚定价」的窄区间（启发式缩放，非宏观模型或机构预测）。
    约定：balance>0 略上调 {quote}/{base} 展示价，balance<0 略下调；幅度限制在约 ±1.2% 内。
    返回 (情景中位, 区间下限, 区间上限, 中位相对锚定价变动百分比)。
    """
    if anchor <= 0:
        return None
    total = pos + neg + neu
    if total <= 0:
        return None
    balance = (pos - neg) / float(total)
    neu_ratio = neu / float(total)
    damp = max(0.22, 1.0 - 0.45 * neu_ratio)
    base_move = balance * damp * 0.009
    h_scale = min(1.45, max(0.88, (max(1, horizon_days) / 30.0) ** 0.38))
    mid_pct = base_move * h_scale
    mid_pct = max(-0.012, min(0.012, mid_pct))
    mid = anchor * (1.0 + mid_pct)
    half_spread_pct = min(0.007, (0.0038 + 0.0018 * abs(balance)) * h_scale)
    lo = mid * (1.0 - half_spread_pct)
    hi = mid * (1.0 + half_spread_pct)
    act_pct = (mid / anchor - 1.0) * 100.0
    return mid, lo, hi, act_pct


class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(f"{APP_TITLE}  [{APP_BUILD_TAG}]")
        self.minsize(980, 620)
        self._apply_theme()

        self._client = RatesClient()
        self._cache = RatesCache()
        self._lock = threading.Lock()
        self._snapshot: Optional[RatesSnapshot] = None
        self._currencies: List[dict] = []
        self._ccy_en_name: Dict[str, str] = {}
        self._ccy_symbol: Dict[str, str] = {}

        self._left_code = "CNY"
        self._right_code = "RUB"
        self._left_combo_text = tk.StringVar(value="")
        self._right_combo_text = tk.StringVar(value="")
        self._all_currency_lines: List[str] = []

        self._left_amt = tk.StringVar(value="1")
        self._right_amt = tk.StringVar(value="")
        self._active_side = "L"  # which entry user edited last
        self._range_var = tk.StringVar(value="1Y")

        self._rate_line1 = tk.StringVar(value="—")
        self._rate_line2 = tk.StringVar(value="")
        self._submeta_var = tk.StringVar(value="更新时间：-")
        self._ref_rate_var = tk.StringVar(value="")
        self._status_var = tk.StringVar(value="准备就绪")
        self._hint_var = tk.StringVar(
            value="主数据：Frankfurter（央行/官方混合日终参考）。参考价：open.er-api（更接近部分搜索展示）。与 Edge(LSEG) 牌价可能不同，属数据源差异。"
        )
        self._chart_hover_dense = False
        self._chart_hover_note = ""
        self._news_loaded_once = False
        self._rss_cache: List[RssEntry] = []
        self._news_hero_photo: Optional[tk.PhotoImage] = None
        self._news_thumb_photos: List[tk.PhotoImage] = []
        self._news_status_var = tk.StringVar(value="尚未加载；切换到本页可自动拉取一次，或点「刷新资讯」。")
        self._forecast_horizon_var = tk.StringVar(value="30")
        self._forecast_sentiment_counts: Optional[Tuple[int, int, int]] = None

        self._build_ui()

        cached = self._cache.load()
        if cached:
            self._set_snapshot(cached, from_cache=True)
        self._bootstrap_async()

    def _apply_theme(self) -> None:
        """
        「极光」主题：暖白/淡紫底 + 靛紫强调 + 琥珀点缀，避免整屏冷灰。
        """
        self._theme_bg = "#f5f3ff"
        self._theme_card = "#ffffff"
        self._theme_accent = "#4f46e5"
        try:
            style = ttk.Style(self)
            try:
                style.theme_use("clam")
            except Exception:
                pass

            # 主背景：带一点紫的暖白，不是中性灰
            bg = "#f5f3ff"
            card = "#ffffff"
            muted = "#64748b"
            text = "#0f172a"
            accent = "#4f46e5"
            accent_dark = "#4338ca"
            accent_soft = "#eef2ff"
            border = "#c4b5fd"

            self.configure(bg=bg)
            self._theme_bg = bg
            self._theme_card = card
            self._theme_accent = accent

            style.configure(".", background=bg, foreground=text, font=("Segoe UI", 10))
            style.configure("TFrame", background=bg)
            style.configure("Card.TFrame", background=card)
            style.configure("TLabel", background=bg, foreground=text)
            style.configure("Muted.TLabel", background=bg, foreground=muted)
            style.configure("Card.TLabel", background=card, foreground=text)
            style.configure("AccentText.TLabel", background=bg, foreground=accent, font=("Segoe UI", 11))

            # 标签页：未选中淡紫，选中白底 + 靛紫字
            style.configure("TNotebook", background=bg, borderwidth=0)
            style.configure(
                "TNotebook.Tab",
                padding=(14, 9),
                background="#e9e3ff",
                foreground="#5b21b6",
                font=("Segoe UI", 10, "bold"),
            )
            style.map(
                "TNotebook.Tab",
                background=[("selected", card), ("active", "#ddd6fe")],
                foreground=[("selected", accent), ("active", "#4c1d95")],
            )

            # 主按钮：靛紫实心
            style.configure(
                "Accent.TButton",
                background=accent,
                foreground="white",
                padding=(14, 8),
                borderwidth=0,
                focusthickness=2,
                focuscolor=accent,
                font=("Segoe UI", 10, "bold"),
            )
            style.map(
                "Accent.TButton",
                background=[("active", accent_dark), ("pressed", "#3730a3")],
                foreground=[("disabled", "#cbd5e1")],
            )
            # 次按钮：白底 + 靛紫字（顶栏等深色背景上可换 LightOnDark）
            style.configure(
                "Secondary.TButton",
                background=card,
                foreground=accent,
                padding=(12, 7),
                borderwidth=1,
                relief="flat",
                font=("Segoe UI", 10),
            )
            style.map(
                "Secondary.TButton",
                background=[("active", accent_soft), ("pressed", "#e0e7ff")],
            )
            style.configure("TButton", padding=(10, 6))

            style.configure("TLabelframe", background=card, bordercolor=border, lightcolor=border, darkcolor=border)
            style.configure("TLabelframe.Label", background=card, foreground=accent, font=("Segoe UI", 10, "bold"))

            # Entry / Combobox：必须显式指定前景色与插入色，否则在 clam 下可能出现「白底白字」或下拉箭头视觉缺失
            style.configure(
                "Amount.TEntry",
                fieldbackground="#ffffff",
                foreground=text,
                insertcolor=text,
                padding=(10, 8),
                font=("Segoe UI", 11),
            )
            style.map("Amount.TEntry", fieldbackground=[("disabled", "#f1f5f9")])

            style.configure(
                "Currency.TCombobox",
                fieldbackground="#ffffff",
                background="#ffffff",
                foreground=text,
                padding=(10, 8),
                font=("Segoe UI", 11),
                borderwidth=1,
                relief="solid",
            )
            style.map(
                "Currency.TCombobox",
                fieldbackground=[("readonly", "#ffffff"), ("disabled", "#f1f5f9")],
                foreground=[("!disabled", text)],
            )
            # 兼容旧布局里未指定 style 的控件
            style.configure("TEntry", fieldbackground="#ffffff", foreground=text, insertcolor=text, padding=(8, 6))
            style.configure(
                "TCombobox",
                fieldbackground="#ffffff",
                foreground=text,
                background="#ffffff",
                padding=(8, 6),
            )
            style.map("TCombobox", foreground=[("!disabled", text)])

            style.configure("TRadiobutton", background=card, foreground=text)
            style.map("TRadiobutton", background=[("active", accent_soft)])

            # 状态栏左侧小点（用标签模拟）
            style.configure("Status.TLabel", background=bg, foreground=muted, font=("Segoe UI", 9))

            # 走势单选：琥珀焦点环感
            style.configure("Range.TRadiobutton", background=card, foreground="#334155")
            style.map("Range.TRadiobutton", background=[("selected", "#fffbeb"), ("active", "#fef3c7")])

            # 深色顶栏上的次要按钮：白底
            style.configure(
                "OnDark.TButton",
                background="#ffffff",
                foreground=accent,
                padding=(12, 7),
                borderwidth=0,
                font=("Segoe UI", 10),
            )
            style.map("OnDark.TButton", background=[("active", "#e0e7ff"), ("pressed", "#c7d2fe")])

            # 深色顶栏上的主操作：琥珀（与顶条同色系统）
            style.configure(
                "Gold.TButton",
                background="#fbbf24",
                foreground="#451a03",
                padding=(14, 8),
                borderwidth=0,
                font=("Segoe UI", 10, "bold"),
            )
            style.map("Gold.TButton", background=[("active", "#fcd34d"), ("pressed", "#f59e0b")])

        except Exception:
            return

    def _build_ui(self) -> None:
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=0)  # header
        self.rowconfigure(1, weight=1)  # notebook
        self.rowconfigure(2, weight=0)  # status

        # 顶栏：琥珀条 + 靛紫背景（告别大片灰）
        head_outer = tk.Frame(self, bg="#fbbf24")
        head_outer.grid(row=0, column=0, sticky="ew")
        stripe = tk.Frame(head_outer, bg="#fbbf24", height=5)
        stripe.pack(fill="x")
        stripe.pack_propagate(False)
        head_bar = tk.Frame(head_outer, bg="#4338ca")
        head_bar.pack(fill="x")
        tk.Label(
            head_bar,
            text=APP_TITLE,
            bg="#4338ca",
            fg="#ffffff",
            font=("Segoe UI", 16, "bold"),
        ).pack(side="left", padx=(20, 12), pady=14)
        btns = tk.Frame(head_bar, bg="#4338ca")
        btns.pack(side="right", padx=12, pady=10)
        ttk.Button(btns, text="刷新", style="Gold.TButton", command=self._refresh_all_async).pack(side="left", padx=(0, 10))
        ttk.Button(btns, text="关于", style="OnDark.TButton", command=self._about).pack(side="left")

        self._notebook = ttk.Notebook(self)
        self._notebook.grid(row=1, column=0, sticky="nsew", padx=12, pady=(10, 8))
        self._notebook.bind("<<NotebookTabChanged>>", self._on_notebook_tab)

        tab_main = ttk.Frame(self._notebook, padding=(12, 10, 12, 10))
        tab_news = ttk.Frame(self._notebook, padding=12)
        tab_fc = ttk.Frame(self._notebook, padding=12)
        self._notebook.add(tab_main, text="换算与走势")
        self._notebook.add(tab_news, text="财经资讯")
        self._notebook.add(tab_fc, text="走势推演")

        tab_main.columnconfigure(0, weight=1)
        tab_main.rowconfigure(1, weight=1)

        # --- Converter (Google-like) ---
        conv = ttk.Frame(tab_main, padding=(0, 0, 0, 0))
        conv.grid(row=0, column=0, sticky="ew")
        conv.columnconfigure(0, weight=1)

        rate_row = tk.Frame(conv, bg=self._theme_bg)
        rate_row.grid(row=0, column=0, sticky="ew")
        rate_row.columnconfigure(0, weight=1)
        tk.Label(
            rate_row,
            textvariable=self._rate_line1,
            bg=self._theme_bg,
            fg="#475569",
            font=("Segoe UI", 12),
        ).grid(row=0, column=0, sticky="w")
        tk.Label(
            rate_row,
            textvariable=self._rate_line2,
            bg=self._theme_bg,
            fg="#4f46e5",
            font=("Segoe UI", 24, "bold"),
        ).grid(row=1, column=0, sticky="w", pady=(2, 0))
        tk.Label(
            rate_row,
            textvariable=self._submeta_var,
            bg=self._theme_bg,
            fg="#64748b",
            font=("Segoe UI", 9),
        ).grid(row=2, column=0, sticky="w")
        tk.Label(
            rate_row,
            textvariable=self._ref_rate_var,
            bg=self._theme_bg,
            fg="#64748b",
            wraplength=900,
            justify="left",
            font=("Segoe UI", 9),
        ).grid(row=3, column=0, sticky="w", pady=(4, 0))

        card = ttk.Frame(conv, padding=12, style="Card.TFrame")
        card.grid(row=1, column=0, sticky="ew", pady=(10, 0))
        card.columnconfigure(0, weight=1)
        card.columnconfigure(1, weight=0)
        card.columnconfigure(2, weight=1)

        # Left side
        left = ttk.Frame(card)
        left.grid(row=0, column=0, sticky="ew")
        left.columnconfigure(0, weight=1)
        left.columnconfigure(1, weight=1)
        self._left_combo = ttk.Combobox(
            left, textvariable=self._left_combo_text, width=34, state="normal", style="Currency.TCombobox"
        )
        self._left_combo.grid(row=0, column=0, columnspan=2, sticky="ew")
        self._left_combo.bind("<<ComboboxSelected>>", self._on_left_combo_selected)
        self._left_combo.bind("<KeyRelease>", self._on_left_combo_key)
        self._left_combo.bind("<FocusOut>", self._on_left_combo_commit)
        self._left_combo.bind("<Return>", self._on_left_combo_commit)
        self._left_combo.configure(postcommand=self._on_left_combo_post)

        self._left_entry = ttk.Entry(left, textvariable=self._left_amt, style="Amount.TEntry")
        self._left_entry.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        self._left_entry.bind("<KeyRelease>", lambda _e: self._on_amount_edit("L"))
        self._left_entry.bind("<FocusIn>", lambda _e: self._set_active("L"))

        # Swap
        mid_btns = ttk.Frame(card)
        mid_btns.grid(row=0, column=1, rowspan=2, sticky="ns", padx=12)
        ttk.Button(mid_btns, text="⇄", width=3, command=self._swap).grid(row=0, column=0, pady=(10, 0))

        # Right side
        right = ttk.Frame(card)
        right.grid(row=0, column=2, sticky="ew")
        right.columnconfigure(0, weight=1)
        right.columnconfigure(1, weight=1)
        self._right_combo = ttk.Combobox(
            right, textvariable=self._right_combo_text, width=34, state="normal", style="Currency.TCombobox"
        )
        self._right_combo.grid(row=0, column=0, columnspan=2, sticky="ew")
        self._right_combo.bind("<<ComboboxSelected>>", self._on_right_combo_selected)
        self._right_combo.bind("<KeyRelease>", self._on_right_combo_key)
        self._right_combo.bind("<FocusOut>", self._on_right_combo_commit)
        self._right_combo.bind("<Return>", self._on_right_combo_commit)
        self._right_combo.configure(postcommand=self._on_right_combo_post)

        self._right_entry = ttk.Entry(right, textvariable=self._right_amt, style="Amount.TEntry")
        self._right_entry.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        self._right_entry.bind("<KeyRelease>", lambda _e: self._on_amount_edit("R"))
        self._right_entry.bind("<FocusIn>", lambda _e: self._set_active("R"))

        tk.Label(
            conv,
            textvariable=self._hint_var,
            bg=self._theme_bg,
            fg="#64748b",
            wraplength=920,
            justify="left",
            font=("Segoe UI", 9),
        ).grid(row=2, column=0, sticky="w", pady=(8, 0))

        # --- Chart ---
        chart = ttk.LabelFrame(tab_main, text="走势", padding=12)
        chart.grid(row=1, column=0, sticky="nsew", pady=(12, 0))
        chart.columnconfigure(0, weight=1)
        chart.rowconfigure(1, weight=1)

        ranges = ttk.Frame(chart)
        ranges.grid(row=0, column=0, sticky="w")
        for i, (rid, label) in enumerate(
            [
                ("1D", "1日"),
                ("5D", "5日"),
                ("1M", "1个月"),
                ("1Y", "1年"),
                ("5Y", "5年"),
                ("MAX", "最大(约30年)"),
            ]
        ):
            b = ttk.Radiobutton(
                ranges,
                text=label,
                value=rid,
                variable=self._range_var,
                command=self._refresh_chart_async,
                style="Range.TRadiobutton",
            )
            b.grid(row=0, column=i, padx=(0, 10))

        self._canvas = tk.Canvas(chart, bg="#faf8ff", highlightthickness=1, highlightbackground="#c4b5fd")
        self._canvas.grid(row=1, column=0, sticky="nsew", pady=(10, 0))
        self._canvas.bind("<Configure>", lambda _e: self._redraw_chart())
        self._canvas.bind("<Motion>", self._on_canvas_move)
        self._canvas.bind("<Leave>", self._on_canvas_leave)
        self._series: List[Tuple[str, float]] = []

        # --- 财经资讯（RSS · 分栏版面）---
        tab_news.columnconfigure(0, weight=1)
        tab_news.rowconfigure(2, weight=1)
        ttk.Label(
            tab_news,
            text="以下为第三方 RSS 聚合，按主题分栏展示；点击标题在浏览器打开全文（不展示完整网址）。",
            style="Muted.TLabel",
            wraplength=920,
            justify="left",
        ).grid(row=0, column=0, columnspan=2, sticky="w")
        nf = ttk.Frame(tab_news)
        nf.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 6))
        nf.columnconfigure(1, weight=1)
        ttk.Button(nf, text="刷新资讯", style="Accent.TButton", command=self._refresh_news_async).grid(
            row=0, column=0, padx=(0, 12)
        )
        ttk.Label(nf, textvariable=self._news_status_var, style="Muted.TLabel").grid(row=0, column=1, sticky="w")

        news_wrap = ttk.Frame(tab_news)
        news_wrap.grid(row=2, column=0, columnspan=2, sticky="nsew")
        news_wrap.columnconfigure(0, weight=1)
        news_wrap.rowconfigure(0, weight=1)
        self._news_scroll_canvas = tk.Canvas(news_wrap, bg=self._theme_bg, highlightthickness=0)
        nscroll = ttk.Scrollbar(news_wrap, orient="vertical", command=self._news_scroll_canvas.yview)
        self._news_scroll_canvas.configure(yscrollcommand=nscroll.set)
        self._news_scroll_canvas.grid(row=0, column=0, sticky="nsew")
        nscroll.grid(row=0, column=1, sticky="ns")
        self._news_scroll_inner = ttk.Frame(self._news_scroll_canvas, padding=(12, 10, 12, 14))
        self._news_canvas_window = self._news_scroll_canvas.create_window((0, 0), window=self._news_scroll_inner, anchor="nw")

        def _news_cfg_inner(event: tk.Event) -> None:
            self._news_scroll_canvas.itemconfigure(self._news_canvas_window, width=event.width)

        self._news_scroll_canvas.bind("<Configure>", _news_cfg_inner)

        def _news_scroll_bbox(_event: object = None) -> None:
            self._news_scroll_canvas.configure(scrollregion=self._news_scroll_canvas.bbox("all"))

        self._news_scroll_inner.bind("<Configure>", lambda _e: _news_scroll_bbox())

        def _news_wheel(event: tk.Event) -> None:
            self._news_scroll_canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

        self._news_scroll_canvas.bind("<MouseWheel>", _news_wheel)
        self._news_scroll_inner.bind("<MouseWheel>", _news_wheel)

        # --- 走势推演（聚合新闻标题语境，非历史价格公式；非投资建议）---
        tab_fc.columnconfigure(0, weight=1)
        tab_fc.rowconfigure(3, weight=1)
        fdisc = (
            "说明：本页不对历史牌价做线性外推或数值拟合；而是据第三方财经 RSS 中与币种相关的标题，"
            "用关键词粗略归纳近期公开讨论的倾向。机构/「专家」观点以原文为准，请务必点开链接核对，仅供参考。"
        )
        ttk.Label(tab_fc, text=fdisc, style="Muted.TLabel", wraplength=920, justify="left").grid(
            row=0, column=0, columnspan=2, sticky="w"
        )
        pf = ttk.LabelFrame(tab_fc, text="观察尺度", padding=8)
        pf.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(10, 6))
        pf.columnconfigure(1, weight=1)
        ttk.Label(pf, text="关注时段（文案说明用，非数学外推）").grid(row=0, column=0, sticky="w")
        horf = ttk.Frame(pf)
        horf.grid(row=0, column=1, sticky="w")
        for j, (val, lab) in enumerate([("14", "今后约 14 天语境"), ("30", "今后约 30 天语境"), ("90", "今后约 90 天语境")]):
            ttk.Radiobutton(
                horf,
                text=lab,
                value=val,
                variable=self._forecast_horizon_var,
                command=self._render_forecast_from_cache_or_prompt,
                style="Range.TRadiobutton",
            ).grid(row=0, column=j, padx=(0, 10))
        ttk.Button(
            tab_fc,
            text="拉取最新资讯并整理推演",
            style="Accent.TButton",
            command=self._update_forecast_display,
        ).grid(row=2, column=0, columnspan=2, sticky="ew", pady=(8, 6))
        fc_wrap = ttk.LabelFrame(tab_fc, text="报道与情境（点击标题打开原文）", padding=(10, 8, 10, 10))
        fc_wrap.grid(row=3, column=0, columnspan=2, sticky="nsew")
        fc_wrap.columnconfigure(0, weight=1)
        fc_wrap.rowconfigure(2, weight=1)
        ttk.Label(
            fc_wrap,
            text="标题措辞归类（多空词频占比，非汇率公式或价位预测）",
            style="Muted.TLabel",
        ).grid(row=0, column=0, columnspan=2, sticky="w")
        self._forecast_sentiment_canvas = tk.Canvas(
            fc_wrap, bg="#faf8ff", highlightthickness=1, highlightbackground="#c4b5fd", height=96
        )
        self._forecast_sentiment_canvas.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(4, 6))
        self._forecast_sentiment_canvas.bind("<Configure>", lambda _e: self._redraw_forecast_sentiment_canvas())
        self._forecast_text = tk.Text(
            fc_wrap,
            height=14,
            wrap="word",
            font=("Segoe UI", 10),
            state="disabled",
            bg="#fffbeb",
            fg="#1e293b",
            insertbackground="#4f46e5",
            relief="flat",
            padx=10,
            pady=10,
        )
        fscroll = ttk.Scrollbar(fc_wrap, orient="vertical", command=self._forecast_text.yview)
        self._forecast_text.configure(yscrollcommand=fscroll.set)
        self._forecast_text.grid(row=2, column=0, sticky="nsew", pady=(0, 0))
        fscroll.grid(row=2, column=1, sticky="ns")

        # --- Status ---
        bottom = ttk.Frame(self, padding=(12, 0, 12, 12))
        bottom.grid(row=2, column=0, sticky="ew")
        bottom.columnconfigure(0, weight=1)
        ttk.Separator(bottom).grid(row=0, column=0, sticky="ew", pady=(0, 10))
        ttk.Label(bottom, textvariable=self._status_var, style="Status.TLabel").grid(row=1, column=0, sticky="w")

    def _on_notebook_tab(self, event: tk.Event) -> None:
        try:
            nb = event.widget
            if nb.index("current") == 1 and not self._news_loaded_once:
                self._news_loaded_once = True
                self._refresh_news_async()
        except tk.TclError:
            pass

    def _news_wheel_handler(self, event: tk.Event) -> None:
        self._news_scroll_canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

    def _bind_news_wheel_recursive(self, w: tk.Misc) -> None:
        w.bind("<MouseWheel>", self._news_wheel_handler)
        for c in w.winfo_children():
            self._bind_news_wheel_recursive(c)

    def _clear_news_inner(self) -> None:
        for ch in list(self._news_scroll_inner.winfo_children()):
            ch.destroy()
        self._news_hero_photo = None
        self._news_thumb_photos = []

    def _draw_hero_placeholder(self, cvs: tk.Canvas, w: int, h: int) -> None:
        cvs.delete("all")
        for i in range(24):
            t = i / 23.0
            r = int(79 + (124 - 79) * t)
            g = int(70 + (58 - 70) * t)
            b = int(229 + (237 - 229) * t)
            col = f"#{r:02x}{g:02x}{b:02x}"
            x0 = i * w / 24
            x1 = (i + 1) * w / 24
            cvs.create_rectangle(x0, 0, x1, h, fill=col, outline=col)
        cvs.create_text(w // 2, h // 2 - 14, text="财经 · 焦点", fill="white", font=("Segoe UI", 18, "bold"))
        cvs.create_text(w // 2, h // 2 + 22, text="正在尝试抓取配图…", fill="#fde68a", font=("Segoe UI", 10))

    def _render_news_page(self, entries: List[RssEntry], hero_image_data: Optional[bytes]) -> None:
        self._clear_news_inner()
        if not entries:
            ttk.Label(self._news_scroll_inner, text="暂无资讯条目。", foreground="#666").pack(anchor="w", pady=20)
            self._bind_news_wheel_recursive(self._news_scroll_inner)
            return

        hero = max(entries, key=_hero_score)
        hero_fr = tk.Frame(self._news_scroll_inner, bg="#fffbeb", highlightbackground="#fbbf24", highlightthickness=2)
        hero_fr.pack(fill="x", pady=(0, 14))
        hero_fr.pack_propagate(False)
        hero_fr.configure(height=200)

        left_box = tk.Frame(hero_fr, bg="#fffbeb", width=308)
        left_box.pack(side="left", fill="y", padx=(14, 10), pady=12)
        left_box.pack_propagate(False)

        img_w, img_h = 292, 152
        ph: Optional[tk.PhotoImage] = _photo_from_bytes(hero_image_data or b"", max_w=img_w, max_h=img_h)
        if ph is not None:
            self._news_hero_photo = ph
            hero_img_lbl = tk.Label(left_box, image=ph, bg="#fffbeb", cursor="hand2")
            hero_img_lbl.pack(anchor="nw")
            if hero.link:
                hero_img_lbl.bind("<Button-1>", lambda _e, u=hero.link: webbrowser.open(u))
        else:
            cvs = tk.Canvas(left_box, width=img_w, height=img_h, bg="#4f46e5", highlightthickness=0, cursor="hand2")
            cvs.pack(anchor="nw")
            self._draw_hero_placeholder(cvs, img_w, img_h)
            if hero.link:
                cvs.bind("<Button-1>", lambda _e, u=hero.link: webbrowser.open(u))

        right = tk.Frame(hero_fr, bg="#fffbeb")
        right.pack(side="left", fill="both", expand=True, pady=12, padx=(0, 14))

        badge = tk.Label(
            right,
            text=" 今日焦点 ",
            bg="#fbbf24",
            fg="#451a03",
            font=("Segoe UI", 10, "bold"),
        )
        badge.pack(anchor="w", pady=(0, 8))

        site = _link_site_label(hero.link)
        sub = (hero.pub or "").strip()
        if len(sub) > 72:
            sub = sub[:69] + "…"

        title_lbl = tk.Label(
            right,
            text=hero.title,
            bg="#fffbeb",
            fg="#312e81",
            font=("Segoe UI", 17, "bold"),
            wraplength=560,
            justify="left",
            cursor="hand2",
        )
        title_lbl.pack(anchor="w")
        if hero.link:
            title_lbl.bind("<Button-1>", lambda _e, u=hero.link: webbrowser.open(u))

        meta = tk.Label(
            right,
            text=f"来源：{site}" + (f"  ·  {sub}" if sub else ""),
            bg="#fffbeb",
            fg="#64748b",
            font=("Segoe UI", 10),
            wraplength=560,
            justify="left",
        )
        meta.pack(anchor="w", pady=(10, 0))
        if hero.link:
            meta.bind("<Button-1>", lambda _e, u=hero.link: webbrowser.open(u))

        cats_order = ["汇市·汇率", "股市·公司", "宏观·政策", "国际·全景"]
        buckets: Dict[str, List[RssEntry]] = {k: [] for k in cats_order}
        for e in entries:
            if e.link == hero.link and e.title == hero.title:
                continue
            buckets[_primary_category(e.title)].append(e)
        max_per = 12
        for k in cats_order:
            buckets[k] = buckets[k][:max_per]

        grid = ttk.Frame(self._news_scroll_inner)
        grid.pack(fill="both", expand=True)
        for c in range(2):
            grid.columnconfigure(c, weight=1, uniform="news")

        cat_titles = {
            "汇市·汇率": "💱 汇市 · 汇率",
            "股市·公司": "📈 股市 · 公司",
            "宏观·政策": "🏛 宏观 · 政策",
            "国际·全景": "🌐 国际 · 全景",
        }
        for idx, cat in enumerate(cats_order):
            r, c = divmod(idx, 2)
            lf = ttk.LabelFrame(grid, text=cat_titles.get(cat, cat), padding=(10, 8))
            lf.grid(row=r, column=c, sticky="nsew", padx=6, pady=6)
            lf.columnconfigure(0, weight=1)
            row_i = 0
            for e in buckets[cat]:
                row = ttk.Frame(lf)
                row.grid(row=row_i, column=0, sticky="ew", pady=(0, 10))
                row.columnconfigure(0, weight=1)
                left = ttk.Frame(row)
                left.grid(row=0, column=0, sticky="w")
                tl = tk.Label(
                    left,
                    text=e.title,
                    fg="#312e81",
                    font=("Segoe UI", 11),
                    wraplength=420,
                    justify="left",
                    cursor="hand2",
                )
                tl.grid(row=0, column=0, sticky="w")
                if e.link:
                    tl.bind("<Button-1>", lambda _ev, u=e.link: webbrowser.open(u))
                st = _link_site_label(e.link)
                sm = tk.Label(left, text=st, fg="#607d8b", font=("Segoe UI", 9), cursor="hand2")
                sm.grid(row=1, column=0, sticky="w", pady=(2, 0))
                if e.link:
                    sm.bind("<Button-1>", lambda _ev, u=e.link: webbrowser.open(u))
                row_i += 1

        self._bind_news_wheel_recursive(self._news_scroll_inner)
        self._news_scroll_canvas.update_idletasks()
        self._news_scroll_canvas.configure(scrollregion=self._news_scroll_canvas.bbox("all"))

    def _refresh_news_async(self) -> None:
        self._news_status_var.set("正在拉取多路 RSS…")

        def worker() -> None:
            combined, errors = _fetch_rss_combined()
            hero_img: Optional[bytes] = None
            if combined:
                top = max(combined, key=_hero_score)
                img_url = top.image_url
                if not img_url and top.link:
                    try:
                        page = _http_get(top.link, 14, accept="text/html, */*")
                        img_url = _extract_og_image_url(page, top.link)
                    except Exception:
                        img_url = ""
                if img_url:
                    try:
                        hero_img = _http_get(img_url, 14, accept="image/*,*/*")
                    except Exception:
                        hero_img = None

            def apply_ui() -> None:
                if combined:
                    self._rss_cache = list(combined)
                    self._render_news_page(combined, hero_img)
                    extra = f"（部分源失败：{'；'.join(errors)}）" if errors else ""
                    self._news_status_var.set(f"共 {len(combined)} 条{extra}")
                else:
                    self._clear_news_inner()
                    ttk.Label(
                        self._news_scroll_inner,
                        text="未能获取到资讯条目。" + (" 详情：" + "；".join(errors) if errors else ""),
                        foreground="#666",
                    ).pack(anchor="w", pady=20)
                    self._bind_news_wheel_recursive(self._news_scroll_inner)
                    self._news_status_var.set("加载失败")

            self.after(0, apply_ui)

        threading.Thread(target=worker, daemon=True).start()

    def _redraw_forecast_sentiment_canvas(self, _event: Optional[object] = None) -> None:
        """标题用词多/空/中性条块示意（非价位、非线性公式）。"""
        c = self._forecast_sentiment_canvas
        c.delete("all")
        W = max(2, c.winfo_width())
        H = max(2, c.winfo_height())
        st = self._forecast_sentiment_counts
        if not st:
            c.create_text(
                W // 2,
                H // 2,
                text="点击「拉取最新资讯并整理推演」后显示标题措辞占比",
                fill="#64748b",
                font=("Segoe UI", 10),
            )
            return
        pos, neg, neu = st
        total = pos + neg + neu
        if total <= 0:
            c.create_text(W // 2, H // 2, text="本批标题暂无法用简单词表归类", fill="#64748b", font=("Segoe UI", 10))
            return

        x0 = 20
        bar_w = max(40, W - 40)
        bar_y0 = H // 2 - 14
        bar_h = 36
        w_pos = bar_w * pos / total
        w_neg = bar_w * neg / total
        w_neu = bar_w - w_pos - w_neg
        x = x0
        c.create_rectangle(x, bar_y0, x + w_pos, bar_y0 + bar_h, fill="#22c55e", outline="#16a34a")
        x += w_pos
        c.create_rectangle(x, bar_y0, x + w_neu, bar_y0 + bar_h, fill="#cbd5e1", outline="#94a3b8")
        x += w_neu
        c.create_rectangle(x, bar_y0, x + w_neg, bar_y0 + bar_h, fill="#ef4444", outline="#dc2626")
        c.create_text(
            x0,
            bar_y0 - 6,
            text=f"偏多措辞 {pos}    中性/未判 {neu}    偏空措辞 {neg}  （合计筛选后 {total} 条标题）",
            anchor="nw",
            fill="#334155",
            font=("Segoe UI", 9),
        )

    def _render_forecast_from_cache_or_prompt(self) -> None:
        if self._rss_cache:
            self._apply_forecast_panel(self._rss_cache, [])

    def _apply_forecast_panel(self, entries: List[RssEntry], errors: List[str]) -> None:
        tw = self._forecast_text
        tw.configure(state="normal")
        tw.delete("1.0", tk.END)
        base = (self._left_code or "USD").upper()
        quote = (self._right_code or "CNY").upper()
        try:
            hd = int(self._forecast_horizon_var.get())
        except (TypeError, ValueError):
            hd = 30

        if not entries:
            tw.insert(tk.END, "未能获取到任何 RSS 条目。" + ("\n\n" + "；".join(errors) if errors else ""))
            tw.configure(state="disabled")
            self._forecast_sentiment_counts = None
            self._redraw_forecast_sentiment_canvas()
            return

        matched, strong = _forecast_pick_related_entries(entries, base, quote, 32)
        pos = neg = neu = 0
        for e in matched:
            d = _forecast_title_tone_delta(e.title)
            if d > 0:
                pos += 1
            elif d < 0:
                neg += 1
            else:
                neu += 1
        self._forecast_sentiment_counts = (pos, neg, neu)
        self._redraw_forecast_sentiment_canvas()

        intro: List[str] = [
            f"货币对：{base}/{quote}",
            f"观察尺度（仅用于说明语境，非数学外推）：今后约 {hd} 日",
            f"本次自 RSS 聚合 {len(entries)} 条标题，列出相关度较高的 {len(matched)} 条。"
            + ("（标题与币种关键词相匹配）" if strong else "（未命中专用词时改为展示近期广谱头条）"),
            "",
        ]
        thr = max(1, len(matched) // 8)
        if pos > neg + thr:
            tone = "偏多"
        elif neg > pos + thr:
            tone = "偏空"
        else:
            tone = "分歧或中性表述居多"
        intro.append(f"据标题高频多空用词粗略归纳：当前公开讨论相对「{tone}」（仅供语境参考）。")
        intro.append("")
        snap = self._get_snapshot()
        snap_ok = bool(
            snap
            and snap.rate > 0
            and (snap.base or "").upper() == base
            and (snap.quote or "").upper() == quote
        )
        if snap_ok:
            band = _heuristic_scenario_rate_band(snap.rate, pos, neg, neu, hd)
            if band:
                mid_r, lo_r, hi_r, d_pct = band
                intro.append("──── 情景量化（启发式，非成交价或机构目标价）────")
                intro.append(
                    f"锚定价（与换算页一致，Frankfurter/open.er-api 交叉）：1 {base} ≈ {_fmt_num(snap.rate)} {quote}"
                )
                intro.append(
                    "根据标题多空占比，对锚定价做有界小幅偏移（约定：偏多措辞略对应提高右侧货币计价、偏空则略降低；仅为界面内启发式映射）。"
                )
                intro.append(
                    f"  · 情景参考中位：1 {base} ≈ {_fmt_num(mid_r)} {quote}（相对锚定价约 {d_pct:+.2f}%）"
                )
                intro.append(
                    f"  · 粗略区间：{_fmt_num(lo_r)} ～ {_fmt_num(hi_r)} {quote} / 1 {base}"
                )
                intro.append(
                    "  · 说明：幅度限制在约 ±1.2% 内，且不等于新闻正文中的专家数值预测；若需交易价请以银行为准。"
                )
                intro.append("")
        else:
            intro.append(
                "（情景量化需当前货币对与换算页已加载的有效锚定价；请在本应用换算区确认「左侧/右侧货币」与走势已更新后再试。）"
            )
            intro.append("")
        if errors:
            intro.append("部分 RSS 源未拉取成功：" + "；".join(errors[:5]) + ("…" if len(errors) > 5 else ""))
            intro.append("")
        intro.append("──── 报道标题（可点击在浏览器打开）────")
        intro.append("")

        for ln in intro:
            tw.insert(tk.END, ln + "\n")

        tw.tag_configure("fc_idx", foreground="#64748b")
        for i, e in enumerate(matched):
            tag = f"fcl{i}"
            tw.insert(tk.END, f"{i + 1:>2}. ", ("fc_idx",))
            title_text = ((e.title or "").strip() or "（无标题）")
            start = tw.index("insert")
            tw.insert(tk.END, title_text)
            end = tw.index("insert")
            tw.insert(tk.END, "\n")
            tw.tag_add(tag, start, end)
            tw.tag_config(tag, foreground="#1d4ed8", underline=True)
            tw.tag_bind(tag, "<Enter>", lambda _e: tw.config(cursor="hand2"))
            tw.tag_bind(tag, "<Leave>", lambda _e: tw.config(cursor=""))

            if e.link:
                tw.tag_bind(tag, "<Button-1>", lambda _ev, u=e.link: webbrowser.open(u))

        tw.insert(tk.END, "\n提示：专家对汇率的预测与解读在正文与引用中，请务必阅读全文后再作判断。\n")
        tw.insert(tk.END, "再次提醒：本页不对历史汇率做强项规律外推，亦非投资建议。\n")
        tw.configure(state="disabled")

    def _update_forecast_display(self) -> None:
        self._set_status("正在拉取财经 RSS 并整理走势推演…")

        def worker() -> None:
            combined, errors = _fetch_rss_combined()

            def apply_ui() -> None:
                self._rss_cache = list(combined)
                self._apply_forecast_panel(combined, errors)
                if combined:
                    extra = f"（部分源失败：{'；'.join(errors)}）" if errors else ""
                    self._set_status(f"推演：已整理 {len(combined)} 条标题{extra}")
                else:
                    self._set_status("推演：未能拉取资讯" + (" — " + "；".join(errors[:3]) if errors else ""))

            self.after(0, apply_ui)

        threading.Thread(target=worker, daemon=True).start()

    def _about(self) -> None:
        messagebox.showinfo(
            "关于",
            "Windows 试错版汇率工具\n\n"
            f"构建标记：{APP_BUILD_TAG}（应与窗口标题一致；若与预期不符请重新运行 Rebuild_ExchangeRates.bat 打包）\n\n"
            "主数据源：Frankfurter（api.frankfurter.dev），多为官方/央行日终参考价。\n"
            "参考价：open.er-api（USD 基准交叉计算），更接近部分网页搜索展示。\n"
            "Microsoft Edge 等使用的 LSEG 牌价与上述数据源均可能不一致，这属于正常差异。\n\n"
            "「财经资讯」为第三方 RSS 聚合，点击链接在浏览器打开；「走势推演」汇总标题语境，并以换算页牌价为锚给出有界启发式情景区间（非机构预测），非投资建议。\n\n"
            "下一步：确认需求后可复用逻辑做 Android 版本。",
        )

    def _set_status(self, s: str) -> None:
        self._status_var.set(s)

    def _apply_ref_rate_ui(self, ref: Optional[Tuple[float, str]], base: str, quote: str) -> None:
        if ref:
            rr, rmeta = ref
            self._ref_rate_var.set(
                f"参考（open.er-api）：1 {base} ≈ {_fmt_num(rr)} {quote}" + (f"  ·  {rmeta}" if rmeta else "")
            )
        else:
            self._ref_rate_var.set("参考（open.er-api）：暂未能获取（可稍后点刷新）")

    def _update_headline(self, snap: RatesSnapshot) -> None:
        amt = safe_float(self._left_amt.get())
        if amt is None:
            amt = 1.0
        cn_b = self._ccy_cn_or_en(snap.base)
        cn_q = self._ccy_cn_or_en(snap.quote)
        self._rate_line1.set(f"{amt:.2f} {cn_b} =")
        self._rate_line2.set(f"{amt * snap.rate:.2f} {cn_q}")

    def _set_snapshot(self, snap: RatesSnapshot, from_cache: bool) -> None:
        with self._lock:
            self._snapshot = snap
        src = "缓存" if from_cache else "网络"
        self._submeta_var.set(f"上次更新时间：{snap.updated_local_str}（{src}） Frankfurter")
        self._update_headline(snap)

        # Recalculate right side if left is active
        if self._active_side == "L":
            self._apply_rate_left_to_right()
        else:
            self._apply_rate_right_to_left()

    def _get_snapshot(self) -> Optional[RatesSnapshot]:
        with self._lock:
            return self._snapshot

    def _bootstrap_async(self) -> None:
        self._set_status("初始化中…")

        def worker() -> None:
            try:
                cur = self._client.fetch_currencies()
                self.after(0, lambda: self._set_currencies(cur))
                self.after(0, lambda: self._set_status("初始化完成"))
                self.after(0, self._refresh_all_async)
            except Exception as e:
                # Still allow using cached rate if present
                self.after(0, lambda e=e: self._set_status(f"初始化失败（可继续尝试刷新）：{e}"))
                self.after(0, self._refresh_all_async)

        threading.Thread(target=worker, daemon=True).start()

    def _set_currencies(self, cur: List[dict]) -> None:
        self._currencies = cur
        self._ccy_en_name = {str(c.get("iso_code")): str(c.get("name") or "") for c in cur if c.get("iso_code")}
        self._ccy_symbol = {str(c.get("iso_code")): str(c.get("symbol") or "") for c in cur if c.get("iso_code")}

        codes = sorted({c.get("iso_code") for c in cur if c.get("iso_code")})
        pin_set = set(PINNED_CURRENCY_ORDER)
        pinned = [c for c in PINNED_CURRENCY_ORDER if c in codes]
        rest = [c for c in codes if c not in pin_set]
        self._all_currency_lines = [
            _currency_display_line(c, self._ccy_en_name.get(c, ""), self._ccy_symbol.get(c, ""), mark_common=True)
            for c in pinned
        ] + [
            _currency_display_line(c, self._ccy_en_name.get(c, ""), self._ccy_symbol.get(c, ""), mark_common=False)
            for c in rest
        ]
        self._left_combo["values"] = self._all_currency_lines
        self._right_combo["values"] = self._all_currency_lines

        if self._left_code not in codes:
            self._left_code = "CNY" if "CNY" in codes else (codes[0] if codes else "USD")
        if self._right_code not in codes:
            self._right_code = "RUB" if "RUB" in codes else (codes[1] if len(codes) > 1 else "USD")

        self._left_combo_text.set(self._line_for_code(self._left_code))
        self._right_combo_text.set(self._line_for_code(self._right_code))

    def _line_for_code(self, code: str) -> str:
        c = (code or "").upper()
        return _currency_display_line(c, self._ccy_en_name.get(c, ""), self._ccy_symbol.get(c, ""))

    def _on_left_combo_post(self) -> None:
        if not self._all_currency_lines:
            return
        q = self._left_combo_text.get().strip()
        self._left_combo["values"] = _search_currency_lines(self._all_currency_lines, q)

    def _on_left_combo_key(self, event: tk.Event) -> None:
        if event.keysym in ("Return", "Tab", "Escape"):
            return
        self._apply_combo_filter(self._left_combo, self._left_combo_text.get())
        try:
            self.after_idle(lambda: self._left_combo.icursor(len(self._left_combo_text.get())))
        except tk.TclError:
            pass

    def _on_left_combo_selected(self, _event: object = None) -> None:
        code = _code_from_display_line(self._left_combo_text.get())
        if code:
            self._left_code = code
            self._left_combo_text.set(self._line_for_code(code))
            self._refresh_all_async()

    def _on_left_combo_commit(self, _event: object = None) -> None:
        line = self._left_combo_text.get().strip()
        code = _code_from_display_line(line)
        if not code:
            hits = _search_currency_lines(self._all_currency_lines, line)
            if len(hits) == 1:
                code = _code_from_display_line(hits[0])
                self._left_combo_text.set(hits[0])
        if code:
            old = self._left_code
            self._left_code = code
            self._left_combo_text.set(self._line_for_code(code))
            if code != old:
                self._refresh_all_async()

    def _on_right_combo_post(self) -> None:
        if not self._all_currency_lines:
            return
        q = self._right_combo_text.get().strip()
        self._right_combo["values"] = _search_currency_lines(self._all_currency_lines, q)

    def _on_right_combo_key(self, event: tk.Event) -> None:
        if event.keysym in ("Return", "Tab", "Escape"):
            return
        self._apply_combo_filter(self._right_combo, self._right_combo_text.get())
        try:
            self.after_idle(lambda: self._right_combo.icursor(len(self._right_combo_text.get())))
        except tk.TclError:
            pass

    def _on_right_combo_selected(self, _event: object = None) -> None:
        code = _code_from_display_line(self._right_combo_text.get())
        if code:
            self._right_code = code
            self._right_combo_text.set(self._line_for_code(code))
            self._refresh_all_async()

    def _on_right_combo_commit(self, _event: object = None) -> None:
        line = self._right_combo_text.get().strip()
        code = _code_from_display_line(line)
        if not code:
            hits = _search_currency_lines(self._all_currency_lines, line)
            if len(hits) == 1:
                code = _code_from_display_line(hits[0])
                self._right_combo_text.set(hits[0])
        if code:
            old = self._right_code
            self._right_code = code
            self._right_combo_text.set(self._line_for_code(code))
            if code != old:
                self._refresh_all_async()

    def _apply_combo_filter(self, combo: ttk.Combobox, q: str) -> None:
        if not self._all_currency_lines:
            return
        combo["values"] = _search_currency_lines(self._all_currency_lines, q)

    def _ccy_cn_or_en(self, code: str) -> str:
        code = (code or "").upper()
        cn = COMMON_CURRENCY_CN.get(code)
        if cn:
            return cn
        en = self._ccy_en_name.get(code) or ""
        return en if en else code

    def _set_active(self, side: str) -> None:
        self._active_side = side

    def _swap(self) -> None:
        self._left_code, self._right_code = self._right_code, self._left_code
        self._left_combo_text.set(self._line_for_code(self._left_code))
        self._right_combo_text.set(self._line_for_code(self._right_code))
        # Swap amounts as well for intuitive behavior
        la = self._left_amt.get()
        ra = self._right_amt.get()
        self._left_amt.set(ra if ra else la)
        self._right_amt.set(la if ra else "")
        self._refresh_all_async()

    def _on_amount_edit(self, side: str) -> None:
        self._active_side = side
        snap = self._get_snapshot()
        if not snap:
            return
        if side == "L":
            self._apply_rate_left_to_right()
        else:
            self._apply_rate_right_to_left()
        self._update_headline(snap)

    def _apply_rate_left_to_right(self) -> None:
        snap = self._get_snapshot()
        if not snap:
            return
        amt = safe_float(self._left_amt.get())
        if amt is None:
            self._right_amt.set("")
            return
        self._right_amt.set(_fmt_num(amt * snap.rate))

    def _apply_rate_right_to_left(self) -> None:
        snap = self._get_snapshot()
        if not snap or snap.rate == 0:
            return
        amt = safe_float(self._right_amt.get())
        if amt is None:
            return
        self._left_amt.set(_fmt_num(amt / snap.rate))

    def _refresh_all_async(self) -> None:
        base = (self._left_code or "CNY").upper()
        quote = (self._right_code or "RUB").upper()
        if base == quote:
            self._set_status("请选择不同币种")
            return
        self._set_status(f"正在拉取 {base}/{quote}…")

        def worker() -> None:
            try:
                snap = self._client.fetch_rate(base=base, quote=quote)
                ref = self._client.fetch_open_er_cross(base, quote)
                self._cache.save(snap)

                def apply_ok() -> None:
                    self._set_snapshot(snap, from_cache=False)
                    self._apply_ref_rate_ui(ref, base, quote)

                self.after(0, apply_ok)
                self.after(0, lambda: self._set_status("拉取成功"))
                self.after(0, self._refresh_chart_async)
            except Exception as e:
                cached = self._cache.load()
                if cached and cached.base == base and cached.quote == quote and cached.rate:
                    ref2 = self._client.fetch_open_er_cross(base, quote)

                    def apply_cache() -> None:
                        self._set_snapshot(cached, from_cache=True)
                        self._apply_ref_rate_ui(ref2, base, quote)

                    self.after(0, apply_cache)
                    self.after(0, lambda e=e: self._set_status(f"网络失败，已使用缓存：{e}"))
                    self.after(0, self._refresh_chart_async)
                else:
                    self.after(0, lambda e=e: self._set_status(f"拉取失败：{e}"))

        threading.Thread(target=worker, daemon=True).start()

    def _refresh_chart_async(self) -> None:
        base = (self._left_code or "CNY").upper()
        quote = (self._right_code or "RUB").upper()
        r = self._range_var.get()
        from_d, to_d, group = _range_to_dates(r)
        self._set_status(f"正在加载走势（{r}）…")

        def worker() -> None:
            try:
                series = self._client.fetch_timeseries(base=base, quote=quote, from_date=from_d, to_date=to_d, group=group)
                self.after(0, lambda: self._set_series(series))
                self.after(0, lambda: self._set_status("走势加载完成"))
            except Exception as e:
                self.after(0, lambda: self._set_series([]))
                self.after(0, lambda e=e: self._set_status(f"走势加载失败：{e}"))

        threading.Thread(target=worker, daemon=True).start()

    def _set_series(self, series: List[Tuple[str, float]]) -> None:
        if not series:
            self._series = []
            self._chart_hover_dense = False
            self._chart_hover_note = ""
            self._redraw_chart()
            return
        r = self._range_var.get()
        raw = list(series)
        if r in ("1D", "5D"):
            self._series = _densify_daily_series_15m(raw, r, step_minutes=15)
        elif r == "1M":
            self._series = _linear_interpolate_series(raw, timedelta(hours=12))
        elif r == "1Y":
            self._series = _linear_interpolate_series(raw, timedelta(days=1))
        elif r in ("5Y", "MAX"):
            self._series = _linear_interpolate_series(raw, timedelta(days=7))
        else:
            self._series = raw
        self._chart_hover_dense = bool(self._series) and any(" " in str(d) for d, _ in self._series)
        if not self._chart_hover_dense:
            self._chart_hover_note = ""
        elif r in ("1D", "5D"):
            self._chart_hover_note = "日价延伸(非逐笔)"
        else:
            self._chart_hover_note = "线性插值(参考)"
        self._redraw_chart()

    def _redraw_chart(self) -> None:
        c = self._canvas
        c.delete("all")
        w = max(1, c.winfo_width())
        h = max(1, c.winfo_height())

        pad_l, pad_r, pad_t, pad_b = 58, 14, 34, 42
        plot_w = max(1, w - pad_l - pad_r)
        plot_h = max(1, h - pad_t - pad_b)

        tag = ("plot",)

        # Axes border (light, like Edge card)
        c.create_rectangle(pad_l, pad_t, pad_l + plot_w, pad_t + plot_h, outline="#dcdcdc", tags=tag)

        if not self._series:
            c.create_text(w // 2, h // 2, text="暂无数据（可尝试刷新/换区间）", fill="#777", tags=tag)
            return

        ys = [v for _d, v in self._series]
        data_min = min(ys)
        data_max = max(ys)

        tick_count_y = 6
        y_min, y_max, y_step = _nice_bounds(data_min, data_max, ticks=tick_count_y)
        ticks_y: List[float] = []
        v = y_min
        for _ in range(0, 80):
            if v > y_max + y_step * 0.5:
                break
            ticks_y.append(v)
            v += y_step
        if len(ticks_y) < 2:
            ticks_y = [y_min, y_max]

        for yv in ticks_y:
            t = (y_max - yv) / (y_max - y_min)
            y = pad_t + plot_h * t
            c.create_line(pad_l, y, pad_l + plot_w, y, fill="#cfcfcf", width=1, tags=tag)
            c.create_text(pad_l - 8, y, text=_fmt_num(yv), fill="#555", anchor="e", font=("Segoe UI", 9), tags=tag)

        n = len(self._series)
        dts = [_parse_series_ts(str(d)) for d, _v in self._series]
        valid_dt = [x for x in dts if x is not None]
        if valid_dt:
            t0, t1 = valid_dt[0], valid_dt[-1]
            span_hours = max(0.25, (t1 - t0).total_seconds() / 3600.0)
            span_days = max(1, (t1.date() - t0.date()).days)
        else:
            span_hours = 24.0
            span_days = 1

        tick_count_x = max(5, min(9, plot_w // 110))
        idxs = _x_tick_indices_time_uniform(n, dts, tick_count_x) if n > 1 else [0]

        def fmt_x_tick(di: datetime) -> str:
            if getattr(self, "_chart_hover_dense", False) and span_hours <= 168:
                return f"{di.month}/{di.day} {di.hour:02d}:{di.minute:02d}"
            if span_days <= 14:
                return f"{di.month}/{di.day}"
            if span_days <= 120:
                return f"{di.month}/{di.day}"
            if span_days <= 800:
                return f"{di.year}/{di.month}"
            return f"{di.year}-{di.month:02d}"

        # X labels only (Edge-style: horizontal grid only, no vertical clutter)
        last_lbl: Optional[str] = None
        for idx in idxs:
            x = pad_l + (plot_w * idx / max(1, n - 1))
            di = dts[idx]
            if di is not None:
                lbl = fmt_x_tick(di)
            else:
                ds = str(self._series[idx][0]).split()[0]
                pd = _parse_iso_date(ds) or _today()
                lbl = fmt_x_tick(datetime.combine(pd, dt_time.min))
            if lbl == last_lbl:
                continue
            last_lbl = lbl
            c.create_text(x, pad_t + plot_h + 20, text=lbl, fill="#555", anchor="n", font=("Segoe UI", 9), tags=tag)

        pts: List[Tuple[float, float]] = []
        for i, (_d, v) in enumerate(self._series):
            x = pad_l + (plot_w * i / max(1, n - 1))
            y = pad_t + (y_max - v) * plot_h / (y_max - y_min)
            pts.append((x, y))

        fill_pts = [(pad_l, pad_t + plot_h)] + pts + [(pad_l + plot_w, pad_t + plot_h)]
        c.create_polygon(*[p for xy in fill_pts for p in xy], fill="#fde8ea", outline="", tags=tag)

        c.create_line(*[p for xy in pts for p in xy], fill="#c62828", width=2, tags=tag)

        lx, ly = pts[-1]
        c.create_oval(lx - 3, ly - 3, lx + 3, ly + 3, fill="#c62828", outline="#c62828", tags=tag)

        self._chart_geom = (pad_l, pad_t, plot_w, plot_h, y_min, y_max)

    def _on_canvas_move(self, event: tk.Event) -> None:
        self._canvas.delete("crosshair")
        if not self._series or not getattr(self, "_chart_geom", None):
            return
        pad_l, pad_t, plot_w, plot_h, y_min, y_max = self._chart_geom
        x = event.x
        if x < pad_l or x > pad_l + plot_w:
            return
        n = len(self._series)
        idx = int(round((x - pad_l) / max(1, plot_w) * max(1, n - 1)))
        idx = max(0, min(n - 1, idx))
        d, v = self._series[idx]
        ix = pad_l + (plot_w * idx / max(1, n - 1))
        iy = pad_t + (y_max - v) * plot_h / (y_max - y_min)

        self._canvas.create_line(ix, pad_t, ix, pad_t + plot_h, fill="#9e9e9e", width=1, dash=(4, 3), tags="crosshair")

        dt = _parse_series_ts(str(d))
        if dt is not None and getattr(self, "_chart_hover_dense", False):
            dtxt = _fmt_en_datetime(dt)
        elif dt is not None:
            dtxt = _fmt_en_date(dt.date())
        else:
            dtxt = str(d)
        cap = f"{_fmt_num(v)} · {dtxt}"
        note = getattr(self, "_chart_hover_note", "")
        if note:
            cap += f" · {note}"
        self._canvas.create_text(
            ix,
            max(12, pad_t - 8),
            text=cap,
            fill="#1a1a1a",
            font=("Segoe UI", 9, "bold"),
            tags="crosshair",
        )
        self._canvas.create_oval(ix - 4, iy - 4, ix + 4, iy + 4, outline="#c62828", width=2, fill="white", tags="crosshair")

    def _on_canvas_leave(self, _event: object) -> None:
        self._canvas.delete("crosshair")


def main() -> None:
    try:
        app = App()
        app.mainloop()
    except KeyboardInterrupt:
        return
    except Exception as e:
        # 打包版无控制台时，至少弹窗说明失败原因
        err = f"{type(e).__name__}: {e}"
        try:
            r = tk.Tk()
            r.withdraw()
            messagebox.showerror(
                APP_TITLE,
                "程序启动失败。\n\n"
                f"{err}\n\n"
                "若你刚更新过源码：请在本文件夹运行 Rebuild_ExchangeRates.bat 或 build_exe.ps1 重新打包，\n"
                "再确认窗口标题里的 [构建标记] 与源码中 APP_BUILD_TAG 一致。",
            )
            r.destroy()
        except Exception:
            pass


if __name__ == "__main__":
    main()

