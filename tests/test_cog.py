from __future__ import annotations

import asyncio
import logging

import pendulum
import pytest

from meatballday import setup
from meatballday.cog import (
    MeatballDay,
    MeatballSetModal,
    NotInGuildError,
    ensure_guild,
    resolve_display,
    try_send,
)
from tests.fakes import (
    CHANNEL_ID,
    ROLE_ID,
    TODAY,
    FakeBot,
    FakeGuild,
    FakeInteraction,
    FakeMember,
    FakeRole,
)

ANNOUNCEMENT = "It's {}'s Meatball Day! :partying_face::tada:"


async def _configure(cog: MeatballDay, guild: FakeGuild) -> None:
    await cog.config.guild(guild).channel.set(CHANNEL_ID)
    await cog.config.guild(guild).role.set(ROLE_ID)


async def _set_day(cog: MeatballDay, member: FakeMember, month: int, day: int) -> None:
    await cog.config.member(member).month.set(month)
    await cog.config.member(member).day.set(day)


async def _submit(
    interaction: FakeInteraction,
    month: str,
    day: str,
) -> None:
    modal = interaction.response.modal
    assert isinstance(modal, MeatballSetModal)
    modal.month._value = month
    modal.day._value = day
    await modal.on_submit(interaction)


def _move_clock(monkeypatch: pytest.MonkeyPatch, day: pendulum.DateTime) -> None:
    monkeypatch.setattr(pendulum, "today", lambda: day)


# --- helpers ---


async def test_resolve_display(guild: FakeGuild) -> None:
    FakeMember(1, guild)
    assert resolve_display(guild, "<@1>") == "<@1>"
    assert resolve_display(guild, "1") == "<@1>"
    assert resolve_display(guild, "2") == "2"
    assert resolve_display(guild, "Grandma") == "Grandma"


async def test_ensure_guild_outside_guild() -> None:
    with pytest.raises(NotInGuildError):
        ensure_guild(FakeInteraction(user=object(), guild=None))


async def test_try_send(guild: FakeGuild, caplog: pytest.LogCaptureFixture) -> None:
    assert await try_send(guild.channel, "hi")
    guild.channel.fail = True
    assert not await try_send(guild.channel, "hi")
    assert guild.channel.sent == ["hi"]
    assert "Failed to send message" in caplog.text


# --- user commands ---


async def test_get_unset(cog: MeatballDay, guild: FakeGuild) -> None:
    interaction = FakeInteraction(user=FakeMember(1, guild), guild=guild)
    await MeatballDay.meatball_get.callback(cog, interaction)
    assert interaction.response.last.startswith("You have not set your Meatball Day")
    assert "`/meatball-set`" in interaction.response.last
    assert interaction.response.last_ephemeral


async def test_get_outside_guild(cog: MeatballDay) -> None:
    interaction = FakeInteraction(user=object(), guild=None)
    with pytest.raises(NotInGuildError):
        await MeatballDay.meatball_get.callback(cog, interaction)


async def test_set_then_get(cog: MeatballDay, guild: FakeGuild) -> None:
    member = FakeMember(1, guild)
    interaction = FakeInteraction(user=member, guild=guild)
    await MeatballDay.meatball_set.callback(cog, interaction)
    await _submit(interaction, "2", "29")
    assert interaction.response.last == (
        "I have set your Meatball Day to February 29th! :calendar:"
    )
    assert interaction.response.last_ephemeral
    assert await cog.config.member(member).all() == {"month": 2, "day": 29}

    await MeatballDay.meatball_get.callback(cog, interaction)
    assert interaction.response.last == "Your Meatball Day is February 29th. :calendar:"


@pytest.mark.parametrize(
    ("month", "day", "error"),
    [
        ("2", "30", "30 is out of range 1-29"),
        ("13", "1", "13 is out of range 1-12"),
        ("x", "1", "x is not a number"),
    ],
)
async def test_set_invalid(
    cog: MeatballDay,
    guild: FakeGuild,
    month: str,
    day: str,
    error: str,
) -> None:
    member = FakeMember(1, guild)
    interaction = FakeInteraction(user=member, guild=guild)
    await MeatballDay.meatball_set.callback(cog, interaction)
    await _submit(interaction, month, day)
    assert interaction.response.last == f"{error}. Please try again."
    assert interaction.response.last_ephemeral
    assert await cog.config.member(member).all() == {"month": None, "day": None}


