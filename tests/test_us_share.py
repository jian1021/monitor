"""美股行情适配：ticker 规范化、返回串解析、无效代码与网络异常。

腾讯美股串形如 `v_usAAPL="200~苹果~AAPL.OQ~351.19~..."`，首字段 200；
无效代码返回 `v_pv_none_match="1";`，必须判为无报价而不是把 "1" 当价格。
"""
from app.infrastructure.market_data import us_share


class _Resp:
    def __init__(self, text):
        self.text = text
        self.encoding = None


def _mock_get(monkeypatch, text):
    seen = {}

    def fake_get(url, headers=None, timeout=None):
        seen["url"] = url
        return _Resp(text)

    monkeypatch.setattr(us_share.requests, "get", fake_get)
    return seen


def test_to_market_code_normalizes_ticker():
    assert us_share.to_market_code("AAPL") == "usAAPL"
    assert us_share.to_market_code("usAAPL") == "usAAPL"
    assert us_share.to_market_code("aapl") == "usAAPL"
    assert us_share.to_market_code("AAPL.OQ") == "usAAPL"
    assert us_share.to_market_code("QQQ") == "usQQQ"
    assert us_share.to_market_code("BRK.B") == "usBRK.B"   # share class 的点不能剥


def test_invalid_ticker_rejected():
    for bad in ("", "159967", "0x" + "a" * 40, "AAPL.", "中文", "A" * 11):
        try:
            us_share.to_market_code(bad)
        except ValueError:
            continue
        raise AssertionError(f"应拒绝非美股代码: {bad!r}")


def test_fetch_price_parses_us_quote(monkeypatch):
    seen = _mock_get(
        monkeypatch,
        'v_usAAPL="200~苹果~AAPL.OQ~351.19~354.00~350.99~1~0~0";\n',
    )
    assert us_share.fetch_realtime_price("AAPL") == (351.19, "苹果")
    assert seen["url"].endswith("usAAPL")


def test_invalid_code_returns_none(monkeypatch):
    _mock_get(monkeypatch, 'v_pv_none_match="1";\n')
    assert us_share.fetch_realtime_price("BADCODE") == (None, None)


def test_zero_price_returns_none(monkeypatch):
    _mock_get(monkeypatch, 'v_usAAPL="200~苹果~AAPL.OQ~0~354.00~350.99~1";\n')
    assert us_share.fetch_realtime_price("AAPL") == (None, "苹果")


def test_network_error_returns_none(monkeypatch):
    def boom(*a, **k):
        raise OSError("network down")

    monkeypatch.setattr(us_share.requests, "get", boom)
    assert us_share.fetch_realtime_price("AAPL") == (None, None)
