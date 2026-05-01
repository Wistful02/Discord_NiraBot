import asyncio
import os
import re
from collections import deque
from dataclasses import dataclass
from typing import Deque

import discord
from discord import app_commands
from discord.ext import commands
from discord.ext.commands import Context
from yt_dlp import YoutubeDL


YTDL_FORMAT_OPTIONS = {
    "format": "bestaudio/best",
    "noplaylist": True,
    "quiet": True,
    "no_warnings": True,
    "default_search": "ytsearch",
    "source_address": "0.0.0.0",
}

FFMPEG_OPTIONS = {
    "before_options": "-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5",
    "options": "-vn",
}

ytdl = YoutubeDL(YTDL_FORMAT_OPTIONS)


@dataclass(slots=True)
class Track:
    title: str
    webpage_url: str
    stream_url: str
    requester_id: int
    duration: int | None = None

    @property
    def duration_text(self) -> str:
        if not self.duration:
            return "live"

        minutes, seconds = divmod(self.duration, 60)
        hours, minutes = divmod(minutes, 60)
        if hours:
            return f"{hours}:{minutes:02}:{seconds:02}"
        return f"{minutes}:{seconds:02}"


class GuildMusicState:
    def __init__(self) -> None:
        self.queue: Deque[Track] = deque()
        self.current: Track | None = None
        self.lock = asyncio.Lock()


class YTDLSource:
    @classmethod
    async def create_track(cls, query: str) -> Track:
        loop = asyncio.get_running_loop()
        data = await loop.run_in_executor(
            None, lambda: ytdl.extract_info(query, download=False)
        )

        if data is None:
            raise commands.CommandError("I couldn't find anything for that search.")

        if "entries" in data:
            entries = [entry for entry in data["entries"] if entry]
            if not entries:
                raise commands.CommandError("I couldn't find anything for that search.")
            data = entries[0]

        stream_url = data.get("url")
        webpage_url = data.get("webpage_url") or data.get("original_url") or query
        title = data.get("title") or "Unknown title"

        if not stream_url:
            raise commands.CommandError("I couldn't extract a playable audio stream.")

        return Track(
            title=title,
            webpage_url=webpage_url,
            stream_url=stream_url,
            requester_id=0,
            duration=data.get("duration"),
        )


