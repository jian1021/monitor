"""监控用例：把「一轮扫描」编排成可被调度器调用的函数。

main.py 只负责装配（读配置、注册 spec、循环判定到期），具体扫什么、
命中怎么告警都在本模块。每个函数对应一个调度模块（interval_key）：
  run_rsi_monitor          -> rsi（Meteora 池 / 可转债，按类别分两批推送）
  run_etf_monitor          -> etf_rsi（ETF 周线，独立群）
  run_crypto_monitor       -> crypto（OKX 主流币）
  run_onchain_token_monitor-> onchain_token（链上代币）

告警去向统一由 resolve_alert_webhook(资产类别, 原模块名) 决定：
界面配置过类别通道就用它，否则沿用该模块原有的专属/全局 Webhook。
"""

from app.application.monitors import rsi as monitor_rsi
from app.application.monitors.rsi_alerts import (
    AlertBatch,
    baostock_login,
    baostock_logout,
    scan_a_share,
    scan_meteora_pools,
    scan_okx_symbols,
    scan_onchain_tokens,
)
from app.infrastructure.db.alert_channels import resolve_alert_webhook


def _enabled(items) -> list:
    return [item for item in items if item.get("enabled", True)]


def _scan_a_share(items, settings, tag, batch: AlertBatch) -> None:
    """A 股类扫描统一承担 baostock 登录/登出，空列表直接跳过登录。"""
    if not items:
        return
    login_ok = baostock_login()
    try:
        scan_a_share(items, settings, tag, batch, login_ok)
    finally:
        if login_ok:
            baostock_logout()


def run_rsi_monitor(config: dict) -> None:
    """Meteora 池（加密货币）与可转债分别发到各自的飞书通道。

    改造前两类标的共用同一个 AlertBatch / 同一个 Webhook，可转债要单独分群
    时无法只改一半。这里拆成两个批次：各自 flush、发送失败各自回滚本批闩锁，
    互不牵连。
    """
    crypto_batch = AlertBatch(
        webhook=resolve_alert_webhook("crypto", "rsi"),
        empty_note="Meteora 池 RSI 均处于正常区间，不触发推送。")
    cbond_batch = AlertBatch(
        webhook=resolve_alert_webhook("cbond", "rsi"),
        empty_note="可转债 RSI 均处于正常区间，不触发推送。")

    scan_meteora_pools(config.get("meteora", []),
                       monitor_rsi.DEFAULT_SETTINGS["meteora"], crypto_batch)
    _scan_a_share(_enabled(config.get("convertible_bonds", [])),
                  monitor_rsi.DEFAULT_SETTINGS["bond"], "可转债", cbond_batch)

    crypto_batch.flush()
    cbond_batch.flush()


def run_etf_monitor(config: dict) -> None:
    """ETF 周线 RSI：独立模块、独立间隔（默认 7 天）。"""
    batch = AlertBatch(webhook=resolve_alert_webhook("etf", "etf_rsi"),
                       empty_note="所有 ETF RSI 均处于正常区间，不触发推送。")
    _scan_a_share(_enabled(config.get("etfs", [])),
                  monitor_rsi.DEFAULT_SETTINGS["etf"], "ETF", batch)
    batch.flush()


def run_crypto_monitor(config: dict) -> None:
    """OKX 主流加密货币 RSI。"""
    batch = AlertBatch(webhook=resolve_alert_webhook("crypto", "crypto"),
                       empty_note="所有加密货币 RSI 均处于正常区间，不触发推送。")
    scan_okx_symbols(config.get("crypto_okx", []),
                     monitor_rsi.DEFAULT_SETTINGS["crypto"], batch)
    batch.flush()


def run_onchain_token_monitor(config: dict) -> None:
    """链上代币 RSI；每只标的的 chain / timeframe 各自生效。"""
    batch = AlertBatch(webhook=resolve_alert_webhook("crypto", "onchain_token"),
                       empty_note="所有链上代币 RSI 均处于正常区间，不触发推送。")
    scan_onchain_tokens(config.get("tokens", []),
                        monitor_rsi.DEFAULT_SETTINGS["token"], batch)
    batch.flush()
