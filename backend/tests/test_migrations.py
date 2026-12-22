"""Alembic göçleri: yalnızca PostgreSQL ile çalıştırıldığında (MDM_TEST_DATABASE_URL=postgresql+asyncpg://...)."""
import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect, text

from app.core.config import get_settings
from app.db import Base, engine, init_models
from app.migrate import prepare_database

pytestmark = pytest.mark.skipif(not get_settings().database_url.startswith("postgresql"), reason="PostgreSQL gerekir")


async def _reset():
    async with engine.begin() as c:
        await c.execute(text("drop schema public cascade"))
        await c.execute(text("create schema public"))


async def _state():
    async with engine.connect() as c:
        tables = await c.run_sync(lambda x: set(inspect(x).get_table_names()))
        ver = (await c.execute(text("select version_num from alembic_version"))).scalar()
        diff = await c.run_sync(lambda x: compare_metadata(MigrationContext.configure(x, opts={"compare_type": True}), Base.metadata))
    return tables, ver, diff


async def test_fresh_database_matches_models():
    await _reset()
    await prepare_database()
    tables, ver, diff = await _state()
    assert ver == "0002" and "devices" in tables and diff == []


async def test_legacy_create_all_database_is_stamped_and_upgraded_keeping_data():
    await _reset()
    await init_models()  # Alembic öncesi kurulum
    async with engine.begin() as c:
        # Eski sürümde olmayan sütunları ve bir tabloyu kaldırarak eski şemayı taklit et
        for col in ("token_prev_hash", "token_prev_until", "token_rotated_at"):
            await c.execute(text(f"alter table devices drop column {col}"))
        await c.execute(text("drop table device_requests"))
        await c.execute(text("insert into users (id,email,password_hash,is_active,pairing_key_id,totp_enabled,totp_last_counter,failed_attempts,created_at) "
                             "values (gen_random_uuid(),'eski@example.com','h',true,gen_random_uuid(),false,0,0,now())"))
    await prepare_database()
    tables, ver, diff = await _state()
    assert ver == "0002" and "device_requests" in tables and diff == []
    async with engine.connect() as c:
        assert (await c.execute(text("select count(*) from users where email='eski@example.com'"))).scalar() == 1
    await prepare_database()  # ikinci çalıştırma zararsız
    assert (await _state())[1] == "0002"
