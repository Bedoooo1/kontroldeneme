"""Veritabanı şemasını hazırlar.

- SQLite (geliştirme/test): create_all.
- PostgreSQL: Alembic. Alembic öncesi kurulmuş (create_all ile oluşmuş) bir veritabanı bulunursa
  eksik tablolar tamamlanır ve mevcut durum 0001 olarak işaretlenir (stamp); sonra upgrade head çalışır.
"""
import asyncio
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect

from app.core.config import get_settings

BASELINE = "0001"


def alembic_config(url: str | None = None) -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", str(Path(__file__).parent / "migrations"))
    cfg.set_main_option("sqlalchemy.url", (url or get_settings().database_url).replace("%", "%%"))
    return cfg


async def prepare_database() -> None:
    from app.db import engine, init_models

    if get_settings().database_url.startswith("sqlite"):
        await init_models()
        return
    async with engine.connect() as conn:
        tables = await conn.run_sync(lambda c: set(inspect(c).get_table_names()))
    cfg = alembic_config()
    if "users" in tables and "alembic_version" not in tables:
        await init_models()  # eski sürümlerin yaptığı gibi eksik (yeni) tabloları ekler
        await asyncio.to_thread(command.stamp, cfg, BASELINE)
    await asyncio.to_thread(command.upgrade, cfg, "head")
