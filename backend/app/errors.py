from __future__ import annotations

from typing import Any


ERROR_MESSAGES: dict[str, str] = {
    "INVALID_CREDENTIALS": "用户名或密码错误",
    "TOKEN_EXPIRED": "登录令牌已过期",
    "INVALID_TOKEN": "登录令牌无效",
    "NOT_FOUND": "资源不存在",
    "DUPLICATE_RESOURCE": "资源已存在",
    "ACCOUNT_IN_USE": "账户已关联历史流水，无法删除",
    "CATEGORY_IN_USE": "分类已关联历史流水，无法删除",
    "CATEGORY_HAS_CHILDREN": "一级分类下仍有二级分类，无法删除",
    "RESOURCE_ARCHIVED": "不能引用已停用资源",
    "CATEGORY_FLOW_MISMATCH": "分类方向与请求不匹配",
    "IDEMPOTENCY_KEY_REUSED": "幂等键已用于不同请求",
    "TOO_MANY_LOGIN_ATTEMPTS": "登录尝试过于频繁，请稍后再试",
    "TOO_MANY_PREVIEW_BATCHES": "未处理的账单预览过多，请先放弃或提交已有预览",
    "AMOUNT_TOO_LARGE": "金额超过系统允许上限",
    "VALIDATION_ERROR": "请求参数校验失败",
    "INTERNAL_ERROR": "服务器内部错误",
}


class AppError(Exception):
    def __init__(
        self,
        status_code: int,
        code: str,
        message: str | None = None,
        detail: Any = None,
    ) -> None:
        self.status_code = status_code
        self.code = code
        self.message = message or ERROR_MESSAGES.get(code, code)
        self.detail = detail
        super().__init__(self.message)


def not_found(resource: str, resource_id: int) -> AppError:
    return AppError(404, "NOT_FOUND", detail={"resource": resource, "id": resource_id})


def duplicate(field: str = "name") -> AppError:
    return AppError(409, "DUPLICATE_RESOURCE", detail={"field": field})
