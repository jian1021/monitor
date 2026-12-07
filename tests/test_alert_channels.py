"""资产类别飞书通道：环境默认、覆盖优先级、清空语义与底层读写。

背景：改造前 Webhook 只按「监控模块」配置（module_webhooks），可转债和
Meteora 池共用同一个 rsi 群、价格告警三类资产共用一个 price 群。新增的
alert_channel:* 覆盖值必须能区分「未配置（走环境默认）」与「显式清空
（强制全局）」，否则用户清空输入框后会意外回到类别专用群。

安全：真实 Webhook 绝不出现在本文件里，只用 example.com 占位。
"""

from app.core import config
from app.core.alert_channels import (
    CHANNELS,
    DEFAULT_CHANNEL_ENV_VARS,
    channel_for_asset,
    channel_key,
)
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


def _mock_db(monkeypatch, rows=None):
    client = _FakeClient(rows=rows)
    monkeypatch.setattr(module_webhooks, "ensure_table", lambda: True)
    monkeypatch.setattr(module_webhooks, "get_db_client", lambda: client)
    return client


def _env_default(monkeypatch, values: dict[str, str]):
    """让类别默认返回可控的占位 URL，不依赖真实环境变量。"""
    monkeypatch.setattr(alert_channels, "builtin_default_webhook",
                        lambda category: values.get(category, ""))


# ================= 常量与映射 =================
def test_four_channels_and_asset_mapping():
    assert CHANNELS == ("crypto", "etf", "cbond", "usstock")
    assert channel_for_asset("token") == "crypto"
    assert channel_for_asset("ashare") == "etf"
    assert channel_for_asset("cbond") == "cbond"
    assert channel_for_asset("usstock") == "usstock"
    assert channel_for_asset(None) == "crypto"       # 老库缺列时按代币处理
    assert channel_for_asset("UNKNOWN") == "crypto"


def test_channel_defaults_only_reference_env_var_names():
    """源码里只允许出现配置项名，不能出现任何 URL。"""
    assert DEFAULT_CHANNEL_ENV_VARS == {
        "cbond": "FEISHU_WEBHOOK_CBOND",
        "usstock": "FEISHU_WEBHOOK_USSTOCK",
    }
    for value in DEFAULT_CHANNEL_ENV_VARS.values():
        assert "http" not in value and "hook/" not in value


def test_channel_env_defaults_are_read_at_runtime(monkeypatch):
    monkeypatch.setenv("FEISHU_WEBHOOK_CBOND", "https://example.com/cbond-env")
    monkeypatch.setenv("FEISHU_WEBHOOK_USSTOCK", "https://example.com/usstock-env")
    assert config.feishu_channel_webhook("cbond") == "https://example.com/cbond-env"
    assert config.feishu_channel_webhook("usstock") == "https://example.com/usstock-env"
    assert config.feishu_channel_webhook("etf") == ""
    assert config.feishu_channel_webhook("") == ""


def test_channel_keys_do_not_collide_with_module_config():
    assert channel_key("cbond") == "alert_channel:cbond"
    assert channel_key("usstock") == "alert_channel:usstock"
    assert channel_key("cbond") != "etf_rsi"


# ================= 解析优先级 =================
def test_unconfigured_cbond_uses_env_default(monkeypatch):
    monkeypatch.setattr(alert_channels, "get_channel_override", lambda c: None)
    _env_default(monkeypatch, {"cbond": "https://example.com/cbond-default"})
    assert alert_channels.resolve_alert_webhook("cbond", "rsi") == "https://example.com/cbond-default"


def test_unconfigured_usstock_uses_env_default(monkeypatch):
    monkeypatch.setattr(alert_channels, "get_channel_override", lambda c: None)
    _env_default(monkeypatch, {"usstock": "https://example.com/usstock-default"})
    assert (alert_channels.resolve_alert_webhook("usstock", "price")
            == "https://example.com/usstock-default")


def test_env_default_beats_module_webhook(monkeypatch):
    monkeypatch.setattr(alert_channels, "get_channel_override", lambda c: None)
    _env_default(monkeypatch, {"cbond": "https://example.com/env"})
    monkeypatch.setattr(module_webhooks, "get_module_webhook",
                        lambda name, fb: "https://example.com/module")
    assert alert_channels.resolve_alert_webhook("cbond", "rsi") == "https://example.com/env"


def test_no_env_default_keeps_module_behaviour(monkeypatch):
    monkeypatch.setattr(alert_channels, "get_channel_override", lambda c: None)
    _env_default(monkeypatch, {})
    monkeypatch.setattr(module_webhooks, "get_module_webhook",
                        lambda name, fb: "https://example.com/module")
    assert alert_channels.resolve_alert_webhook("cbond", "rsi") == "https://example.com/module"


def test_unconfigured_crypto_falls_back_to_module_then_global(monkeypatch):
    monkeypatch.setattr(alert_channels, "get_channel_override", lambda c: None)
    monkeypatch.setattr(module_webhooks, "get_module_webhook",
                        lambda name, fb: "https://example.com/module-hook")
    assert alert_channels.resolve_alert_webhook("crypto", "crypto") == "https://example.com/module-hook"

    monkeypatch.setattr(module_webhooks, "get_module_webhook", lambda name, fb: fb)
    assert alert_channels.resolve_alert_webhook("crypto", "crypto") == alert_channels.FEISHU_WEBHOOK


