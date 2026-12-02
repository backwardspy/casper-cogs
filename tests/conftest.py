from __future__ import annotations

import asyncio
import inspect
from typing import TYPE_CHECKING

import pendulum
import pytest
from redbot.core import data_manager
from redbot.core._drivers import json as json_driver

from meatballday.cog import MeatballDay
from tests.fakes import TODAY, FakeBot, FakeGuild

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path


@pytest.hookimpl(tryfirst=True)
def pytest_pyfunc_call(pyfuncitem: pytest.Function) -> bool | None:
    """Run `async def` tests in a new event loop."""
    if not inspect.iscoroutinefunction(pyfuncitem.obj):
        return None
    names = pyfuncitem._fixtureinfo.argnames
    asyncio.run(pyfuncitem.obj(**{name: pyfuncitem.funcargs[name] for name in names}))
    return True


@pytest.fixture(autouse=True)
def today(monkeypatch: pytest.MonkeyPatch) -> pendulum.DateTime:
    monkeypatch.setattr(pendulum, "today", lambda: TODAY)
    monkeypatch.setattr(pendulum, "now", lambda: TODAY.at(10))
    monkeypatch.setattr(pendulum, "tomorrow", lambda: TODAY.add(days=1))
    return TODAY


@pytest.fixture
def bot() -> FakeBot:
    return FakeBot()


@pytest.fixture
def guild(bot: FakeBot) -> FakeGuild:
    guild = FakeGuild()
    bot.guilds[guild.id] = guild
    return guild


@pytest.fixture
def cog(tmp_path: Path, bot: FakeBot) -> Iterator[MeatballDay]:
    data_manager.basic_config = {
        "DATA_PATH": str(tmp_path),
        "COG_PATH_APPEND": "cogs",
        "CORE_PATH_APPEND": "core",
        "STORAGE_TYPE": "JSON",
        "STORAGE_DETAILS": {},
    }
    # red keeps one datastore for each cog name. its locks work in only one event loop.
    # we remove both, so each test starts with empty data.
    json_driver._shared_datastore.pop("MeatballDay", None)
    json_driver._locks.pop("MeatballDay", None)
    yield MeatballDay(bot)
    json_driver._shared_datastore.pop("MeatballDay", None)
    json_driver._locks.pop("MeatballDay", None)
