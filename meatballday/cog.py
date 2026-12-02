from __future__ import annotations

import asyncio
import logging
from typing import Any, Protocol, cast

import discord
import pendulum
from redbot.core import Config, app_commands, commands

from meatballday.core import (
    ValidationError,
    format_date,
    get_day,
    get_month,
    is_today,
    next_occurrence,
    parse_member_id,
)

CHECK_TIME = pendulum.time(hour=9, minute=0)
MAX_SLEEP = pendulum.duration(hours=3)

log = logging.getLogger("red.casper_cogs.meatball_day")


class NotInGuildError(Exception):
    def __init__(self) -> None:
        super().__init__("Interaction is not in a guild, consider @guild_only")


class MeatballSetCallback(Protocol):
    async def __call__(
        self,
        month: int,
        day: int,
        *,
        interaction: discord.Interaction,
    ) -> None: ...


class MeatballSetModal(discord.ui.Modal):
    month = discord.ui.TextInput(
        label="Month",
        placeholder="1 - 12",
        min_length=1,
        max_length=2,
    )

    day = discord.ui.TextInput(
        label="Day",
        placeholder="1 - 31",
        min_length=1,
        max_length=2,
    )

    def __init__(self, callback: MeatballSetCallback) -> None:
        self.callback = callback
        super().__init__(title="Meatball Day")

    async def on_submit(self, interaction: discord.Interaction) -> None:
        try:
            month = get_month(self.month.value)
            day = get_day(self.day.value, month=month)
        except ValidationError as ex:
            await interaction.response.send_message(
                f"{ex}. Please try again.",
                ephemeral=True,
            )
            return

        await self.callback(month, day, interaction=interaction)


def resolve_display(guild: discord.Guild, identifier: str) -> str:
    if (member_id := parse_member_id(identifier)) is not None and (
        member := guild.get_member(member_id)
    ):
        return member.mention
    return identifier


def ensure_member(interaction: discord.Interaction) -> discord.Member:
    if not isinstance(interaction.user, discord.Member):
        raise NotInGuildError
    return interaction.user


def ensure_guild(interaction: discord.Interaction) -> discord.Guild:
    if interaction.guild is None:
        raise NotInGuildError
    return interaction.guild


async def try_send(channel: discord.TextChannel, content: str) -> bool:
    try:
        await channel.send(content)
    except discord.HTTPException:
        log.exception(
            "Failed to send message to %s in guild %s",
            channel,
            channel.guild,
        )
        return False
    return True