class Music(commands.Cog, name="music"):
    MAX_TRACKS_PER_REQUEST = 10

    def __init__(self, bot) -> None:
        self.bot = bot
        self.guild_states: dict[int, GuildMusicState] = {}
        self.ffmpeg_path = os.getenv("FFMPEG_PATH", "ffmpeg")

    @staticmethod
    def parse_queries(query: str) -> list[str]:
        return [item.strip() for item in re.split(r"[\n,]+", query) if item.strip()]

    def get_state(self, guild_id: int) -> GuildMusicState:
        if guild_id not in self.guild_states:
            self.guild_states[guild_id] = GuildMusicState()
        return self.guild_states[guild_id]

    def build_embed(self, description: str, *, title: str | None = None) -> discord.Embed:
        return discord.Embed(
            title=title,
            description=description,
            color=getattr(self.bot, "embed_color", 0x9FC5E8),
        )

    async def disconnect_if_alone(self, guild: discord.Guild) -> None:
        voice_client = guild.voice_client
        if voice_client is None or voice_client.channel is None:
            return

        human_members = [member for member in voice_client.channel.members if not member.bot]
        if human_members:
            return

        state = self.get_state(guild.id)
        state.queue.clear()
        state.current = None

        if voice_client.is_playing() or voice_client.is_paused():
            voice_client.stop()

        await voice_client.disconnect()
        self.bot.logger.info(
            "Disconnected from voice in guild %s because no human users were left in the channel",
            guild.id,
        )

    async def cog_before_invoke(self, context: Context) -> None:
        if context.guild is None:
            raise commands.NoPrivateMessage("Music commands only work in servers.")

    async def ensure_voice(self, context: Context) -> discord.VoiceClient:
        if context.author.voice is None or context.author.voice.channel is None:
            raise commands.CommandError("Join a voice channel first.")

        voice_client = context.guild.voice_client
        author_channel = context.author.voice.channel

        if voice_client is None:
            return await author_channel.connect()

        if voice_client.channel != author_channel:
            await voice_client.move_to(author_channel)

        return voice_client

    async def start_next_track(
        self, guild: discord.Guild, text_channel: discord.abc.Messageable | None
    ) -> None:
        state = self.get_state(guild.id)
        voice_client = guild.voice_client

        async with state.lock:
            if voice_client is None or voice_client.is_playing() or voice_client.is_paused():
                return

            if not state.queue:
                state.current = None
                return

            track = state.queue.popleft()
            state.current = track

            source = discord.PCMVolumeTransformer(
                discord.FFmpegPCMAudio(
                    track.stream_url,
                    executable=self.ffmpeg_path,
                    **FFMPEG_OPTIONS,
                ),
                volume=0.5,
            )

            def after_playback(error: Exception | None) -> None:
                if error:
                    self.bot.logger.error("Playback error in guild %s: %s", guild.id, error)
                self.bot.loop.call_soon_threadsafe(
                    asyncio.create_task,
                    self.start_next_track(guild, text_channel),
                )

            voice_client.play(source, after=after_playback)

        if text_channel is not None:
            await text_channel.send(
                embed=self.build_embed(
                    f"Now playing [{track.title}]({track.webpage_url}) "
                    f"(`{track.duration_text}`)"
                )
            )

    @commands.hybrid_command(name="join", description="Join your current voice channel.")
    async def join(self, context: Context) -> None:
        voice_client = await self.ensure_voice(context)
        await context.send(
            embed=self.build_embed(f"Connected to {voice_client.channel.mention}.")
        )

    @commands.hybrid_command(
        name="play",
        description="Play up to 10 tracks from YouTube links or search terms.",
    )
    @app_commands.describe(
        query="One or more YouTube URLs or search terms, separated by commas or new lines."
    )
    async def play(self, context: Context, *, query: str) -> None:
        if context.interaction is not None and not context.interaction.response.is_done():
            await context.defer()

        voice_client = await self.ensure_voice(context)

        state = self.get_state(context.guild.id)
        queries = self.parse_queries(query)
        if not queries:
            raise commands.CommandError("Give me at least one song to play.")

        if len(queries) > self.MAX_TRACKS_PER_REQUEST:
            raise commands.CommandError(
                f"You can queue up to {self.MAX_TRACKS_PER_REQUEST} songs at once."
            )

        added_tracks: list[Track] = []
        failed_queries: list[str] = []

        for item in queries:
            try:
                track = await YTDLSource.create_track(item)
            except commands.CommandError:
                failed_queries.append(item)
                continue

            track.requester_id = context.author.id
            state.queue.append(track)
            added_tracks.append(track)

        if not added_tracks:
            raise commands.CommandError("I couldn't queue any of those songs.")

        lines = []
        if len(added_tracks) == 1:
            track = added_tracks[0]
            lines.append(
                f"Queued [{track.title}]({track.webpage_url}) "
                f"(`{track.duration_text}`)."
            )
        else:
            lines.append(f"Queued `{len(added_tracks)}` tracks.")
            for index, track in enumerate(added_tracks[:5], start=1):
                lines.append(
                    f"{index}. [{track.title}]({track.webpage_url}) "
                    f"(`{track.duration_text}`)"
                )
            if len(added_tracks) > 5:
                lines.append(f"...and {len(added_tracks) - 5} more.")

        if failed_queries:
            lines.append(f"Skipped `{len(failed_queries)}` invalid or unavailable entrie(s).")

        await context.send(embed=self.build_embed("\n".join(lines)))

        if not voice_client.is_playing() and not voice_client.is_paused():
            await self.start_next_track(context.guild, context.channel)

    @commands.hybrid_command(name="skip", description="Skip the current track.")
    async def skip(self, context: Context) -> None:
        voice_client = context.guild.voice_client
        if voice_client is None or not (voice_client.is_playing() or voice_client.is_paused()):
            raise commands.CommandError("Nothing is playing right now.")

        voice_client.stop()
        await context.send(embed=self.build_embed("Skipped the current track."))

    @commands.hybrid_command(name="pause", description="Pause the current track.")
    async def pause(self, context: Context) -> None:
        voice_client = context.guild.voice_client
        if voice_client is None or not voice_client.is_playing():
            raise commands.CommandError("Nothing is playing right now.")

        voice_client.pause()
        await context.send(embed=self.build_embed("Paused playback."))

    @commands.hybrid_command(name="resume", description="Resume the current track.")
    async def resume(self, context: Context) -> None:
        voice_client = context.guild.voice_client
        if voice_client is None or not voice_client.is_paused():
            raise commands.CommandError("Playback is not paused.")

        voice_client.resume()
        await context.send(embed=self.build_embed("Resumed playback."))

    @commands.hybrid_command(name="queue", description="Show the current music queue.")
    async def queue(self, context: Context) -> None:
        state = self.get_state(context.guild.id)

        if state.current is None and not state.queue:
            await context.send(embed=self.build_embed("The queue is empty right now."))
            return

        lines = []
        if state.current is not None:
            lines.append(
                f"Now: [{state.current.title}]({state.current.webpage_url}) "
                f"(`{state.current.duration_text}`)"
            )

        if state.queue:
            preview = list(state.queue)[:10]
            for index, track in enumerate(preview, start=1):
                lines.append(
                    f"{index}. [{track.title}]({track.webpage_url}) "
                    f"(`{track.duration_text}`)"
                )
            if len(state.queue) > len(preview):
                lines.append(f"...and {len(state.queue) - len(preview)} more tracks.")

        await context.send(embed=self.build_embed("\n".join(lines), title="Queue"))

    @commands.hybrid_command(
        name="nowplaying", description="Show the track currently being played."
    )
    async def nowplaying(self, context: Context) -> None:
        state = self.get_state(context.guild.id)
        if state.current is None:
            raise commands.CommandError("Nothing is playing right now.")

        await context.send(
            embed=self.build_embed(
                f"[{state.current.title}]({state.current.webpage_url}) "
                f"(`{state.current.duration_text}`)",
                title="Now Playing",
            )
        )

    @commands.hybrid_command(
        name="stop", description="Stop playback and clear the queued tracks."
    )
    async def stop(self, context: Context) -> None:
        voice_client = context.guild.voice_client
        state = self.get_state(context.guild.id)
        state.queue.clear()
        state.current = None

        if voice_client is not None and (voice_client.is_playing() or voice_client.is_paused()):
            voice_client.stop()

        await context.send(embed=self.build_embed("Stopped playback and cleared the queue."))

    @commands.hybrid_command(
        name="leave",
        description="Disconnect from voice and clear the queue.",
    )
    async def leave(self, context: Context) -> None:
        voice_client = context.guild.voice_client
        if voice_client is None:
            raise commands.CommandError("I'm not connected to a voice channel.")

        state = self.get_state(context.guild.id)
        state.queue.clear()
        state.current = None

        await voice_client.disconnect()
        await context.send(embed=self.build_embed("Disconnected from voice chat."))

    @commands.Cog.listener()
    async def on_voice_state_update(
        self,
        member: discord.Member,
        before: discord.VoiceState,
        after: discord.VoiceState,
    ) -> None:
        guild = member.guild
        voice_client = guild.voice_client
        if voice_client is None or voice_client.channel is None:
            return

        watched_channel = voice_client.channel
        if before.channel != watched_channel and after.channel != watched_channel:
            return

        await self.disconnect_if_alone(guild)



async def setup(bot) -> None:
    await bot.add_cog(Music(bot))
