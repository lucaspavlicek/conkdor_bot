import datetime
from zoneinfo import ZoneInfo
from pathlib import Path
import discord
from discord import app_commands
from discord.ext import commands
import re

import aiosqlite

db_path = Path(__file__).resolve().parents[2] / 'database.db'

def create_timestamp(t: int):
    now = datetime.datetime.now()
    local_dt = datetime.datetime(
        year=now.year,
        month=now.month,
        day=now.day,
        hour=t,
        minute=0,   
        tzinfo=ZoneInfo('America/New_York')
    )
    
    if local_dt.hour < now.hour:
        local_dt += datetime.timedelta(days=1)

    return f'<t:{int(local_dt.timestamp())}:t>'

time_choices = [
    app_commands.Choice(
        name=f'{hour}:00 Eastern time',
        value=str(hour)
    )
    for hour in range(24)
]

# Permissions the bot needs in a gather channel.
REQUIRED_PERMISSIONS = discord.Permissions(
    view_channel=True,
    send_messages=True,
    read_message_history=True,
    manage_messages=True,
)
PERMISSION_MESSAGE = (
    "I seem to be missing one or more needed permissions. In the channel settings, under permissions, check that I have: **View Channel**, **Send Messages**, "
    "**Read Message History**, and **Manage Messages**."
)

def permission_problem(interaction: discord.Interaction) -> str | None:
    """Return a user-facing message if the bot can't run gathers in this channel, else None."""
    if interaction.guild is None or interaction.guild.me is None:
        return "Gathers need to be set up in a server I'm a member of. Add me to this server first."

    if not interaction.app_permissions >= REQUIRED_PERMISSIONS:
        return PERMISSION_MESSAGE

    return None

def has_required_permissions(channel) -> bool:
    """Whether the bot has every permission it needs to reset this channel."""
    return channel.permissions_for(channel.guild.me) >= REQUIRED_PERMISSIONS

async def notify_channel(channel, text: str):
    """Post text in the channel if the bot is still allowed to; otherwise just log it."""
    perms = channel.permissions_for(channel.guild.me)
    if not (perms.view_channel and perms.send_messages):
        print(f"Can't send messages in channel {channel.id} to report: {text}")
        return
    try:
        await channel.send(text)
    except discord.HTTPException as exc:
        print(f"Failed to send notice to channel {channel.id}: {exc}")

async def record_reactions(bot: discord.Client, channel_id: int, limit: int = 1000):
    channel = bot.get_channel(channel_id)
    if channel is None:
        try:
            channel = await bot.fetch_channel(channel_id)
        except (discord.NotFound, discord.Forbidden):
            print(f"Could not access or find channel with ID: {channel_id}")
            return []

    if not hasattr(channel, "history"):
        print(f"Channel {channel_id} does not support message history.")
        return []

    est_date = datetime.datetime.now(tz=ZoneInfo('America/New_York')).date().isoformat()
    timestamp_regex = r'<t:(\d+):t>'

    try:

        async for message in channel.history(limit=limit):
            match = re.search(timestamp_regex, message.content)
            if not match:
                continue
            
            target_timestamp = match.group(1)

            for reaction in message.reactions:
                emoji_str = str(reaction.emoji)

                async for user in reaction.users():

                    async with aiosqlite.connect(db_path) as connection:
                        await connection.execute(
                            '''
                            INSERT INTO data (channel_id, emoji, timestamp, date, username, user_id, message_id)
                            VALUES (?, ?, ?, ?, ?, ?, ?)
                            ''',
                            (channel_id, emoji_str, target_timestamp, est_date, user.name, user.id, message.id),
                        )
                        await connection.commit()

    except discord.Forbidden:
        print(f"Missing permissions to read history in channel {channel_id}")
    except Exception as e:
        print(f"Error scanning reactions in channel {channel_id}: {e}")

async def reset_gathers(bot, channel_id) -> str | None:
    """Reset a gather channel. Returns None on success, or a user-facing error message."""
    async with aiosqlite.connect(db_path) as connection:
        async with connection.execute(
            '''
            SELECT * FROM gather_channels WHERE id = ?;
            ''',
            (channel_id,),
        ) as cursor:
            row = await cursor.fetchone()

    if row is None:
        print(f"Channel ID {channel_id} not found in database.")
        return "No gathers are set up for this channel. You can set them up using `/setup_gathers`."

    channel = bot.get_channel(channel_id)
    if channel is None:
        print(f"Channel ID {channel_id} not found in discord.")
        return "I couldn't find this channel."

    if not has_required_permissions(channel):
        print(f"Missing permissions to reset channel {channel_id}.")
        return PERMISSION_MESSAGE

    print(f"Resetting channel: {channel_id}")

    try:
        deleted = await channel.purge(limit=None, reason="Daily reset")
        print(f"Deleted {len(deleted)} messages")

        hours = list(range(row[3], row[4]+1)) if row[3] <= row[4] else list(range(row[3], 24)) + list(range(row[4]+1))
        gather_times = [create_timestamp(h) for h in hours]

        for timestamp in gather_times:
            await channel.send(timestamp)

        if row[5] is not None:
            await channel.send(row[5])

    except discord.Forbidden as exc:
        print(f"Missing permissions to reset channel {channel_id}: {exc}")
        return PERMISSION_MESSAGE
    except Exception as exc:
        print(f"Failed to purge or send messages in channel {channel_id}: {exc}")
        return f"The reset failed: {exc}"

    print("Gathers reset complete.")
    return None

def get_users_by_role(target: discord.Role | discord.Member | discord.User) -> list[discord.Member | discord.User]:
    if isinstance(target, discord.Role):
        return list(target.members)
    if isinstance(target, discord.Member):
        return [target]
    if isinstance(target, discord.User):
        return [target]
    return []
    
plot_color_palette = {
    'background_color': "#00000000",
    'axis_color': "#2B2B4B",
    'object_colors': ["#EB45A1", "#EB65A1", "#EB85A1"]
}