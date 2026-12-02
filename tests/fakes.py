from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import discord
import pendulum

CHANNEL_ID = 100
ROLE_ID = 200
GUILD_ID = 10

# the cog tests use this date as today
TODAY = pendulum.local(2026, 12, 2)


def http_error() -> discord.HTTPException:
    return discord.HTTPException(SimpleNamespace(status=500, reason="boom"), "boom")


class FakeRole:
    def __init__(self, role_id: int = ROLE_ID) -> None:
        self.id = role_id
        self.mention = f"<@&{role_id}>"

    def __repr__(self) -> str:
        return f"<role {self.id}>"


class FakeMember(discord.Member):
    def __init__(
        self,
        member_id: int,
        guild: FakeGuild,
        *,
        name: str | None = None,
        fail: bool = False,
    ) -> None:
        self.guild = guild
        self._fake_id = member_id
        self._fake_name = name or f"member{member_id}"
        self._fake_roles: list[object] = []
        self.fail = fail
        guild.members[member_id] = self

    @property
    def id(self) -> int:
        return self._fake_id

    @property
    def mention(self) -> str:
        return f"<@{self._fake_id}>"

    @property
    def display_name(self) -> str:
        return self._fake_name

    @property
    def roles(self) -> list[object]:
        return self._fake_roles

    async def add_roles(self, *roles: object, **_: object) -> None:
        if self.fail:
            raise http_error()
        self._fake_roles.extend(roles)

    async def remove_roles(self, *roles: object, **_: object) -> None:
        for role in roles:
            self._fake_roles.remove(role)

    def __repr__(self) -> str:
        return f"<member {self._fake_id}>"

    def __str__(self) -> str:
        return self._fake_name


class FakeChannel(discord.TextChannel):
    def __init__(self, guild: FakeGuild, channel_id: int = CHANNEL_ID) -> None:
        self.guild = guild
        self.id = channel_id
        self.name = f"channel{channel_id}"
        self.sent: list[str] = []
        self.fail = False

    async def send(self, content: str, **_: object) -> None:
        if self.fail:
            raise http_error()
        self.sent.append(content)

    def __repr__(self) -> str:
        return f"<channel {self.id}>"


class FakeGuild:
    def __init__(self, guild_id: int = GUILD_ID) -> None:
        self.id = guild_id
        self.members: dict[int, FakeMember] = {}
        self.channels: dict[int, object] = {}
        self.roles: dict[int, FakeRole] = {ROLE_ID: FakeRole()}
        self.channels[CHANNEL_ID] = FakeChannel(self)

    @property
    def channel(self) -> FakeChannel:
        channel = self.channels[CHANNEL_ID]
        assert isinstance(channel, FakeChannel)
        return channel

    @property
    def role(self) -> FakeRole:
        return self.roles[ROLE_ID]

    def get_member(self, member_id: int) -> FakeMember | None:
        return self.members.get(member_id)

    def get_channel(self, channel_id: int) -> object:
        return self.channels.get(channel_id)

    def get_role(self, role_id: int) -> FakeRole | None:
        return self.roles.get(role_id)

    def __repr__(self) -> str:
        return f"<guild {self.id}>"


class FakeBot:
    def __init__(self) -> None:
        self.guilds: dict[int, FakeGuild] = {}
        self.cogs: list[object] = []

    def get_guild(self, guild_id: int) -> FakeGuild | None:
        return self.guilds.get(guild_id)

    async def add_cog(self, cog: object) -> None:
        self.cogs.append(cog)

    def is_ready(self) -> bool:
        return True

    async def wait_until_ready(self) -> None:
        return


class FakeResponse:
    def __init__(self) -> None:
        self.messages: list[tuple[str, dict[str, object]]] = []
        self.modal: Any = None

    async def send_message(self, content: str, **kwargs: object) -> None:
        self.messages.append((content, kwargs))

    async def send_modal(self, modal: object) -> None:
        self.modal = modal

    @property
    def last(self) -> str:
        return self.messages[-1][0]

    @property
    def last_ephemeral(self) -> bool:
        return bool(self.messages[-1][1].get("ephemeral"))


class FakeInteraction:
    def __init__(self, *, user: object, guild: FakeGuild | None) -> None:
        self.user = user
        self.guild = guild
        self.response = FakeResponse()
