from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import get_session
from app.models import AuthSession, Category, ImportBatch, IdempotencyKey, KeywordRule, User
from app.routers.auth import hash_password

DEFAULT_CATEGORIES = {
    "EXPENSE": {
        "餐饮美食": ["早餐", "午餐", "晚餐", "外卖", "咖啡茶饮", "零食水果"],
        "交通出行": ["公交地铁", "打车", "加油", "停车", "其他交通"],
        "购物消费": ["日用百货", "服饰鞋包", "数码电器", "其他购物"],
        "居家生活": ["房租", "水电煤", "家庭用品", "宽带话费"],
        "医疗健康": ["医疗", "药品", "保健"],
        "娱乐休闲": ["电影", "旅游", "运动", "其他娱乐"],
        "人情往来": ["送礼", "红包", "聚会"],
        "教育学习": ["学费", "书籍", "培训"],
        "其他支出": ["其他支出"],
    },
    "INCOME": {
        "工资收入": ["工资", "奖金", "补贴"],
        "投资理财": ["利息", "投资收益"],
        "其他收入": ["兼职", "其他收入"],
    },
}

DEFAULT_KEYWORDS = {
    "EXPENSE": {
        "美团": ("餐饮美食", "外卖", 100),
        "饿了么": ("餐饮美食", "外卖", 100),
        "星巴克": ("餐饮美食", "咖啡茶饮", 100),
        "瑞幸": ("餐饮美食", "咖啡茶饮", 100),
        "滴滴": ("交通出行", "打车", 100),
        "高德打车": ("交通出行", "打车", 110),
        "京东": ("购物消费", "日用百货", 100),
        "淘宝": ("购物消费", "日用百货", 100),
        "天猫": ("购物消费", "日用百货", 100),
        "携程": ("娱乐休闲", "旅游", 100),
    },
    "INCOME": {
        "工资": ("工资收入", "工资", 100),
        "奖金": ("工资收入", "奖金", 100),
        "利息": ("投资理财", "利息", 100),
    },
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _select_users(db: Session, username: str | None, user_id: int | None) -> list[User]:
    if username is not None:
        user = db.scalar(select(User).where(User.username == username))
        return [] if user is None else [user]
    if user_id is not None:
        user = db.get(User, user_id)
        return [] if user is None else [user]
    return list(db.scalars(select(User).order_by(User.id)).all())


def seed_user(username: str, password: str) -> int:
    with get_session() as db:
        user = User(username=username, password_hash=hash_password(password), created_at=_now())
        db.add(user)
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            print(f"user already exists: {username}", file=sys.stderr)
            return 1
        db.refresh(user)
        print(f"created user {user.username} (id={user.id})")
        return 0


def _get_or_create_category(
    db: Session,
    user_id: int,
    parent: Category | None,
    name: str,
    flow_type: str,
) -> Category:
    category = db.scalar(select(Category).where(
        Category.user_id == user_id,
        Category.parent_id == (parent.id if parent else None),
        Category.name == name,
        Category.flow_type == flow_type,
    ))
    if category is not None:
        return category
    category = Category(
        user_id=user_id,
        parent_id=parent.id if parent else None,
        level=2 if parent else 1,
        name=name,
        flow_type=flow_type,
        sort_order=0,
        is_system=True,
        is_archived=False,
        created_at=_now(),
    )
    db.add(category)
    db.flush()
    return category


def seed_defaults(username: str | None = None, user_id: int | None = None) -> int:
    with get_session() as db:
        users = _select_users(db, username, user_id)
        for user in users:
            child_ids: dict[tuple[str, str, str], int] = {}
            for flow_type, parents in DEFAULT_CATEGORIES.items():
                for parent_name, children in parents.items():
                    parent = _get_or_create_category(db, user.id, None, parent_name, flow_type)
                    for child_name in children:
                        child = _get_or_create_category(db, user.id, parent, child_name, flow_type)
                        child_ids[(flow_type, parent_name, child_name)] = child.id
            db.flush()
            for flow_type, patterns in DEFAULT_KEYWORDS.items():
                for pattern, (parent_name, child_name, priority) in patterns.items():
                    category_id = child_ids[(flow_type, parent_name, child_name)]
                    existing = db.scalar(select(KeywordRule).where(
                        KeywordRule.user_id == user.id,
                        KeywordRule.pattern == pattern,
                        KeywordRule.flow_type == flow_type,
                        KeywordRule.category_id == category_id,
                    ))
                    if existing is None:
                        db.add(KeywordRule(
                            user_id=user.id,
                            pattern=pattern,
                            priority=priority,
                            flow_type=flow_type,
                            category_id=category_id,
                        ))
            db.flush()
            print(f"seeded defaults for {user.username} (id={user.id})")
        db.commit()
    return 0


def cleanup_expired() -> int:
    now = _now()
    with get_session() as db:
        idempotency_count = db.execute(delete(IdempotencyKey).where(IdempotencyKey.expires_at < now)).rowcount or 0
        session_count = db.execute(delete(AuthSession).where(AuthSession.expires_at < now)).rowcount or 0
        batch_count = db.execute(delete(ImportBatch).where(
            ImportBatch.status == "PREVIEW",
            ImportBatch.expires_at < now,
        )).rowcount or 0
        db.commit()
    print(
        f"deleted idempotency_keys={idempotency_count} "
        f"auth_sessions={session_count} preview_batches={batch_count}"
    )
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    subparsers = parser.add_subparsers(dest="command", required=True)

    seed_user_parser = subparsers.add_parser("seed-user")
    seed_user_parser.add_argument("username_pos", nargs="?")
    seed_user_parser.add_argument("password_pos", nargs="?")
    seed_user_parser.add_argument("--username")
    seed_user_parser.add_argument("--password")

    defaults_parser = subparsers.add_parser("seed-defaults")
    defaults_parser.add_argument("--username")
    defaults_parser.add_argument("--user-id", type=int)

    subparsers.add_parser("cleanup-expired")
    return parser


def main() -> int:
    args = _parser().parse_args()
    if args.command == "seed-user":
        username = args.username or args.username_pos
        password = args.password or args.password_pos
        if not username or not password:
            print("seed-user requires username and password", file=sys.stderr)
            return 2
        return seed_user(username, password)
    if args.command == "seed-defaults":
        if args.username and args.user_id is not None:
            print("seed-defaults accepts either --username or --user-id", file=sys.stderr)
            return 2
        return seed_defaults(args.username, args.user_id)
    return cleanup_expired()


if __name__ == "__main__":
    raise SystemExit(main())