def test_override_beats_env_default_and_module(monkeypatch):
    monkeypatch.setattr(alert_channels, "get_channel_override",
                        lambda c: "https://example.com/custom")
    _env_default(monkeypatch, {"cbond": "https://example.com/env"})
    assert alert_channels.resolve_alert_webhook("cbond", "rsi") == "https://example.com/custom"


def test_explicit_empty_override_forces_global(monkeypatch):
    """界面清空输入框 = 明确用全局，不能回落到环境默认或模块专属。"""
    monkeypatch.setattr(alert_channels, "get_channel_override", lambda c: "")
    monkeypatch.setattr(alert_channels, "FEISHU_WEBHOOK", "https://example.com/global")
    _env_default(monkeypatch, {"cbond": "https://example.com/env"})
    monkeypatch.setattr(module_webhooks, "get_module_webhook",
                        lambda name, fb: "https://example.com/module-hook")
    assert alert_channels.resolve_alert_webhook("cbond", "rsi") == "https://example.com/global"


def test_no_category_keeps_legacy_module_behaviour(monkeypatch):
    monkeypatch.setattr(module_webhooks, "get_module_webhook",
                        lambda name, fb: "https://example.com/module-hook")
    assert alert_channels.resolve_alert_webhook(None, "health") == "https://example.com/module-hook"


# ================= 底层读写：区分「未配置」与「显式清空」 =================
def test_get_webhook_override_distinguishes_missing_and_empty(monkeypatch):
    _mock_db(monkeypatch, rows=[])
    assert module_webhooks.get_webhook_override("alert_channel:cbond") is None

    _mock_db(monkeypatch, rows=[("",)])
    assert module_webhooks.get_webhook_override("alert_channel:cbond") == ""

    _mock_db(monkeypatch, rows=[("https://example.com/hook",)])
    assert module_webhooks.get_webhook_override("alert_channel:cbond") == "https://example.com/hook"


def test_set_webhook_override_keeps_empty_row(monkeypatch):
    client = _mock_db(monkeypatch)
    assert alert_channels.set_channel_webhook("cbond", "  ") is True
    sql, params = client.executed[-1]
    assert "INSERT" in sql.upper()
    assert params[0] == "alert_channel:cbond" and params[1] == ""
    assert not any("DELETE" in s.upper() for s, _ in client.executed)


def test_set_webhook_override_stores_custom_url(monkeypatch):
    client = _mock_db(monkeypatch)
    assert alert_channels.set_channel_webhook("etf", "  https://example.com/etf  ") is True
    sql, params = client.executed[-1]
    assert params[1] == "https://example.com/etf" and params[2] == "https://example.com/etf"


def test_reset_channel_webhook_deletes_row(monkeypatch):
    client = _mock_db(monkeypatch)
    assert alert_channels.reset_channel_webhook("cbond") is True
    sql, params = client.executed[-1]
    assert sql.strip().upper().startswith("DELETE")
    assert params == ["alert_channel:cbond"]


# ================= 界面辅助 =================
def test_channel_webhook_source_labels(monkeypatch):
    monkeypatch.setattr(alert_channels, "get_channel_override", lambda c: None)
    _env_default(monkeypatch, {"cbond": "https://example.com/env",
                               "usstock": "https://example.com/env2"})
    assert alert_channels.channel_webhook_source("cbond") == "部署环境默认（可转债专用群）"
    assert alert_channels.channel_webhook_source("usstock") == "部署环境默认（美股专用群）"

    _env_default(monkeypatch, {})
    monkeypatch.setattr(module_webhooks, "get_module_webhook", lambda name, fb: "")
    assert alert_channels.channel_webhook_source("crypto") == "全局 FEISHU_WEBHOOK"

    monkeypatch.setattr(module_webhooks, "get_module_webhook",
                        lambda name, fb: "https://example.com/etf"
                        if name == "etf_rsi" else fb)
    assert alert_channels.channel_webhook_source("etf") == "etf_rsi 模块专属 Webhook"

    monkeypatch.setattr(alert_channels, "get_channel_override", lambda c: "")
    assert alert_channels.channel_webhook_source("cbond") == "全局 Webhook（界面已清空）"

    monkeypatch.setattr(alert_channels, "get_channel_override", lambda c: "https://x/hook")
    assert alert_channels.channel_webhook_source("cbond") == "界面自定义"


def test_effective_channel_webhook_uses_representative_module(monkeypatch):
    monkeypatch.setattr(alert_channels, "get_channel_override", lambda c: None)
    _env_default(monkeypatch, {"cbond": "https://example.com/cbond-env",
                               "usstock": "https://example.com/usstock-env"})
    assert alert_channels.effective_channel_webhook("cbond") == "https://example.com/cbond-env"
    assert (alert_channels.effective_channel_webhook("usstock")
            == "https://example.com/usstock-env")
