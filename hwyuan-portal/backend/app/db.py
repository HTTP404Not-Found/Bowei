"""SQLAlchemy engine / session setup."""
from __future__ import annotations

import logging

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings

logger = logging.getLogger(__name__)


class Base(DeclarativeBase):
    pass


def _make_engine(url: str):
    connect_args = {}
    if url.startswith("sqlite"):
        connect_args["check_same_thread"] = False
    return create_engine(url, connect_args=connect_args, future=True)


engine = _make_engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def ensure_schema(target_engine=None) -> None:
    """WORKPKG-PR6：既有表冪等補欄位（create_all 不會 ALTER 既有表）。

    目前覆蓋 ``custom_domains`` 的 ACM validation 欄位（P1-3：cert_status／
    cert_validation_name／cert_validation_value）與 ``nodes`` 的 pod 計數
    分流欄位（WORKPKG-QJ1：pod_count_user／pod_count_system）。production
    為 PVC 上的 SQLite，舊 DB 不會因 create_all 得到新欄位，缺這步查詢會
    報 unknown column。
    """
    eng = target_engine if target_engine is not None else engine
    inspector = inspect(eng)
    tables = set(inspector.get_table_names())
    if "custom_domains" in tables:
        existing = {c["name"] for c in inspector.get_columns("custom_domains")}
        additions = {
            "cert_status": "VARCHAR(32)",
            "cert_validation_name": "VARCHAR(253)",
            "cert_validation_value": "VARCHAR(253)",
        }
        for name, coltype in additions.items():
            if name not in existing:
                with eng.begin() as conn:
                    conn.execute(text(f"ALTER TABLE custom_domains ADD COLUMN {name} {coltype}"))
                logger.info("ensure_schema: added custom_domains.%s", name)
    # WORKPKG-QJ1：nodes 表 pod 計數分流欄位（同一冪等模式）
    if "nodes" in tables:
        existing = {c["name"] for c in inspector.get_columns("nodes")}
        additions = {
            "pod_count_user": "INTEGER DEFAULT 0",
            "pod_count_system": "INTEGER DEFAULT 0",
            # 節點是否支援 KVM（只有這類節點能跑租戶容器）
            "kvm": "BOOLEAN DEFAULT 0",
        }
        for name, coltype in additions.items():
            if name not in existing:
                with eng.begin() as conn:
                    conn.execute(text(f"ALTER TABLE nodes ADD COLUMN {name} {coltype}"))
                logger.info("ensure_schema: added nodes.%s", name)


def get_db():
    """FastAPI dependency yielding a database session."""
    db: Session = SessionLocal()
    try:
        yield db
    finally:
        db.close()
