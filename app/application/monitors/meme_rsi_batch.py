"""批量 meme 池子超卖超买监控：支持 15m/1h RSI 周期并推送飞书。"""

import re
import time

import requests

from app.core.settings import FEISHU_WEBHOOK
from app.infrastructure.db.meme_watchlist import (
    get_meme_rsi_params,
    list_meme_watchlist_pools,
    update_meme_pool_rsi,
)
from app.infrastructure.db.pump_alerts import clear_pushed, filter_unpushed, mark_pushed
from app.infrastructure.notifications.sender import send_feishu_msg
from app.infrastructure.db.alert_channels import resolve_alert_webhook

MODULE_NAME = "meme_rsi_batch"
ALERT_MODULE = "meme_rsi_batch"
# 边缘触发：越界那一刻推一次，回到区间内即清除记录。TTL 只是兜底，防止记录长留。
ALERT_TTL_HOURS = 24 * 7
RSI_PERIOD = 3

_POOL_RE = re.compile(r"^[1-9A-HJ-NP-Za-km-z]{32,44}$")


def parse_pool_addresses(text):
    """把粘贴文本解析成 (合法地址列表, 非法片段列表)：按空白/逗号/分号切分并保序去重。"""
    tokens = re.split(r"[\s,;，；]+", str(text or ""))
    valid, invalid, seen = [], [], set()
    for token in tokens:
        token = token.strip()
        if not token:
            continue
        if _POOL_RE.match(token):
            if token not in seen:
                seen.add(token)
                valid.append(token)
        else:
            invalid.append(token)
    return valid, invalid


def fetch_pool_name(address) -> str:
    """尽力从 Meteora datapi 取池子名用于展示，失败返回空串。"""
    try:
        res = requests.get(
            f"https://dlmm.datapi.meteora.ag/pools/{address}",
            headers={"User-Agent": "Mozilla/5.0"}, timeout=10,
        ).json()
        return str(res.get("name") or "") if isinstance(res, dict) else ""
    except Exception:
        return ""


def _default_rsi_fetcher(address, length, timeframe="15m"):
    from app.application.monitors.rsi import get_meteora_batch_rsi

    return get_meteora_batch_rsi(address, timeframe, length)


def scan_watchlist(pools=None, rsi_low=10.0, rsi_high=90.0, period=RSI_PERIOD,
                   timeframe="15m",
                   fetcher=None, on_progress=None):
    """逐池计算 RSI，回写 last_rsi/last_price，返回越界命中列表。"""
    if pools is None:
        pools = list_meme_watchlist_pools()
    if fetcher is None:
        fetcher = lambda address, length: _default_rsi_fetcher(address, length, timeframe)

    enabled = [p for p in pools if p.get("enabled", True)]
    hits = []
    total = len(enabled)
    for index, pool in enumerate(enabled, start=1):
        address = str(pool.get("address") or "")
        symbol = str(pool.get("symbol") or "") or address[:8]
        if on_progress is not None:
            try:
                on_progress(index, total, symbol)
            except Exception:
                pass
        if not address:
            continue
        try:
            rsi, price = fetcher(address, int(period))
        except Exception as e:
            print(f"RSI 计算失败 [{address[:10]}...]: {e}")
            continue
        if rsi is None:
            continue
        rsi_value = float(rsi)
        price_value = None if price is None else float(price)
        update_meme_pool_rsi(address, rsi_value, price_value)
        if rsi_value < float(rsi_low) or rsi_value > float(rsi_high):
            hits.append({
                "address": address,
                "symbol": symbol,
                "rsi": round(rsi_value, 2),
                "price": price_value,
                "side": "超卖" if rsi_value < float(rsi_low) else "超买",
            })
        time.sleep(0.8)
    return hits


def build_alert_message(hits, rsi_low=10.0, rsi_high=90.0, period=RSI_PERIOD,
                        timeframe="15m"):
    lines = [
        f"📡【批量 Meme 超卖超买告警】命中 {len(hits)} 个 "
        f"(RSI({int(period)},{timeframe}) >{float(rsi_high):g} 或 <{float(rsi_low):g})"
    ]
    for hit in hits:
        price = "未知" if hit.get("price") is None else f"${hit['price']:.6g}"
        emoji = "🚨" if hit["side"] == "超卖" else "⚠️"
        lines.append(
            f"{emoji} [{hit['side']}] {hit['symbol']} | RSI: {hit['rsi']:.1f} | 现价: {price}\n"
            f"  🌊 Meteora: https://app.meteora.ag/dlmm/{hit['address']}"
        )
    return "\n".join(lines)


def run_batch_meme_rsi_monitor():
    """常驻调度入口：扫描监控列表，越界则合并成一条飞书消息推送。"""
    params = get_meme_rsi_params()
    rsi_low = float(params.get("rsi_low", 10))
    rsi_high = float(params.get("rsi_high", 90))
    timeframe = params.get("timeframe", "15m")
    if timeframe not in {"15m", "1h"}:
        timeframe = "15m"

    pools = list_meme_watchlist_pools()
    if not pools:
        print("ℹ️ [批量 Meme RSI] 监控列表为空，本轮跳过。")
        return []

    hits = scan_watchlist(pools, rsi_low=rsi_low, rsi_high=rsi_high,
                          period=RSI_PERIOD, timeframe=timeframe)

    # 边缘触发复位：已回到正常区间的池子清除推送记录，下次越界才会重新告警。
    # 否则同一个池子只要一直越界，就会每轮（默认 60 分钟）重复推送。
    in_band = []
    for pool in list_meme_watchlist_pools():
        last_rsi = pool.get("last_rsi")
        if last_rsi is None:
            continue
        if rsi_low <= float(last_rsi) <= rsi_high:
            in_band.append(str(pool.get("address") or ""))
    if in_band:
        clear_pushed(ALERT_MODULE, in_band)

    if not hits:
        print("✨ [批量 Meme RSI] 本轮无越界标的。")
        return []

    # 去重键带方向：同一个池从超卖翻成超买应当重新推送
    keys = {h["address"]: f"{h['address']}:{h['side']}" for h in hits}
    fresh = set(filter_unpushed(ALERT_MODULE, list(keys.values()), ttl_hours=ALERT_TTL_HOURS))
    hits = [h for h in hits if keys[h["address"]] in fresh]
    if not hits:
        print("ℹ️ [批量 Meme RSI] 越界标的均已推送过且仍在越界，本轮跳过（回到区间后会重新武装）。")
        return []

    text = ("🚀【批量 Meme 超卖超买监控】\n" + "=" * 40 + "\n\n"
            + build_alert_message(hits, rsi_low=rsi_low, rsi_high=rsi_high,
                                  period=RSI_PERIOD, timeframe=timeframe))
    if not send_feishu_msg(resolve_alert_webhook("crypto", "meme_rsi_batch"), text):
        # 发送失败不记去重，否则这批会被压制 7 天
        print("❌ [批量 Meme RSI] 飞书推送失败，本轮不写入去重记录，下轮重试")
        return []
    mark_pushed(ALERT_MODULE, [keys[h["address"]] for h in hits])
    print(f"🎉 [批量 Meme RSI] 推送 {len(hits)} 个越界标的。")
    return hits


if __name__ == "__main__":
    run_batch_meme_rsi_monitor()
