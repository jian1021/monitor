"""护栏：提交到仓库的文件里不得出现真实的飞书 Webhook URL。

飞书自定义机器人的 Webhook 地址本身就是群发凭据，任何人拿到都能直接往群里
POST 消息，不需要登录、不需要是群成员。本仓库是公开的，一旦把完整地址写进
源码，自动化密钥扫描器会在几小时内抓取并用于投放钓鱼链接。

事故记录：2026-12-02 提交 5e322a6 把可转债、美股两个专用群地址硬编码进
app/core/alert_channels.py 与测试文件；2026-12-07 两个群均收到钓鱼消息。
修复方式是**重置机器人换地址**（git 历史里的旧地址删不干净），从此地址只允许
存在界面数据库或服务器 .env / st.secrets。

本测试只检查当前工作区（防再次泄露），示例占位符 `...` 不算违规。
"""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# 完整 UUID 形式的真实地址；... / <placeholder> 之类的示例不匹配
REAL_FEISHU_WEBHOOK = re.compile(
    r"https://open\.feishu\.cn/open-apis/bot/v2/hook/"
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
    r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
)

SCANNABLE_SUFFIXES = {
    ".py", ".md", ".txt", ".toml", ".yaml", ".yml", ".json",
    ".html", ".htm", ".cfg", ".ini", ".sh", ".env.example",
}


def test_no_real_feishu_webhook_in_tracked_files():
    listed = subprocess.run(
        ["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True,
    ).stdout.decode("utf-8").split("\0")

    offenders = []
    for rel in listed:
        if not rel or rel.startswith("modules/"):
            continue                       # modules/ 是外部仓库，不受本项目约束
        path = ROOT / rel
        if not path.is_file() or path.suffix not in SCANNABLE_SUFFIXES:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        if REAL_FEISHU_WEBHOOK.search(text):
            offenders.append(rel)

    assert not offenders, (
        "仓库中存在真实飞书 Webhook，公开仓库等于公开群发权限。"
        "请立即重置对应机器人并改用界面配置或 .env："
        f"{offenders}"
    )


def test_leaked_webhook_ids_are_not_in_source():
    """已泄露并作废的两个地址，连 UUID 片段都不该再出现在源码里。"""
    leaked_ids = (
        "95e91995-fcc4-48b6-ba82-c5e52589bc13",
        "097d0802-d98e-475e-99be-991962d39acc",
    )
    paths = [ROOT / "app/core/alert_channels.py", ROOT / "tests/test_alert_channels.py"]
    for path in paths:
        text = path.read_text(encoding="utf-8")
        for leaked in leaked_ids:
            assert leaked not in text, f"{path.name} 仍残留已泄露的地址片段"
