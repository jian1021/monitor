"""ETF 专属飞书 Webhook 的守卫测试。

需求：ETF 告警发到独立的飞书群，不能污染全局告警群；未配置时仍要
安全回落到全局 Webhook，避免「配错一次，告警全静默」。
"""

import inspect

from app.application.monitors import runners
from app.infrastructure.db import alert_channels, module_webhooks


class _FakeResult:
    def __init__(self, rows):
        self.rows = rows


class _FakeClient:
    def __init__(self, rows=None):
        self.rows = rows or []
        self.executed = []
        self.closed = False

    def execute(self, sql, params=None):
        self.executed.append((sql, params))
        if sql.strip().upper().startswith("SELECT"):
            return _FakeResult(self.rows)
        return _FakeResult([])

    def close(self):
        self.closed = True


def test_get_module_webhook_returns_stored_value(monkeypatch):
    client = _FakeClient(rows=[("https://example.com/hook/abc",)])
    monkeypatch.setattr(module_webhooks, "ensure_table", lambda: True)
    monkeypatch.setattr(module_webhooks, "get_db_client", lambda: client)
    assert module_webhooks.get_module_webhook("etf_rsi", "global") == "https://example.com/hook/abc"


def test_get_module_webhook_falls_back_when_absent(monkeypatch):
    client = _FakeClient(rows=[])
    monkeypatch.setattr(module_webhooks, "ensure_table", lambda: True)
    monkeypatch.setattr(module_webhooks, "get_db_client", lambda: client)
    assert module_webhooks.get_module_webhook("etf_rsi", "global") == "global"


def test_get_module_webhook_falls_back_without_db(monkeypatch):
    monkeypatch.setattr(module_webhooks, "ensure_table", lambda: True)
    monkeypatch.setattr(module_webhooks, "get_db_client", lambda: None)
    assert module_webhooks.get_module_webhook("etf_rsi", "global") == "global"


def test_set_module_webhook_empty_deletes_row(monkeypatch):
    client = _FakeClient()
    monkeypatch.setattr(module_webhooks, "ensure_table", lambda: True)
    monkeypatch.setattr(module_webhooks, "get_db_client", lambda: client)
    assert module_webhooks.set_module_webhook("etf_rsi", "  ") is True
    sql, _params = client.executed[-1]
    assert sql.strip().upper().startswith("DELETE")


def test_etf_runner_uses_channel_and_module_fallback():
    """ETF 告警走 etf 类别通道；类别未配置时回落 etf_rsi 模块专属群。"""
    body = inspect.getsource(runners.run_etf_monitor)
    assert 'resolve_alert_webhook("etf", "etf_rsi")' in body


def test_channel_defaults_to_existing_module_webhook(monkeypatch):
    """类别未配置覆盖值时，必须沿用模块专属 Webhook，不能绕过既有 ETF 群。"""
    monkeypatch.setattr(alert_channels, "get_channel_override", lambda c: None)
    monkeypatch.setattr(module_webhooks, "get_module_webhook",
                        lambda name, fb: "https://example.com/etf-group"
                        if name == "etf_rsi" else fb)
    assert alert_channels.resolve_alert_webhook("etf", "etf_rsi") == "https://example.com/etf-group"


def test_channel_override_beats_module_webhook(monkeypatch):
    """界面配置了类别通道后，优先于模块专属群。"""
    monkeypatch.setattr(alert_channels, "get_channel_override",
                        lambda c: "https://example.com/dedicated")
    monkeypatch.setattr(module_webhooks, "get_module_webhook",
                        lambda name, fb: "https://example.com/etf-group")
    assert alert_channels.resolve_alert_webhook("etf", "etf_rsi") == "https://example.com/dedicated"
