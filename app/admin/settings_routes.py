"""Controlled system parameter configuration routes (Vol 5 §4.18)."""

from typing import Any

from fastapi import APIRouter, Request
from pydantic import ConfigDict, Field
from sqlalchemy import select, text

from app.admin.procurement_routes import access, verify_operator
from app.admin.routes import WRITE, Auth, ConfirmedAction, Staff, action_service
from app.admin.workspace import allowed
from app.core.errors import ApiError
from app.core.service import Actor

router = APIRouter(prefix="/admin/v1/system/settings")

CONTROLLED_SETTINGS: dict[str, dict[str, Any]] = {
    "catalog.display_attribute_minimum": {
        "group": "算法与目录",
        "label": "展示属性最低份额门槛",
        "type": "int",
        "unit": "%",
        "min": 1,
        "max": 50,
        "initial": 10,
        "algorithm_sensitive": True,
    },
    "reading.recalc_monthly_limit": {
        "group": "测算与解读",
        "label": "每档案每月重测次数上限",
        "type": "int",
        "unit": "次/月",
        "min": 1,
        "max": 20,
        "initial": 3,
        "algorithm_sensitive": False,
    },
    "reading.ai_timeout_seconds": {
        "group": "测算与解读",
        "label": "AI 解读超时回落时长",
        "type": "int",
        "unit": "秒",
        "min": 5,
        "max": 55,
        "initial": 30,
        "algorithm_sensitive": False,
    },
    "order.payment_due_hours": {
        "group": "订单与售后",
        "label": "普通订单待付款有效期",
        "type": "int",
        "unit": "小时",
        "min": 1,
        "max": 168,
        "initial": 12,
        "algorithm_sensitive": False,
    },
    "order.free_paid_cancellations_month": {
        "group": "订单与售后",
        "label": "已付款未发货每月免费取消次数",
        "type": "int",
        "unit": "次/月",
        "min": 0,
        "max": 20,
        "initial": 3,
        "algorithm_sensitive": False,
    },
    "order.cancel_fee_minor": {
        "group": "订单与售后",
        "label": "超次取消手续费（美分，D7）",
        "type": "int",
        "unit": "美分",
        "min": 0,
        "max": 100000,
        "initial": 500,
        "algorithm_sensitive": False,
    },
    "order.delivery_fallback_days": {
        "group": "订单与售后",
        "label": "无物流送达回传时自动签收天数",
        "type": "int",
        "unit": "天",
        "min": 3,
        "max": 60,
        "initial": 14,
        "algorithm_sensitive": False,
    },
    "aftersale.window_days": {
        "group": "订单与售后",
        "label": "售后申请有效天数（D25）",
        "type": "int",
        "unit": "天",
        "min": 7,
        "max": 180,
        "initial": 30,
        "algorithm_sensitive": False,
    },
    "aftersale.review_threshold": {
        "group": "订单与售后",
        "label": "客户售后防滥用复核阈值",
        "type": "int",
        "unit": "次",
        "min": 1,
        "max": 20,
        "initial": 3,
        "algorithm_sensitive": False,
    },
    "outreach.weekly_cap": {
        "group": "触达与通知",
        "label": "营销邮件每周频控上限",
        "type": "int",
        "unit": "封/周",
        "min": 0,
        "max": 7,
        "initial": 1,
        "algorithm_sensitive": False,
    },
    "outreach.monthly_cap": {
        "group": "触达与通知",
        "label": "营销邮件每月频控上限",
        "type": "int",
        "unit": "封/月",
        "min": 0,
        "max": 31,
        "initial": 4,
        "algorithm_sensitive": False,
    },
    "outreach.attributeless_new_piece_email": {
        "group": "触达与通知",
        "label": "无属性新品触发新品邮件（D5）",
        "type": "bool",
        "unit": "",
        "initial": False,
        "algorithm_sensitive": False,
    },
    "retention.tax_order_years": {
        "group": "安全与留存",
        "label": "匿名化订单税务留存年限（V8b）",
        "type": "int",
        "unit": "年",
        "min": 3,
        "max": 15,
        "initial": 7,
        "algorithm_sensitive": False,
    },
    "retention.packing_video_days": {
        "group": "安全与留存",
        "label": "打包存证保留天数",
        "type": "int",
        "unit": "天",
        "min": 30,
        "max": 365,
        "initial": 120,
        "algorithm_sensitive": False,
    },
}


