from pathlib import Path

from discord.ext import commands


class GeneratedLoader(commands.Cog, name="generated_loader"):
    GENERATED_PACKAGE = "cogs.generated"

    def __init__(self, bot) -> None:
        self.bot = bot
        self.generated_dir = Path(self.bot.project_root) / "cogs" / "generated"
        self.loaded_generated_extensions: set[str] = set()

    def discover_generated_extensions(self) -> list[str]:
        if not self.generated_dir.exists():
            return []
        return sorted(
            f"{self.GENERATED_PACKAGE}.{path.stem}"
            for path in self.generated_dir.glob("*.py")
            if path.stem != "__init__"
        )

    async def sync_generated_extensions(self) -> None:
        discovered = set(self.discover_generated_extensions())
        active_generated_extensions = {
            extension for extension in self.bot.extensions
            if extension.startswith(f"{self.GENERATED_PACKAGE}.")
        }

        for extension in sorted((self.loaded_generated_extensions | active_generated_extensions) - discovered):
            if extension in self.bot.extensions:
                await self.bot.unload_extension(extension)

        for extension in sorted(discovered):
            if extension in self.bot.extensions:
                await self.bot.reload_extension(extension)
            else:
                await self.bot.load_extension(extension)

        self.loaded_generated_extensions = discovered

    async def cog_load(self) -> None:
        await self.sync_generated_extensions()


async def setup(bot) -> None:
    await bot.add_cog(GeneratedLoader(bot))