async def test_forget(cog: MeatballDay, guild: FakeGuild) -> None:
    member = FakeMember(1, guild)
    await _set_day(cog, member, 3, 4)
    interaction = FakeInteraction(user=member, guild=guild)
    await MeatballDay.meatball_forget.callback(cog, interaction)
    assert await cog.config.member(member).all() == {"month": None, "day": None}
    assert interaction.response.last_ephemeral


# --- /meatball-next ---


async def _next(cog: MeatballDay, guild: FakeGuild) -> str:
    interaction = FakeInteraction(user=FakeMember(999, guild), guild=guild)
    await MeatballDay.meatball_next.callback(cog, interaction)
    return interaction.response.last


async def test_next_nobody(cog: MeatballDay, guild: FakeGuild) -> None:
    assert (await _next(cog, guild)).startswith("Nobody has set their Meatball Day")


async def test_next_picks_earliest(cog: MeatballDay, guild: FakeGuild) -> None:
    await _set_day(cog, FakeMember(1, guild), 1, 5)
    await _set_day(cog, FakeMember(2, guild), 12, 20)
    await cog.config.guild(guild).custom_members.set(
        {"Grandma": {"month": 12, "day": 25}},
    )
    assert (
        await _next(cog, guild)
        == "Next Meatball Day is for <@2> on Dec 20, 2026! :eyes:"
    )


async def test_next_skips_today(cog: MeatballDay, guild: FakeGuild) -> None:
    await _set_day(cog, FakeMember(1, guild), TODAY.month, TODAY.day)
    assert (
        await _next(cog, guild)
        == "Next Meatball Day is for <@1> on Dec 02, 2027! :eyes:"
    )


async def test_next_custom_member(cog: MeatballDay, guild: FakeGuild) -> None:
    FakeMember(1, guild)
    await cog.config.guild(guild).custom_members.set(
        {"Grandma": {"month": 3, "day": 1}, "<@1>": {"month": 1, "day": 1}},
    )
    assert (
        await _next(cog, guild)
        == "Next Meatball Day is for <@1> on Jan 01, 2027! :eyes:"
    )


async def test_next_skips_impossible_dates(cog: MeatballDay, guild: FakeGuild) -> None:
    await _set_day(cog, FakeMember(1, guild), 2, 30)
    await cog.config.guild(guild).custom_members.set(
        {"Bad": {"month": 4, "day": 31}, "Leap": {"month": 2, "day": 29}},
    )
    assert (
        await _next(cog, guild)
        == "Next Meatball Day is for Leap on Feb 28, 2027! :eyes:"
    )


async def test_next_only_departed_members(cog: MeatballDay, guild: FakeGuild) -> None:
    member = FakeMember(1, guild)
    await _set_day(cog, member, 5, 5)
    del guild.members[1]
    assert (await _next(cog, guild)).startswith("Nobody has set their Meatball Day")


# --- admin commands ---


async def test_role_and_channel(cog: MeatballDay, guild: FakeGuild) -> None:
    interaction = FakeInteraction(user=FakeMember(1, guild), guild=guild)
    await MeatballDay.meatball_role.callback(cog, interaction, FakeRole(5))
    assert await cog.config.guild(guild).role() == 5
    assert interaction.response.last == "I have set the Meatball Day role to <@&5>."

    await MeatballDay.meatball_channel.callback(cog, interaction, guild.channel)
    assert await cog.config.guild(guild).channel() == CHANNEL_ID
    assert interaction.response.last == (
        f"I have set the Meatball Day channel to <#{CHANNEL_ID}>."
    )


async def test_recheck(cog: MeatballDay, guild: FakeGuild) -> None:
    await _configure(cog, guild)
    member = FakeMember(1, guild)
    await _set_day(cog, member, TODAY.month, TODAY.day)
    interaction = FakeInteraction(user=member, guild=guild)
    await MeatballDay.meatball_recheck.callback(cog, interaction)
    assert guild.role in member.roles
    assert interaction.response.last == "I have rechecked all members for Meatball Day."


async def _set_member(
    cog: MeatballDay,
    guild: FakeGuild,
    target: str,
    month: str,
    day: str,
) -> FakeInteraction:
    interaction = FakeInteraction(user=FakeMember(999, guild), guild=guild)
    await MeatballDay.meatball_set_member.callback(cog, interaction, target)
    await _submit(interaction, month, day)
    return interaction


