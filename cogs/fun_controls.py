import discord
from discord.ext import commands
from discord.ext.commands import Context


class FunControls(commands.Cog, name="fun_controls"):
    def __init__(self, bot) -> None:
        self.bot = bot

    @commands.hybrid_command(
        name="funhelp",
        description="Show commands currently available in the fun cogs.",
    )
    async def funhelp(self, context: Context) -> None:
        prefix = getattr(self.bot, "bot_prefix", "!") or "!"
        lines = []

        cogs_to_show = [
            cog for name, cog in self.bot.cogs.items()
            if name == "fun_controls" or name.startswith("generated_")
        ]

        for cog in cogs_to_show:
            for command in cog.get_commands():
                if command.hidden:
                    continue

                signature = command.signature.strip()
                usage = f"/{command.name}"
                if signature:
                    usage = f"{usage} {signature}"

                prefix_usage = f"{prefix}{command.name}"
                if signature:
                    prefix_usage = f"{prefix_usage} {signature}"

                description = command.description or "No description provided."
                lines.append(f"`{usage}` or `{prefix_usage}` {description}")

        embed = discord.Embed(
            title="Fun Help",
            description="\n".join(lines) if lines else "No fun commands are available.",
            color=getattr(self.bot, "embed_color", 0x9FC5E8),
        )
        await context.send(embed=embed)

    @commands.hybrid_command(
        name="hello",
        description="Send a simple test reply.",
    )
    async def hello(self, context: Context) -> None:
        await context.send("Hello from Nira Bot.")


async def setup(bot) -> None:
    await bot.add_cog(FunControls(bot))