class MeatballDay(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

        self.config = Config.get_conf(
            self,
            identifier=16620991240612872080,
            force_registration=True,
        )

        self.config.register_guild(
            channel=None,
            role=None,
            custom_members={},
        )

        self.config.register_member(
            month=None,
            day=None,
        )

        self.task: asyncio.Task[None] | None = None
        self.next_check: pendulum.DateTime | None = None

    def _set_next_check(self) -> None:
        self.next_check = pendulum.tomorrow().at(
            hour=CHECK_TIME.hour,
            minute=CHECK_TIME.minute,
        )

    async def cog_load(self) -> None:
        self._set_next_check()
        self.task = asyncio.create_task(self._check_meatball_day())

    async def cog_unload(self) -> None:
        if self.task is not None:
            self.task.cancel()
            self.task = None
            self.next_check = None

    @app_commands.command(name="meatball-get")
    @app_commands.guild_only()
    async def meatball_get(self, interaction: discord.Interaction) -> None:
        member = ensure_member(interaction)
        month = await self.config.member(member).month()
        day = await self.config.member(member).day()

        if month is None or day is None:
            await interaction.response.send_message(
                "You have not set your Meatball Day yet. "
                "Please use `/meatball-set` to set it.",
                ephemeral=True,
            )
        else:
            await interaction.response.send_message(
                f"Your Meatball Day is {format_date(month, day)}. :calendar:",
                ephemeral=True,
            )

    @app_commands.command(name="meatball-set")
    @app_commands.guild_only()
    async def meatball_set(self, interaction: discord.Interaction) -> None:
        async def callback(
            month: int,
            day: int,
            *,
            interaction: discord.Interaction,
        ) -> None:
            member = ensure_member(interaction)
            await self.config.member(member).month.set(month)
            await self.config.member(member).day.set(day)
            await interaction.response.send_message(
                f"I have set your Meatball Day to {format_date(month, day)}! "
                ":calendar:",
                ephemeral=True,
            )

        await interaction.response.send_modal(MeatballSetModal(callback))

    @app_commands.command(name="meatball-forget")
    @app_commands.guild_only()
    async def meatball_forget(self, interaction: discord.Interaction) -> None:
        member = ensure_member(interaction)
        await self.config.member(member).clear()
        await interaction.response.send_message(
            "Your Meatball Day has been lost, like tears in rain. :magic_wand:",
            ephemeral=True,
        )

    @app_commands.command(name="meatball-next")
    @app_commands.checks.cooldown(rate=1, per=3600)
    @app_commands.guild_only()
    async def meatball_next(self, interaction: discord.Interaction) -> None:
        guild = ensure_guild(interaction)
        all_members = await self.config.all_members(guild)
        custom_members = await self.config.guild(guild).custom_members()

        candidates: list[tuple[str, dict[str, Any]]] = [
            (member.mention, config)
            for member_id, config in all_members.items()
            if (member := guild.get_member(member_id))
        ]
        candidates.extend(
            (resolve_display(guild, name), config)
            for name, config in custom_members.items()
        )

        today = pendulum.today().date()
        upcoming = [
            (date, display)
            for display, config in candidates
            if (
                date := next_occurrence(
                    config.get("month"),
                    config.get("day"),
                    after=today,
                )
            )
        ]

        if not upcoming:
            await interaction.response.send_message(
                "Nobody has set their Meatball Day yet. "
                "You could be the first! Use `/meatball-set` to get started.",
                ephemeral=True,
            )
            return

        date, display = min(upcoming, key=lambda pair: pair[0])
        await interaction.response.send_message(
            f"Next Meatball Day is for {display} "
            f"on {date.to_formatted_date_string()}! :eyes:",
        )

    @app_commands.command(name="meatball-role")
    @app_commands.describe(role="The role to assign on Meatball Day")
    @app_commands.default_permissions(administrator=True)
    @app_commands.guild_only()
    async def meatball_role(
        self,
        interaction: discord.Interaction,
        role: discord.Role,
    ) -> None:
        guild = ensure_guild(interaction)
        await self.config.guild(guild).role.set(role.id)
        await interaction.response.send_message(
            f"I have set the Meatball Day role to {role.mention}.",
        )

    @app_commands.command(name="meatball-channel")
    @app_commands.describe(channel="The channel to post in on Meatball Day")
    @app_commands.default_permissions(administrator=True)
    @app_commands.guild_only()
    async def meatball_channel(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel,
    ) -> None:
        guild = ensure_guild(interaction)
        await self.config.guild(guild).channel.set(channel.id)
        await interaction.response.send_message(
            f"I have set the Meatball Day channel to {channel.mention}.",
        )

    @app_commands.command(name="meatball-recheck")
    @app_commands.default_permissions(administrator=True)
    async def meatball_recheck(self, interaction: discord.Interaction) -> None:
        await self._update_meatball_roles()
        await interaction.response.send_message(
            "I have rechecked all members for Meatball Day.",
        )

    @app_commands.command(name="meatball-set-member")
    @app_commands.describe(
        member="The member (mention/ID) or arbitrary name to set the Meatball Day for",
    )
    @app_commands.default_permissions(administrator=True)
    @app_commands.guild_only()
    async def meatball_set_member(
        self,
        interaction: discord.Interaction,
        member: str,
    ) -> None:
        guild = ensure_guild(interaction)

        # we find a member only from a mention or an ID. a custom name can be the same
        # as the name of a real member. if we matched names, we would change the day of
        # that member.
        member_id = parse_member_id(member)
        resolved = guild.get_member(member_id) if member_id is not None else None
        key = str(member_id) if member_id is not None else member.strip()

        async def callback(
            month: int,
            day: int,
            *,
            interaction: discord.Interaction,
        ) -> None:
            if resolved is not None:
                await self._set_member_day(resolved, month=month, day=day)
                display = resolved.mention
            else:
                await self._set_custom_day(guild, key, month=month, day=day)
                display = resolve_display(guild, key)

            await interaction.response.send_message(
                f"I have set {display}'s Meatball Day to {format_date(month, day)}.",
            )

        await interaction.response.send_modal(MeatballSetModal(callback))

    async def _set_member_day(
        self,
        member: discord.Member,
        *,
        month: int,
        day: int,
    ) -> None:
        await self.config.member(member).month.set(month)
        await self.config.member(member).day.set(day)

        # remove the custom entries for this member. this prevents a second
        # announcement.
        async with self.config.guild(member.guild).custom_members() as custom:
            for name in [n for n in custom if parse_member_id(n) == member.id]:
                del custom[name]

    async def _set_custom_day(
        self,
        guild: discord.Guild,
        name: str,
        *,
        month: int,
        day: int,
    ) -> None:
        async with self.config.guild(guild).custom_members() as custom:
            existing = custom.get(name, {})
            # if the date did not change, keep the announced flag.
            if (existing.get("month"), existing.get("day")) != (month, day):
                custom[name] = {"month": month, "day": day}

    async def _check_meatball_day(self) -> None:
        if not self.bot.is_ready():
            log.debug("Waiting for bot to be ready")
            await self.bot.wait_until_ready()

        log.debug("Bot is ready, entering check loop")
        while True:
            if self.next_check is None:
                msg = "next_check is None"
                raise RuntimeError(msg)

            until_check = min(self.next_check - pendulum.now(), MAX_SLEEP)
            if until_check.in_seconds() > 0:
                log.info(
                    "Next check is at %s; sleeping for %s",
                    self.next_check,
                    until_check.in_words(),
                )
                await asyncio.sleep(until_check.in_seconds())
            else:
                log.info("Check time has elapsed, checking for meatball days now")

            # if a check fails, the loop continues. the next check tries again.
            try:
                await self._update_meatball_roles()
            except Exception:
                log.exception("Meatball Day check failed")

            self._set_next_check()
            await asyncio.sleep(1)

    async def _update_meatball_roles(self) -> None:
        all_members = await self.config.all_members()
        all_guilds = await self.config.all_guilds()
        today = pendulum.today().date()

        for guild_id in all_members.keys() | all_guilds.keys():
            guild = self.bot.get_guild(guild_id)
            if guild is None:
                await self._forget_guild(guild_id)
                continue

            if targets := await self._get_targets(guild):
                channel, role = targets
                await self._update_members(
                    guild,
                    all_members.get(guild_id, {}),
                    channel=channel,
                    role=role,
                    today=today,
                )
                await self._announce_custom_members(guild, channel=channel, today=today)

    async def _forget_guild(self, guild_id: int) -> None:
        log.warning("Guild %s no longer exists, removing from config.", guild_id)
        await self.config.guild_from_id(guild_id).clear()
        # the bot cannot get the guild now. red reads only the guild ID, so a
        # discord.Object is enough.
        await self.config.clear_all_members(
            cast("discord.Guild", discord.Object(id=guild_id)),
        )

    async def _get_targets(
        self,
        guild: discord.Guild,
    ) -> tuple[discord.TextChannel, discord.Role] | None:
        channel_id = await self.config.guild(guild).channel()
        channel = guild.get_channel(channel_id) if channel_id is not None else None
        if not isinstance(channel, discord.TextChannel):
            log.warning(
                "Channel %s in guild %s is missing or not a text channel, skipping.",
                channel_id,
                guild,
            )
            return None

        role_id = await self.config.guild(guild).role()
        role = guild.get_role(role_id) if role_id is not None else None
        if role is None:
            log.warning("Role %s does not exist in guild %s, skipping.", role_id, guild)
            return None

        return channel, role

    async def _update_members(
        self,
        guild: discord.Guild,
        meatball_days: dict[int, dict[str, Any]],
        *,
        channel: discord.TextChannel,
        role: discord.Role,
        today: pendulum.Date,
    ) -> None:
        for member_id, meatball_day in meatball_days.items():
            member = guild.get_member(member_id)
            if member is None:
                log.warning(
                    "Member %s no longer exists in guild %s, removing from config.",
                    member_id,
                    guild,
                )
                await self.config.member_from_ids(guild.id, member_id).clear()
                continue

            is_meatball_day = is_today(meatball_day, today)
            try:
                if is_meatball_day and role not in member.roles:
                    await member.add_roles(role)
                    log.info("Added Meatball Day role to %s in guild %s", member, guild)
                    await try_send(
                        channel,
                        f"It's {member.mention}'s Meatball Day! :partying_face::tada:",
                    )
                elif not is_meatball_day and role in member.roles:
                    await member.remove_roles(role)
                    log.info(
                        "Removed Meatball Day role from %s in guild %s",
                        member,
                        guild,
                    )
            except discord.HTTPException:
                log.exception(
                    "Failed to update Meatball Day role for %s in guild %s",
                    member,
                    guild,
                )

    async def _announce_custom_members(
        self,
        guild: discord.Guild,
        *,
        channel: discord.TextChannel,
        today: pendulum.Date,
    ) -> None:
        async with self.config.guild(guild).custom_members() as custom_members:
            for name, meatball_day in custom_members.items():
                is_meatball_day = is_today(meatball_day, today)
                if is_meatball_day and not meatball_day.get("announced"):
                    display = resolve_display(guild, name)
                    # set the announced flag only after try_send succeeds.
                    meatball_day["announced"] = await try_send(
                        channel,
                        f"It's {display}'s Meatball Day! :partying_face::tada:",
                    )
                elif not is_meatball_day and meatball_day.get("announced"):
                    meatball_day["announced"] = False
