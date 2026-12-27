import os
from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.pool import NullPool

from app.core.config import get_settings

_settings = get_settings()
# Testlerde (pytest-asyncio her test fonksiyonu için yeni bir event loop açar)
# kalıcı bir bağlantı havuzu (QueuePool), bir testte açılıp başka bir testin
# loop'unda kapatılmaya çalışılan bağlantılar yüzünden asyncpg'de "attached to
# a different loop" hatasına yol açar. MDM_TEST_DATABASE_URL yalnızca test
# koşumlarında (tests/conftest.py) ayarlanır; üretimde bu kod yoluna girilmez.
_in_tests = bool(os.environ.get("MDM_TEST_DATABASE_URL"))
_kwargs = ({"poolclass": NullPool} if (_settings.database_url.startswith("sqlite") or _in_tests)
           else {"pool_pre_ping": True})
engine = create_async_engine(_settings.database_url, **_kwargs)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


async def get_db() -> AsyncIterator[AsyncSession]:
    """İstek başına oturum. Commit'i işleyiciler açıkça yapar; hata durumunda rollback olur."""
    async with SessionLocal() as session:
        yield session


async def init_models() -> None:
    from app import models  # noqa: F401

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
