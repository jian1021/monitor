"""按资产类别解析飞书报警通道。

配置存在 module_webhooks 表，key 形如 `alert_channel:cbond`，与旧的按模块名
配置（如 `etf_rsi`）互不干扰。解析优先级见 app.core.alert_channels 模块说明：

    界面覆盖值 > 部署环境默认 > 该模块原有专属 Webhook > 全局 FEISHU_WEBHOOK

真实 Webhook 地址**不在源码里**：部署环境默认从 .env / st.secrets 的
FEISHU_WEBHOOK_<CATEGORY> 读取，界面覆盖值存数据库。未配置任何通道时，
线上行为与改造前完全一致。
"""

from app.core.alert_channels import (
    DEFAULT_CHANNEL_SOURCE_LABELS,
    DEFAULT_MODULE_FOR_CHANNEL,
    channel_key,
)
from app.core import config as app_config
from app.core.settings import FEISHU_WEBHOOK
from app.infrastructure.db import module_webhooks


def builtin_default_webhook(category: str) -> str:
    """部署环境里配置的类别专用群；从未硬编码，只从 .env / st.secrets 读。

    用 getattr 取值而不是静态 import，兼容 Streamlit Cloud 只重跑页面脚本、
    sys.modules 里仍是旧版 app.core.config 的情况：旧缓存不提供环境默认，
    自动回落到模块专属 / 全局，不会因 ImportError 让整页崩掉。
    """
    loader = getattr(app_config, "feishu_channel_webhook", None)
    return loader(category) if callable(loader) else ""


def get_channel_override(category: str) -> str | None:
    """界面上存的覆盖值：None=未配置，""=显式使用全局，URL=专属群。"""
    return module_webhooks.get_webhook_override(channel_key(category))


def set_channel_webhook(category: str, webhook: str | None) -> bool:
    """保存覆盖值；空串也会被存成一行，表示明确要求回落到全局 Webhook。"""
    return module_webhooks.set_webhook_override(channel_key(category),
                                               (webhook or "").strip())


def reset_channel_webhook(category: str) -> bool:
    """删除覆盖行，回到「未配置」状态（环境默认 / 模块专属 / 全局）。"""
    return module_webhooks.set_module_webhook(channel_key(category), "")


def resolve_alert_webhook(category: str | None = None,
                          module_key: str | None = None) -> str:
    """解析本次告警该发到哪个飞书群。

    category    —— 资产类别（crypto / etf / cbond / usstock）；None 表示不走类别通道。
    module_key  —— 原模块名，用于回落该模块此前配置的专属 Webhook。
    """
    if category:
        override = get_channel_override(category)
        if override == "":
            return FEISHU_WEBHOOK          # 界面显式清空：强制全局，跳过环境与模块默认
        if override:
            return override               # 界面自定义群优先
        default = builtin_default_webhook(category)
        if default:
            return default                # 部署环境默认（类别专用群）
    if module_key:
        return module_webhooks.resolve_webhook(module_key)
    return FEISHU_WEBHOOK


def effective_channel_webhook(category: str) -> str:
    """界面输入框展示的「当前生效值」（用该类别的代表模块解析）。"""
    return resolve_alert_webhook(category, DEFAULT_MODULE_FOR_CHANNEL.get(category))


def channel_webhook_source(category: str) -> str:
    """界面说明当前值的来源，方便判断改配置会不会影响既有群。"""
    override = get_channel_override(category)
    if override == "":
        return "全局 Webhook（界面已清空）"
    if override:
        return "界面自定义"
    if builtin_default_webhook(category):
        return DEFAULT_CHANNEL_SOURCE_LABELS.get(
            category, f"部署环境默认（{category} 专用群）")
    module_key = DEFAULT_MODULE_FOR_CHANNEL.get(category)
    if module_key and module_webhooks.get_module_webhook(module_key, ""):
        return f"{module_key} 模块专属 Webhook"
    return "全局 FEISHU_WEBHOOK"
