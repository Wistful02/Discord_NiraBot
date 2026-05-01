from discord.ext import commands


class Fun(commands.Cog, name="fun"):
    def __init__(self, bot) -> None:
        self.bot = bot

    # Generated commands now live in cogs/generated/*.py
    # This file is intentionally kept as a lightweight placeholder.


async def setup(bot) -> None:
    await bot.add_cog(Fun(bot))