class SettingUpdateInput(ConfirmedAction):
    model_config = ConfigDict(extra="forbid")
    value: int | bool = Field(...)


def _validate_value(meta: dict[str, Any], value: Any) -> int | bool:
    kind = meta["type"]
    if kind == "bool":
        if type(value) is not bool:
            raise ApiError("validation_failed", {"field": "value"})
        return value
    if type(value) is not int or not (meta["min"] <= value <= meta["max"]):
        raise ApiError("validation_failed", {"field": "value"})
    return value


@router.get("")
def list_settings(auth: Auth, user: Staff):
    grants = access(auth, user, "system")
    keys = list(CONTROLLED_SETTINGS)
    with auth.connect() as connection:
        rows = connection.execute(
            """
            SELECT s.setting_key, s.value, s.modified_at, st.account AS modified_by
            FROM settings s
            LEFT JOIN staff st ON st.id = s.modified_by
            WHERE s.setting_key = ANY(%s) AND s.deleted_at IS NULL
            """,
            (keys,),
        ).fetchall()
        history = connection.execute(
            """
            SELECT ch.occurred_at, s.setting_key, ch.old_value, ch.new_value,
                   ch.reason, st.account AS actor
            FROM admin_change_audit ch
            JOIN settings s ON s.id = ch.record_id
            LEFT JOIN staff st ON ch.actor_type = 'staff' AND st.id = ch.actor_id
            WHERE ch.table_name = 'settings' AND ch.field_name = 'value'
              AND s.setting_key = ANY(%s)
            ORDER BY ch.id DESC LIMIT 50
            """,
            (keys,),
        ).fetchall()

    stored = {r["setting_key"]: r for r in rows}
    items = []
    for key, meta in CONTROLLED_SETTINGS.items():
        rec = stored.get(key)
        items.append(
            {
                "key": key,
                "group": meta["group"],
                "label": meta["label"],
                "type": meta["type"],
                "unit": meta["unit"],
                "min": meta.get("min"),
                "max": meta.get("max"),
                "initial_value": meta["initial"],
                "current_value": rec["value"] if rec is not None else meta["initial"],
                "algorithm_sensitive": meta["algorithm_sensitive"],
                "modified_at": rec["modified_at"] if rec is not None else None,
                "modified_by": rec["modified_by"] if rec is not None else None,
            }
        )
    return {
        "items": items,
        "history": history,
        "can_edit": allowed(user, grants, "system", write=True),
        "is_super_admin": user["level"] == "super_admin",
    }


@router.post("/{setting_key:path}", dependencies=WRITE)
def update_setting(
    setting_key: str,
    body: SettingUpdateInput,
    request: Request,
    auth: Auth,
    user: Staff,
):
    meta = CONTROLLED_SETTINGS.get(setting_key)
    if meta is None:
        raise ApiError("not_found")
    access(auth, user, "system", write=True)
    if meta["algorithm_sensitive"] and user["level"] != "super_admin":
        raise ApiError("forbidden")
    value = _validate_value(meta, body.value)
    service = action_service(request, auth, user, body)
    with service.transaction(
        Actor("staff", user["id"]), "setting.update", reason=body.reason
    ) as unit:
        verify_operator(unit, user, "system")
        unit.connection.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:lock_key, 0))"),
            {"lock_key": f"setting:{setting_key}"},
        )
        table = unit.service.tables["settings"]
        existing = (
            unit.connection.execute(
                select(table)
                .where(table.c.setting_key == setting_key)
                .with_for_update()
            )
            .mappings()
            .one_or_none()
        )
        if existing is None:
            unit.create(
                table,
                {
                    "setting_key": setting_key,
                    "value": value,
                    "modified_by": user["id"],
                    "modified_at": unit.now,
                },
            )
        else:
            unit.change(
                table,
                existing["id"],
                existing["version"],
                {
                    "value": value,
                    "deleted_at": None,
                    "deleted_by": None,
                    "modified_by": user["id"],
                    "modified_at": unit.now,
                },
            )
    return {"key": setting_key, "value": value}