@pytest.mark.parametrize("target", ["<@1>", "<@!1>", "1", " <@1> "])
async def test_set_member_by_reference(
    cog: MeatballDay,
    guild: FakeGuild,
    target: str,
) -> None:
    member = FakeMember(1, guild)
    # the command must remove the old custom entries for this member. if it does not,
    # the member gets two announcements.
    await cog.config.guild(guild).custom_members.set(
        {"<@1>": {"month": 1, "day": 1}, "1": {"month": 1, "day": 1}, "Bob": {}},
    )
    interaction = await _set_member(cog, guild, target, "6", "7")
    assert await cog.config.member(member).all() == {"month": 6, "day": 7}
    assert list(await cog.config.guild(guild).custom_members()) == ["Bob"]
    assert interaction.response.last == "I have set <@1>'s Meatball Day to June 7th."


async def test_set_member_absent_id(cog: MeatballDay, guild: FakeGuild) -> None:
    interaction = await _set_member(cog, guild, "<@123>", "6", "7")
    assert await cog.config.guild(guild).custom_members() == {
        "123": {"month": 6, "day": 7},
    }
    assert interaction.response.last == "I have set 123's Meatball Day to June 7th."


async def test_set_member_name_never_matches_member(
    cog: MeatballDay,
    guild: FakeGuild,
) -> None:
    member = FakeMember(1, guild, name="Grandma")
    await _set_day(cog, member, 1, 1)
    interaction = await _set_member(cog, guild, "Grandma", "6", "7")
    assert await cog.config.member(member).all() == {"month": 1, "day": 1}
    assert await cog.config.guild(guild).custom_members() == {
        "Grandma": {"month": 6, "day": 7},
    }
    assert interaction.response.last == "I have set Grandma's Meatball Day to June 7th."


async def test_set_member_same_date_keeps_announced(
    cog: MeatballDay,
    guild: FakeGuild,
) -> None:
    custom = {"Bob": {"month": 6, "day": 7, "announced": True}}
    await cog.config.guild(guild).custom_members.set(custom)
    await _set_member(cog, guild, "Bob", "6", "7")
    assert await cog.config.guild(guild).custom_members() == custom

    await _set_member(cog, guild, "Bob", "6", "8")
    assert await cog.config.guild(guild).custom_members() == {
        "Bob": {"month": 6, "day": 8},
    }


async def test_set_member_invalid(cog: MeatballDay, guild: FakeGuild) -> None:
    interaction = await _set_member(cog, guild, "Bob", "4", "31")
    assert interaction.response.last == "31 is out of range 1-30. Please try again."
    assert await cog.config.guild(guild).custom_members() == {}


# --- the daily check ---


async def test_member_gets_role_and_one_announcement(
    cog: MeatballDay,
    guild: FakeGuild,
) -> None:
    await _configure(cog, guild)
    member = FakeMember(1, guild)
    other = FakeMember(2, guild)
    await _set_day(cog, member, TODAY.month, TODAY.day)
    await _set_day(cog, other, 1, 1)

    await cog._update_meatball_roles()
    await cog._update_meatball_roles()
    assert member.roles == [guild.role]
    assert other.roles == []
    assert guild.channel.sent == [ANNOUNCEMENT.format("<@1>")]


