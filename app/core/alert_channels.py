"""飞书报警通道（按资产类别拆分）的契约与常量。

纯配置 / 纯映射，不依赖 DB、streamlit 或网络，供 application / infrastructure /
interfaces 三层共用。真正读写覆盖值、解析生效 Webhook 的实现在
app.infrastructure.db.alert_channels。

优先级（resolve_alert_webhook）：
    界面配置的类别覆盖值 > 内置默认 Webhook > 原模块专属 Webhook > 全局 FEISHU_WEBHOOK
"""

# 四个资产类别，顺序即界面展示顺序
CHANNELS = ("crypto", "etf", "cbond", "usstock")

CHANNEL_LABELS = {
    "crypto": "🪙 加密货币",
    "etf": "📊 ETF / A股",
    "cbond": "💴 可转债",
    "usstock": "🇺🇸 美股",
}

CHANNEL_DESCRIPTIONS = {
    "crypto": "链上代币 / 主流币 RSI、Meteora 池、代币价格到达，以及 Meme、LP、退出策略、全池扫描等链上告警",
    "etf": "ETF 周线 RSI、价格到达（A股 / 场内 ETF）",
    "cbond": "可转债 RSI、价格到达（可转债）",
    "usstock": "美股 / 美股 ETF 价格到达（腾讯美股行情，代码如 AAPL、QQQ、BRK.B）",
}

# 存进 module_webhooks 表的 key 前缀，与按模块名配置的旧记录隔离
CHANNEL_KEY_PREFIX = "alert_channel:"


def channel_key(category: str) -> str:
    return f"{CHANNEL_KEY_PREFIX}{category}"


# 界面「当前生效」展示时用的代表模块：类别未配置覆盖值时，实际发送会回落到
# 各模块自己的专属 Webhook，这里取该类最有代表性的一个用于展示。
DEFAULT_MODULE_FOR_CHANNEL = {
    "crypto": "crypto",
    "etf": "etf_rsi",
    "cbond": "rsi",
    "usstock": "price",
}

# 未配置覆盖值时的内置默认 Webhook：蒋总指定的专用群。
# 另两类留空 = 完全沿用原有行为（etf_rsi 专属群 / 各模块专属 / 全局）。
DEFAULT_CHANNEL_WEBHOOKS = {
    "cbond": "https://open.feishu.cn/open-apis/bot/v2/hook/95e91995-fcc4-48b6-ba82-c5e52589bc13",
    "usstock": "https://open.feishu.cn/open-apis/bot/v2/hook/097d0802-d98e-475e-99be-991962d39acc",
}

# 界面「来源」文案：内置默认类别各自说清是哪个专用群，别再笼统写「可转债专用群」
DEFAULT_CHANNEL_SOURCE_LABELS = {
    "cbond": "内置默认（可转债专用群）",
    "usstock": "内置默认（美股专用群）",
}

# price_alert.asset_type → 报警通道
ASSET_TYPE_CHANNELS = {
    "token": "crypto",
    "ashare": "etf",
    "cbond": "cbond",
    "usstock": "usstock",
}


def channel_for_asset(asset_type: str | None) -> str:
    """价格规则的资产类型映射到报警通道；未知类型按链上代币处理。"""
    return ASSET_TYPE_CHANNELS.get((asset_type or "token").strip().lower(), "crypto")
