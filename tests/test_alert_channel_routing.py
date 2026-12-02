"""各类告警确实按资产类别分群：RSI 批次拆分、价格规则分流、辅助类归加密货币。

只测「发到哪个 Webhook」，不复测闩锁/去重等既有语义（那些有各自的回归测试）。
"""

import inspect
import pathlib
import sys
import warnings

import pytest

from app.application.monitors import price, rsi_alerts, runners

ROOT = pathlib.Path(__file__).resolve().parents[1]


# ================= RSI：Meteora 池与可转债必须拆成两批 =================
def test_rsi_monitor_sends_two_batches_to_different_channels(monkeypatch):
    monkeypatch.setattr(runners, "resolve_alert_webhook",
                        lambda category, module: f"hook-{category}")
    monkeypatch.setattr(
        runners, "scan_meteora_pools",
        lambda pools, settings, batch: batch.collect({"id": 1}, 5.0, 1.0, "meteora-msg"))
    monkeypatch.setattr(
        runners, "_scan_a_share",
        lambda items, settings, tag, batch: batch.collect({"id": 2}, 5.0, 1.0, "cbond-msg"))

    sent = []
    monkeypatch.setattr(rsi_alerts, "send_feishu_msg",
                        lambda hook, text: (sent.append((hook, text)), True)[1])

    runners.run_rsi_monitor({
        "meteora": [{"code": "pool-1"}],
        "convertible_bonds": [{"code": "113052"}],
    })

    assert sent == [("hook-crypto", "meteora-msg"), ("hook-cbond", "cbond-msg")]


def test_rsi_monitor_failure_rolls_back_only_its_own_batch(monkeypatch):
    """两批独立回滚：可转债群发送失败不能回滚 Meteora 池的闩锁。"""
    monkeypatch.setattr(runners, "resolve_alert_webhook",
                        lambda category, module: f"hook-{category}")
    monkeypatch.setattr(
        runners, "scan_meteora_pools",
        lambda pools, settings, batch: batch.collect({"id": 1}, 5.0, 1.0, "meteora-msg"))
    monkeypatch.setattr(
        runners, "_scan_a_share",
        lambda items, settings, tag, batch: batch.collect({"id": 2}, 5.0, 1.0, "cbond-msg"))

    writes = []
    monkeypatch.setattr(rsi_alerts, "update_asset_alert_state",
                        lambda asset_id, **kw: writes.append(asset_id))
    monkeypatch.setattr(rsi_alerts, "send_feishu_msg",
                        lambda hook, text: hook == "hook-crypto")

    runners.run_rsi_monitor({"meteora": [{}], "convertible_bonds": [{}]})
    assert writes == [2]          # 只有可转债批次回滚


@pytest.mark.parametrize("runner_name, category, module", [
    ("run_etf_monitor", "etf", "etf_rsi"),
    ("run_crypto_monitor", "crypto", "crypto"),
    ("run_onchain_token_monitor", "crypto", "onchain_token"),
])
def test_runners_use_category_channel(runner_name, category, module):
    body = inspect.getsource(getattr(runners, runner_name))
    assert f'resolve_alert_webhook("{category}", "{module}")' in body


# ================= 价格到达：按 asset_type 分群 =================
def _price_rules():
    return [
        {"id": 1, "address": "0x" + "a" * 40, "chain": "sol", "asset_type": "token",
         "symbol": "TOKEN", "target_price": 100.0, "direction": "gte", "alerted": False,
         "last_checked_at": None, "daily_check_at": None},
        {"id": 2, "address": "159967", "chain": "", "asset_type": "ashare",
         "symbol": "创业板成长ETF", "target_price": 100.0, "direction": "gte", "alerted": False,
         "last_checked_at": None, "daily_check_at": None},
        {"id": 3, "address": "113052", "chain": "", "asset_type": "cbond",
         "symbol": "兴业转债", "target_price": 100.0, "direction": "gte", "alerted": False,
         "last_checked_at": None, "daily_check_at": None},
        {"id": 4, "address": "AAPL", "chain": "", "asset_type": "usstock",
         "symbol": "苹果", "target_price": 100.0, "direction": "gte", "alerted": False,
         "last_checked_at": None, "daily_check_at": None},
    ]


def _patch_price(monkeypatch, rules, px=101.0):
    sent = []
    monkeypatch.setattr(price, "load_enabled_rules", lambda: rules)
    monkeypatch.setattr(price, "fetch_price", lambda *a, **k: (px, "T"))
    monkeypatch.setattr(price, "update_rule_symbol", lambda *a: None)
    monkeypatch.setattr(price, "update_rule_price", lambda *a, **k: None)
    monkeypatch.setattr(price, "mark_alerted", lambda rid: None)
    monkeypatch.setattr(price, "clear_alerted", lambda rid: None)
    monkeypatch.setattr(price, "ashare_market_open_day", lambda now=None: True)
    monkeypatch.setattr(price, "resolve_alert_webhook",
                        lambda category, module: f"hook-{category}")
    monkeypatch.setattr(price, "send_feishu_msg",
                        lambda hook, msg: (sent.append((hook, msg)), True)[1])
    return sent


def test_price_alerts_split_by_asset_type(monkeypatch):
    sent = _patch_price(monkeypatch, _price_rules())
    price.run_once()
    assert [hook for hook, _ in sent] == [
        "hook-crypto", "hook-etf", "hook-cbond", "hook-usstock"]


