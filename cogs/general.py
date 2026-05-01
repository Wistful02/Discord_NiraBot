import discord
from discord.ext import commands
from discord.ext.commands import Context


class General(commands.Cog, name="general"):
    def __init__(self, bot) -> None:
        self.bot = bot

    @commands.hybrid_command(
        name="help", description="Show built-in bot commands."
    )
    async def help(self, context: Context) -> None:
        prefix = getattr(self.bot, "bot_prefix", "!") or "!"
        lines = []

        for cog_name, cog in self.bot.cogs.items():
            if cog_name.lower() in {"fun", "fun_controls"} or cog_name.startswith("generated_"):
                continue

            for command in cog.get_commands():
                if command.hidden:
                    continue

                signature = command.signature.strip()
                usage = f"{prefix}{command.name}"
                if signature:
                    usage = f"{usage} {signature}"

                description = command.description or "No description provided."
                lines.append(f"`{usage}` {description}")

        embed = discord.Embed(
            title="Nira Bot Help",
            description="\n".join(lines) if lines else "No built-in commands are available.",
            color=getattr(self.bot, "embed_color", 0x9FC5E8),
        )
        await context.send(embed=embed)


async def setup(bot) -> None:
    await bot.add_cog(General(bot))
