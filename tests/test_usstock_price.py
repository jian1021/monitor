"""美股价格告警：类型识别、取价分流、告警文案/通道，以及 A 股休市门控不误伤美股。"""
import pathlib

from app.application.monitors import price
from app.infrastructure.market_data import a_share, us_share

ROOT = pathlib.Path(__file__).resolve().parents[1]


def _detect():
    """与 test_price_page_simplify 一致：把 detect_type 抠出来单独 exec。"""
    src = (ROOT / "pages/st_monitor_price.py").read_text(encoding="utf-8")
    start, end = src.index("def detect_type"), src.index("def lookup")
    ns = {"is_convertible_bond": a_share.is_convertible_bond}
    exec(src[start:end], ns)
    return ns["detect_type"]


def test_detect_type_usstock():
    d = _detect()
    for code in ("AAPL", "aapl", "usAAPL", "QQQ", "BRK.B", "TSM"):
        assert d(code) == "usstock", code
    assert d("159967") == "ashare"
    assert d("113052") == "cbond"
    assert d("EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v") == "token"


def test_usstock_routes_to_us_quote(monkeypatch):
    monkeypatch.setattr(
        price, "fetch_token_info",
        lambda *a: (_ for _ in ()).throw(AssertionError("不应走 Dexscreener")))
    monkeypatch.setattr(us_share, "fetch_realtime_price", lambda code: (351.19, "苹果"))
    assert price.fetch_price("", "AAPL", asset_type="usstock") == (351.19, "苹果")


def test_ashare_still_routes_to_a_share_quote(monkeypatch):
    monkeypatch.setattr(a_share, "fetch_realtime_price",
                        lambda code: (0.451, "创业板成长ETF华夏"))
    assert price.fetch_price("", "159967", asset_type="ashare") == (
        0.451, "创业板成长ETF华夏")


def _rule():
    return {"id": 9, "address": "AAPL", "chain": "", "asset_type": "usstock",
            "symbol": "苹果", "target_price": 300.0, "direction": "gte", "alerted": False,
            "last_checked_at": None, "daily_check_at": None}


def _patch(monkeypatch, sent, hooks=None, a_share_open=True):
    monkeypatch.setattr(price, "load_enabled_rules", lambda: [_rule()])
    monkeypatch.setattr(price, "fetch_price", lambda *a, **k: (351.19, "苹果"))
    monkeypatch.setattr(price, "update_rule_symbol", lambda *a: None)
    monkeypatch.setattr(price, "update_rule_price", lambda *a, **k: None)
    monkeypatch.setattr(price, "mark_alerted", lambda rid: None)
    monkeypatch.setattr(price, "clear_alerted", lambda rid: None)
    monkeypatch.setattr(price, "ashare_market_open_day", lambda now=None: a_share_open)

    def resolve(category, module):
        if hooks is not None:
            hooks.append((category, module))
        return "hook-usstock"

    monkeypatch.setattr(price, "resolve_alert_webhook", resolve)
    monkeypatch.setattr(price, "send_feishu_msg", lambda h, m: sent.append(m) or True)


def test_usstock_alert_message_and_channel(monkeypatch):
    sent, hooks = [], []
    _patch(monkeypatch, sent, hooks)
    price.run_once()
    assert len(sent) == 1
    assert "美股" in sent[0] and "AAPL" in sent[0]
    assert "gmgn" not in sent[0]
    assert hooks == [("usstock", "price")]


def test_usstock_not_blocked_by_a_share_calendar(monkeypatch):
    """A 股休市日（周末/节假日）不应顺手跳过美股告警。"""
    sent = []
    _patch(monkeypatch, sent, a_share_open=False)
    price.run_once()
    assert len(sent) == 1