async def test_role_removed_after_day(
    cog: MeatballDay,
    guild: FakeGuild,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await _configure(cog, guild)
    member = FakeMember(1, guild)
    await _set_day(cog, member, TODAY.month, TODAY.day)
    await cog._update_meatball_roles()

    _move_clock(monkeypatch, TODAY.add(days=1))
    await cog._update_meatball_roles()
    assert member.roles == []
    assert len(guild.channel.sent) == 1


async def test_failed_role_change_does_not_stop_others(
    cog: MeatballDay,
    guild: FakeGuild,
    caplog: pytest.LogCaptureFixture,
) -> None:
    await _configure(cog, guild)
    broken = FakeMember(1, guild, fail=True)
    member = FakeMember(2, guild)
    await _set_day(cog, broken, TODAY.month, TODAY.day)
    await _set_day(cog, member, TODAY.month, TODAY.day)

    await cog._update_meatball_roles()
    assert broken.roles == []
    assert member.roles == [guild.role]
    assert guild.channel.sent == [ANNOUNCEMENT.format("<@2>")]
    assert "Failed to update Meatball Day role for member1" in caplog.text


async def test_custom_member_announced_once_per_year(
    cog: MeatballDay,
    guild: FakeGuild,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await _configure(cog, guild)
    FakeMember(1, guild)
    await cog.config.guild(guild).custom_members.set(
        {
            "Grandma": {"month": TODAY.month, "day": TODAY.day},
            "<@1>": {"month": TODAY.month, "day": TODAY.day},
            "Bob": {"month": 1, "day": 1},
        },
    )

    for _ in range(3):
        await cog._update_meatball_roles()
    assert guild.channel.sent == [
        ANNOUNCEMENT.format("Grandma"),
        ANNOUNCEMENT.format("<@1>"),
    ]
    custom = await cog.config.guild(guild).custom_members()
    assert custom["Grandma"]["announced"] is True
    assert "announced" not in custom["Bob"]

    _move_clock(monkeypatch, TODAY.add(days=1))
    await cog._update_meatball_roles()
    custom = await cog.config.guild(guild).custom_members()
    assert custom["Grandma"]["announced"] is False

    _move_clock(monkeypatch, TODAY.add(years=1))
    await cog._update_meatball_roles()
    assert len(guild.channel.sent) == 4


async def test_failed_custom_announcement_retries(
    cog: MeatballDay,
    guild: FakeGuild,
) -> None:
    await _configure(cog, guild)
    await cog.config.guild(guild).custom_members.set(
        {"Bob": {"month": TODAY.month, "day": TODAY.day}},
    )
    guild.channel.fail = True
    await cog._update_meatball_roles()
    custom = await cog.config.guild(guild).custom_members()
    assert custom["Bob"]["announced"] is False

    guild.channel.fail = False
    await cog._update_meatball_roles()
    await cog._update_meatball_roles()
    assert guild.channel.sent == [ANNOUNCEMENT.format("Bob")]


async def test_one_broken_guild_does_not_stop_others(
    cog: MeatballDay,
    bot: FakeBot,
    guild: FakeGuild,
) -> None:
    broken = FakeGuild(20)
    bot.guilds[broken.id] = broken
    for g in (broken, guild):
        await _configure(cog, g)
        await cog.config.guild(g).custom_members.set(
            {"Bob": {"month": TODAY.month, "day": TODAY.day}},
        )
    broken.channel.fail = True
    await cog._update_meatball_roles()
    assert guild.channel.sent == [ANNOUNCEMENT.format("Bob")]


async def test_departed_guild_is_forgotten(
    cog: MeatballDay,
    bot: FakeBot,
    guild: FakeGuild,
    caplog: pytest.LogCaptureFixture,
) -> None:
    gone = FakeGuild(20)
    custom_only = FakeGuild(30)
    await _set_day(cog, FakeMember(1, gone), 1, 1)
    await _configure(cog, gone)
    await cog.config.guild(custom_only).custom_members.set(
        {"Bob": {"month": 1, "day": 1}},
    )
    await _configure(cog, guild)

    await cog._update_meatball_roles()
    assert set(await cog.config.all_guilds()) == {guild.id}
    assert await cog.config.all_members() == {}

    caplog.clear()
    await cog._update_meatball_roles()
    assert "no longer exists" not in caplog.text
    assert bot.get_guild(20) is None


async def test_departed_member_is_forgotten(cog: MeatballDay, guild: FakeGuild) -> None:
    await _configure(cog, guild)
    member = FakeMember(1, guild)
    await _set_day(cog, member, 1, 1)
    del guild.members[1]
    await cog._update_meatball_roles()
    assert await cog.config.all_members(guild) == {}


@pytest.mark.parametrize("problem", ["no channel", "voice channel", "no role", "unset"])
async def test_guild_misconfigured(
    cog: MeatballDay,
    guild: FakeGuild,
    problem: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    await _configure(cog, guild)
    match problem:
        case "no channel":
            del guild.channels[CHANNEL_ID]
        case "voice channel":
            guild.channels[CHANNEL_ID] = object()
        case "no role":
            del guild.roles[ROLE_ID]
        case _:
            await cog.config.guild(guild).clear()
    member = FakeMember(1, guild)
    await _set_day(cog, member, TODAY.month, TODAY.day)

    with caplog.at_level(logging.WARNING):
        await cog._update_meatball_roles()
    assert member.roles == []
    assert "skipping" in caplog.text


# --- the check loop ---


async def test_loop_survives_failed_check(
    cog: MeatballDay,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    sleeps: list[float] = []
    calls = 0

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    async def fake_update() -> None:
        nonlocal calls
        calls += 1
        if calls == 1:
            msg = "boom"
            raise RuntimeError(msg)
        # the loop does not end by itself. on the second check, stop it.
        raise asyncio.CancelledError

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)
    monkeypatch.setattr(cog, "_update_meatball_roles", fake_update)
    cog._set_next_check()

    with pytest.raises(asyncio.CancelledError):
        await cog._check_meatball_day()
    assert calls == 2
    assert "Meatball Day check failed" in caplog.text
    # the time is 10:00. the next check is 23 hours later, but the loop waits a
    # maximum of 3 hours.
    assert sleeps[0] == 3 * 60 * 60
    assert cog.next_check == TODAY.add(days=1).at(9)


async def test_loop_checks_at_check_time(
    cog: MeatballDay,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sleeps: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    async def stop() -> None:
        raise asyncio.CancelledError

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)
    monkeypatch.setattr(cog, "_update_meatball_roles", stop)
    monkeypatch.setattr(pendulum, "now", lambda: TODAY.add(days=1).at(8, 30))
    cog._set_next_check()

    with pytest.raises(asyncio.CancelledError):
        await cog._check_meatball_day()
    assert sleeps == [30 * 60]


async def test_load_and_unload(
    cog: MeatballDay,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    started = asyncio.Event()

    async def forever() -> None:
        started.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(cog, "_check_meatball_day", forever)
    await cog.cog_load()
    await started.wait()
    assert cog.next_check == TODAY.add(days=1).at(9)
    task = cog.task
    assert task is not None

    await cog.cog_unload()
    assert cog.task is None
    assert cog.next_check is None
    with pytest.raises(asyncio.CancelledError):
        await task


async def test_loop_waits_for_ready_and_runs_overdue_check(
    cog: MeatballDay,
    bot: FakeBot,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sleeps: list[float] = []
    waited = False

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    async def wait_until_ready() -> None:
        nonlocal waited
        waited = True

    async def stop() -> None:
        raise asyncio.CancelledError

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)
    monkeypatch.setattr(bot, "is_ready", lambda: False)
    monkeypatch.setattr(bot, "wait_until_ready", wait_until_ready)
    monkeypatch.setattr(cog, "_update_meatball_roles", stop)
    # the check time is in the past, so the loop does not sleep before the check.
    cog.next_check = TODAY.at(9)

    with pytest.raises(asyncio.CancelledError):
        await cog._check_meatball_day()
    assert waited
    assert sleeps == []


async def test_loop_needs_next_check(cog: MeatballDay) -> None:
    with pytest.raises(RuntimeError, match="next_check is None"):
        await cog._check_meatball_day()


# the cog fixture configures the red data path. the setup function needs this path.
@pytest.mark.usefixtures("cog")
async def test_setup_adds_cog(bot: FakeBot) -> None:
    await setup(bot)
    assert len(bot.cogs) == 1
    assert isinstance(bot.cogs[0], MeatballDay)


@pytest.mark.parametrize(
    ("day", "has_role"),
    [
        (pendulum.local(2027, 2, 28), True),
        (pendulum.local(2027, 3, 1), False),
        (pendulum.local(2028, 2, 28), False),
        (pendulum.local(2028, 2, 29), True),
    ],
)
async def test_leapling_celebrates_on_28th(
    cog: MeatballDay,
    guild: FakeGuild,
    monkeypatch: pytest.MonkeyPatch,
    day: pendulum.DateTime,
    *,
    has_role: bool,
) -> None:
    await _configure(cog, guild)
    member = FakeMember(1, guild)
    await _set_day(cog, member, 2, 29)
    await cog.config.guild(guild).custom_members.set({"Leap": {"month": 2, "day": 29}})
    _move_clock(monkeypatch, day)

    await cog._update_meatball_roles()
    assert (guild.role in member.roles) == has_role
    assert len(guild.channel.sent) == (2 if has_role else 0)
