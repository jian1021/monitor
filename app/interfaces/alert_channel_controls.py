"""飞书报警通道配置：加密货币 / ETF·A股 / 可转债 / 美股，界面可编辑。

只负责渲染与交互；覆盖值的读写与生效解析都在
app.infrastructure.db.alert_channels，页面不拼 SQL。
"""

import streamlit as st

from app.core.alert_channels import (
    CHANNELS,
    CHANNEL_DESCRIPTIONS,
    CHANNEL_LABELS,
    DEFAULT_CHANNEL_ENV_VARS,
)
from app.infrastructure.db.alert_channels import (
    channel_webhook_source,
    effective_channel_webhook,
    reset_channel_webhook,
    set_channel_webhook,
)


def render_alert_channel_settings() -> None:
    """渲染各资产类别的 Webhook 配置卡片（类别与顺序取自 core.CHANNELS）。"""
    st.subheader("🔔 飞书报警通道")
    st.caption(
        "按资产类别把告警发到不同群。优先级：此处填写 > 部署环境默认 > 各模块原有专属 Webhook > 全局；"
        "输入框留空并保存 = 强制使用全局 Webhook。"
    )
    st.info(
        "🔒 Webhook 地址就是群发凭据，拿到即可向群内发消息，请勿写进代码或公开仓库。"
        "建议直接在此处填写（存数据库，不进仓库）；也可在服务器 .env / st.secrets 配置。"
    )

    for category in CHANNELS:
        with st.container(border=True):
            st.markdown(f"**{CHANNEL_LABELS[category]}**")
            st.caption(CHANNEL_DESCRIPTIONS[category])

            effective = effective_channel_webhook(category)
            source = channel_webhook_source(category)
            env_name = DEFAULT_CHANNEL_ENV_VARS.get(category)
            help_text = f"当前来源：{source}。留空并保存则强制使用全局 Webhook。"
            if env_name:
                help_text += f" 该类部署环境默认读 {env_name}（.env / st.secrets）。"
            with st.form(f"alert_channel_form_{category}"):
                new_value = st.text_input(
                    "飞书 Webhook",
                    value=effective,
                    key=f"alert_channel_input_{category}",
                    placeholder="https://open.feishu.cn/open-apis/bot/v2/hook/...",
                    help=help_text,
                )
                save_col, reset_col = st.columns([1, 1])
                if save_col.form_submit_button("💾 保存", type="primary"):
                    value = (new_value or "").strip()
                    if value and not value.startswith(("http://", "https://")):
                        st.error("Webhook 需以 http:// 或 https:// 开头；留空表示使用全局 Webhook。")
                    elif set_channel_webhook(category, value):
                        st.toast(f"{CHANNEL_LABELS[category]} 通道已保存", icon="✅")
                        st.rerun()
                    else:
                        st.error("保存失败，请检查数据库连接。")
                if reset_col.form_submit_button("🧹 恢复默认"):
                    if reset_channel_webhook(category):
                        st.toast(f"{CHANNEL_LABELS[category]} 已恢复默认", icon="🧹")
                        st.rerun()
                    else:
                        st.error("恢复默认失败，请检查数据库连接。")

            st.caption(f"当前生效：{effective or '未配置（仅打印日志）'}　·　来源：{source}")