def test_cbond_price_alert_goes_to_cbond_channel(monkeypatch):
    sent = _patch_price(monkeypatch, [_price_rules()[2]])
    price.run_once()
    assert len(sent) == 1
    assert sent[0][0] == "hook-cbond"
    assert "可转债" in sent[0][1]


def test_usstock_price_alert_goes_to_usstock_channel(monkeypatch):
    sent = _patch_price(monkeypatch, [_price_rules()[3]])
    price.run_once()
    assert len(sent) == 1
    assert sent[0][0] == "hook-usstock"
    assert "美股" in sent[0][1] and "AAPL" in sent[0][1]
    assert "gmgn" not in sent[0][1]


def test_price_channel_uses_module_as_fallback_key(monkeypatch):
    """类别解析仍把 price 作为回落模块名，保证旧 price 专属配置不被丢弃。"""
    _patch_price(monkeypatch, _price_rules())
    seen = []
    monkeypatch.setattr(price, "resolve_alert_webhook",
                        lambda category, module: seen.append((category, module)) or "hook")
    price.run_once()
    assert seen == [
        ("crypto", "price"), ("etf", "price"), ("cbond", "price"),
        ("usstock", "price")]


# ================= 辅助类链上告警归入 crypto 通道 =================
@pytest.mark.parametrize("rel_path, call", [
    ("app/application/monitors/meme_rsi_batch.py",
     'resolve_alert_webhook("crypto", "meme_rsi_batch")'),
    ("app/application/monitors/meme_underval.py",
     'resolve_alert_webhook("crypto", "meme_underval")'),
    ("app/application/lp_alert/service.py",
     'resolve_alert_webhook("crypto", "lp_alert")'),
    ("app/application/lp_tools/monitor.py",
     'resolve_alert_webhook("crypto", APR_MODULE)'),
    ("app/application/exit_strategy/monitor.py",
     'resolve_alert_webhook("crypto", "exit_strategy")'),
    ("main.py", 'resolve_alert_webhook("crypto", "meteora_scan")'),
])
def test_auxiliary_alerts_use_crypto_channel(rel_path, call):
    assert call in (ROOT / rel_path).read_text(encoding="utf-8")


def test_health_alert_stays_out_of_asset_channels():
    src = (ROOT / "main.py").read_text(encoding="utf-8")
    assert 'resolve_webhook("health")' in src


# ================= 界面与导航 =================
def test_alert_settings_page_and_navigation_registered():
    page = (ROOT / "pages/st_alert_settings.py").read_text(encoding="utf-8")
    assert 'st.set_page_config(page_title="报警设置", page_icon="🔔"' in page
    assert 'st.title("🔔 报警设置")' in page
    assert "render_alert_channel_settings()" in page

    index = (ROOT / "index.py").read_text(encoding="utf-8")
    assert 'pages/st_alert_settings.py' in index
    assert '"alert_settings": alert_settings' in index

    nav = (ROOT / "app/infrastructure/db/navigation.py").read_text(encoding="utf-8")
    assert '"monitor_settings", "alert_settings", "logout"' in nav


def test_channel_controls_rejects_non_url_input():
    src = (ROOT / "app/interfaces/alert_channel_controls.py").read_text(encoding="utf-8")
    assert 'value.startswith(("http://", "https://"))' in src
    assert 'st.error("Webhook 需以' in src


def test_channel_controls_render_four_channels():
    pytest.importorskip("streamlit.testing.v1")
    from streamlit.testing.v1 import AppTest

    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    warnings.filterwarnings("ignore")

    # from_function 会把函数体抠到临时脚本执行，直接传组件函数会丢掉模块级
    # `import streamlit as st`；包一层再从模块 import，函数仍在原模块 globals 里跑。
    def _run():
        from app.interfaces.alert_channel_controls import render_alert_channel_settings

        render_alert_channel_settings()

    at = AppTest.from_function(_run, default_timeout=90).run()
    assert not at.exception, f"报警通道配置渲染异常: {at.exception}"
    headings = list(at.title) + list(at.header) + list(getattr(at, "subheader", []))
    assert any("飞书报警通道" in h.value for h in headings)
    assert len(at.text_input) == 4


def test_usstock_wired_into_price_module_and_page():
    """美股通道不能只是个空配置：取价分流、告警文案、休市门控、页面类型都要接上。"""
    src = (ROOT / "app/application/monitors/price.py").read_text(encoding="utf-8")
    assert '"usstock"' in src
    assert "from app.infrastructure.market_data.us_share import fetch_realtime_price" in src
    assert "A_SHARE_ASSET_TYPES" in src          # A 股休市门控不能误伤美股
    assert '{"cbond": "可转债", "usstock": "美股"}' in src

    page = (ROOT / "pages/st_monitor_price.py").read_text(encoding="utf-8")
    assert '"usstock": "🇺🇸 美股"' in page
    assert "us_share.fetch_realtime_price" in page and "us_share.to_market_code" in page
    assert "reload_if_changed(us_share)" in page

    settings = (ROOT / "pages/st_alert_settings.py").read_text(encoding="utf-8")
    assert "reload_if_changed" in settings          # 类别常量不能被旧 sys.modules 卡住
    assert "alert_channel_controls.render_alert_channel_settings()" in settings

    core = (ROOT / "app/core/alert_channels.py").read_text(encoding="utf-8")
    assert '"usstock": "usstock"' in core
