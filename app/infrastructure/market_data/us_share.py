"""美股 / 美股 ETF 实时行情适配（腾讯财经公开接口）。

A 股走 `sz159967`，美股走 `usAAPL` / `usQQQ` / `usBRK.B`；两者返回串的
字段位置一致（下标 1 = 名称、下标 3 = 当前价），但美股首字段是 200、
无效代码返回 `v_pv_none_match="1";`，因此单独放在这里，由 price 监控按
asset_type='usstock' 分流。

腾讯美股行情是美东收盘后的最新价（返回串里带美东时间戳），北京时间每天
09:30 定时检查时拿到的正是前一交易日的收盘价，无需另接交易日历。
"""
import requests

_HEADERS = {"User-Agent": "Mozilla/5.0"}
QUOTE_URL = "https://qt.gtimg.cn/q={market_code}"

# 从行情页面复制代码时常带交易所后缀，查询时反而查不到（usAAPL.OQ 无效）。
# 只剥这些已知后缀，避免误伤 BRK.B / BF.B 这类 share class 代码。
_EXCHANGE_SUFFIXES = (".OQ", ".N", ".AM", ".NS", ".PS", ".L", ".O")
_MARKET_FLAG = "200"


def _clean_ticker(code: str) -> str:
    raw = str(code or "").strip()
    if raw[:2].lower() == "us":
        raw = raw[2:]
    raw = raw.upper()
    for suffix in _EXCHANGE_SUFFIXES:
        if raw.endswith(suffix):
            raw = raw[: -len(suffix)]
            break
    return raw


def is_us_ticker(code: str) -> bool:
    """短字母代码视作美股 ticker；长串（链上合约地址）不算。"""
    raw = _clean_ticker(code)
    return bool(
        1 <= len(raw) <= 10
        and raw.isascii()
        and raw[0].isalpha()
        and all(c.isalnum() or c in ".-" for c in raw)
        and not raw.endswith(".")
    )


def to_market_code(code: str) -> str:
    """规范化成腾讯美股查询代码：AAPL / usAAPL / aapl / AAPL.OQ -> usAAPL。"""
    raw = _clean_ticker(code)
    if not is_us_ticker(raw):
        raise ValueError(f"无法识别的美股代码: {code!r}")
    return "us" + raw


def fetch_realtime_price(code: str):
    """拉取最新价，返回 (price, name)；查询失败 / 无报价返回 (None, None)。

    无效代码返回 `v_pv_none_match="1";`，字段数不足且首字段不是 200，
    这里直接判为无报价，避免把 "1" 当价格。
    """
    try:
        market_code = to_market_code(code)
        resp = requests.get(QUOTE_URL.format(market_code=market_code),
                            headers=_HEADERS, timeout=10)
        resp.encoding = "gbk"
        text = resp.text or ""
        if '="' not in text:
            print(f"⚠️ 美股行情 [{code}] 返回格式异常: {text[:80]}")
            return None, None
        parts = text.split('="', 1)[1].rstrip('";\n').split("~")
        if len(parts) < 5 or parts[0] != _MARKET_FLAG:
            print(f"⚠️ 美股行情 [{code}] 无有效报价（代码不存在或行情缺失）")
            return None, None
        name = parts[1].strip() or None
        price = float(parts[3])
        if price <= 0:
            print(f"⚠️ 美股行情 [{code}] 无有效报价（停牌或未开盘）")
            return None, name
        return price, name
    except ValueError as exc:
        print(f"❌ 美股行情 [{code}] 代码/价格解析失败: {exc}")
        return None, None
    except Exception as exc:
        print(f"❌ 美股行情 [{code}] 获取失败: {exc}")
        return None, None
