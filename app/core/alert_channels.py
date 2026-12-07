"""飞书报警通道（按资产类别拆分）的契约与常量。

纯配置 / 纯映射，不依赖 DB、streamlit 或网络，供 application / infrastructure /
interfaces 三层共用。真正读写覆盖值、解析生效 Webhook 的实现在
app.infrastructure.db.alert_channels。

优先级（resolve_alert_webhook）：
    界面配置的类别覆盖值 > 部署环境默认 Webhook > 原模块专属 Webhook > 全局 FEISHU_WEBHOOK

安全约定（务必遵守）：
    飞书自定义机器人的 Webhook URL 本身就是群发凭据，谁拿到都能直接往群里发消息，
    不需要登录、不需要是群成员。因此真实地址**绝不能写进源码、测试或任何提交到
    仓库的文件**（本仓库是公开的）。真实地址只允许存在于：
      1. 界面配置（存数据库 module_webhooks 的 alert_channel:* 覆盖值）；
      2. 服务器 .env / st.secrets 的 FEISHU_WEBHOOK_<CATEGORY> 配置项。
    本模块只保存配置项「名字」，不保存值。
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

# 支持「部署环境默认」的类别及其配置项名。真实 URL 由
# app.core.config.feishu_channel_webhook() 在运行时从 .env / st.secrets 读取。
# 想给某个类别配专用群，优先在「报警设置」界面填写（存数据库，不进仓库）。
DEFAULT_CHANNEL_ENV_VARS = {
    "cbond": "FEISHU_WEBHOOK_CBOND",
    "usstock": "FEISHU_WEBHOOK_USSTOCK",
}

# 界面「来源」文案：说清是部署环境里配置的专用群，而不是硬编码在代码里
DEFAULT_CHANNEL_SOURCE_LABELS = {
    "cbond": "部署环境默认（可转债专用群）",
    "usstock": "部署环境默认（美股专用群）",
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
