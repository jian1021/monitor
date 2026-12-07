"""飞书报警设置：把告警按加密货币 / ETF·A股 / 可转债 / 美股拆到不同群。"""

import streamlit as st

from app.core import alert_channels as core_channels
from app.core import config as core_config
from app.core.settings import FEISHU_WEBHOOK
from app.infrastructure.db import alert_channels as db_channels
from app.interfaces import alert_channel_controls
from app.interfaces.reload_guard import reload_if_changed

# Cloud 只重跑页面脚本、不重启进程：常量与组件模块可能仍是旧版（类别数会少一类）。
# 按依赖顺序 config → core → db → interfaces 逐个按 mtime 重载，保证类别与配置始终最新。
for _mod in (core_config, core_channels, db_channels, alert_channel_controls):
    reload_if_changed(_mod)

st.set_page_config(page_title="报警设置", page_icon="🔔", layout="wide")
st.title("🔔 报警设置")
st.caption("按资产类别把飞书告警拆到不同群。覆盖值存数据库，后台每轮告警实时读取，保存后无需重启服务。")

alert_channel_controls.render_alert_channel_settings()

with st.expander("⚙️ 全局 Webhook（只读）", expanded=False):
    if FEISHU_WEBHOOK:
        st.caption("全局 FEISHU_WEBHOOK 已配置；如需修改请改 .env / st.secrets 并重启后台进程。")
    else:
        st.warning("未配置全局 FEISHU_WEBHOOK；留空的通道只打印日志，不会推送。")

st.caption("调度健康告警（通道异常 / 连续失败）不属于资产类别，仍走 health 模块 / 全局 Webhook。")
