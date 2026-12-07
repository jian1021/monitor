"""module_webhooks 表：按模块指定飞书 Webhook（未配置则回落到全局 FEISHU_WEBHOOK）。"""

from app.infrastructure.db.client import get_db_client

TABLE = "module_webhooks"


def ensure_table() -> bool:
    """确保 module_webhooks 表存在（module_name → webhook）。"""
    client = get_db_client()
    if not client:
        return False
    try:
        client.execute(
            f"""
            CREATE TABLE IF NOT EXISTS {TABLE} (
                module_name TEXT PRIMARY KEY,
                webhook TEXT NOT NULL,
                updated_at TEXT DEFAULT (datetime('now'))
            )
            """
        )
        return True
    except Exception as e:
        print(f"❌ 创建 module_webhooks 表失败: {e}")
        return False
    finally:
        client.close()


def get_module_webhook(module_name: str, fallback: str = "") -> str:
    """取某模块的独立 Webhook；没配置或读取失败时返回 fallback（通常是全局 Webhook）。"""
    if not ensure_table():
        return fallback
    client = get_db_client()
    if not client:
        return fallback
    try:
        rs = client.execute(
            f"SELECT webhook FROM {TABLE} WHERE module_name = ?", [module_name]
        )
        if rs.rows:
            value = str(rs.rows[0][0] or "").strip()
            return value or fallback
        return fallback
    except Exception as e:
        print(f"⚠️ 读取模块 Webhook 失败（{module_name}），回落到全局: {e}")
        return fallback
    finally:
        client.close()


def resolve_webhook(module_name: str) -> str:
    """模块专属 Webhook，未配置/读取失败回落到全局 FEISHU_WEBHOOK。"""
    from app.core.settings import FEISHU_WEBHOOK
    try:
        return get_module_webhook(module_name, FEISHU_WEBHOOK)
    except Exception as e:  # noqa: BLE001
        print(f"⚠️ 读取模块 Webhook 失败（{module_name}），使用全局: {e}")
        return FEISHU_WEBHOOK


def set_module_webhook(module_name: str, webhook: str | None) -> bool:
    """写入/清除模块 Webhook；传空串或 None 表示删除，恢复使用全局。"""
    if not ensure_table():
        return False
    client = get_db_client()
    if not client:
        return False
    try:
        value = (webhook or "").strip()
        if not value:
            client.execute(f"DELETE FROM {TABLE} WHERE module_name = ?", [module_name])
            return True
        client.execute(
            f"INSERT INTO {TABLE} (module_name, webhook, updated_at)"
            " VALUES (?, ?, datetime('now'))"
            " ON CONFLICT(module_name) DO UPDATE SET"
            " webhook = ?, updated_at = datetime('now')",
            [module_name, value, value],
        )
        return True
    except Exception as e:
        print(f"❌ 保存模块 Webhook 失败: {e}")
        return False
    finally:
        client.close()


# ================= 报警通道覆盖值（按资产类别） =================
# 与上面的「模块专属」用同一张表，但语义不同：模块专属只要没配就回落全局，
# 而通道必须能区分「未配置（走环境默认，如可转债专用群）」与「显式清空
# （强制使用全局）」。因此这里保留空值行，不做回落、不删除行。

def get_webhook_override(module_name: str) -> str | None:
    """读取原始覆盖值：无记录/读取失败 → None；有一行空值 → ""；否则 → URL。"""
    if not ensure_table():
        return None
    client = get_db_client()
    if not client:
        return None
    try:
        rs = client.execute(
            f"SELECT webhook FROM {TABLE} WHERE module_name = ?", [module_name]
        )
        if not rs.rows:
            return None
        return str(rs.rows[0][0] or "").strip()
    except Exception as e:
        print(f"⚠️ 读取通道 Webhook 失败（{module_name}），按未配置处理: {e}")
        return None
    finally:
        client.close()


def set_webhook_override(module_name: str, webhook: str | None) -> bool:
    """写入覆盖值，空串也保留一行（表示显式使用全局，而不是回到环境默认）。"""
    if not ensure_table():
        return False
    client = get_db_client()
    if not client:
        return False
    value = (webhook or "").strip()
    try:
        client.execute(
            f"INSERT INTO {TABLE} (module_name, webhook, updated_at)"
            " VALUES (?, ?, datetime('now'))"
            " ON CONFLICT(module_name) DO UPDATE SET"
            " webhook = ?, updated_at = datetime('now')",
            [module_name, value, value],
        )
        return True
    except Exception as e:
        print(f"❌ 保存通道 Webhook 失败: {e}")
        return False
    finally:
        client.close()
