import json
import os
import re
import subprocess
import sys
from pathlib import Path

import discord
from openai import OpenAI
from discord.ext import commands
from discord.ext.commands import Context


def extract_code_output(output: str) -> str:
    stripped = output.strip()
    if stripped.startswith("```"):
        lines = stripped.splitlines()
        if lines:
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        return "\n".join(lines).strip() + "\n"
    return stripped + ("\n" if stripped and not stripped.endswith("\n") else "")


def parse_generation_output(output: str) -> tuple[str, str]:
    data = json.loads(extract_code_output(output))
    module_filename = data.get("module_filename")
    module_code = data.get("module_code")
    fun_requirements = data.get("fun_requirements", "")

    if not isinstance(module_filename, str) or not isinstance(module_code, str) or not isinstance(fun_requirements, str):
        raise ValueError(
            "Generated response must include string fields module_filename, module_code, and fun_requirements."
        )

    if module_code and not module_code.endswith("\n"):
        module_code += "\n"
    if fun_requirements and not fun_requirements.endswith("\n"):
        fun_requirements += "\n"

    return module_filename, module_code, fun_requirements


class Controls(commands.Cog, name="controls"):
    def __init__(self, bot) -> None:
        self.bot = bot
        self.openai_api_key = os.getenv("OPENAI_API_KEY")
        self.openai_model = os.getenv("OPENAI_CODE_MODEL", "gpt-5.2-codex")

    def build_embed(self, description: str) -> discord.Embed:
        return discord.Embed(
            description=description,
            color=getattr(self.bot, "embed_color", 0x9FC5E8),
        )

    async def ensure_feature_access(self, context: Context) -> None:
        if await self.bot.is_owner(context.author):
            return

        if context.guild is None:
            raise commands.CommandError("This command can only be used in a server.")

        if any(role.name == "MOD ACCESS" for role in context.author.roles):
            return

        raise commands.CommandError(
            "You need to be the bot owner or have the `MOD ACCESS` role to use this command."
        )

    def get_generated_dir(self) -> Path:
        return Path(self.bot.project_root) / "cogs" / "generated"

    def get_fun_requirements_path(self) -> Path:
        return Path(self.bot.project_root) / "fun_requirements.txt"

    def get_generated_command_names(self) -> set[str]:
        names: set[str] = set()
        for cog_name, cog in self.bot.cogs.items():
            if cog_name.startswith("generated_"):
                names.update(command.name for command in cog.get_commands())
        return names

    def get_generated_modules(self) -> dict[str, str]:
        generated_dir = self.get_generated_dir()
        generated_dir.mkdir(parents=True, exist_ok=True)
        return {
            path.name: path.read_text(encoding="utf-8")
            for path in sorted(generated_dir.glob("*.py"))
            if path.name != "__init__.py"
        }

    def normalize_generated_stem(self, filename: str) -> str:
        base = filename.lower().strip()
        while base.endswith(".py"):
            base = base[:-3]
        safe = "".join(char if char.isalnum() or char == "_" else "_" for char in base)
        safe = re.sub(r"_+", "_", safe).strip("_")
        safe = re.sub(r"(?:_py)+$", "", safe)
        return safe or "generated_command"

    def sanitize_module_filename(self, filename: str) -> str:
        return f"{self.normalize_generated_stem(filename)}.py"

    def extract_command_names_from_module(self, code: str) -> set[str]:
        patterns = [
            r'@commands\.hybrid_command\(\s*name\s*=\s*"([^"]+)"',
            r"@commands\.hybrid_command\(\s*name\s*=\s*'([^']+)'",
            r'@commands\.command\(\s*name\s*=\s*"([^"]+)"',
            r"@commands\.command\(\s*name\s*=\s*'([^']+)'",
            r'@app_commands\.command\(\s*name\s*=\s*"([^"]+)"',
            r"@app_commands\.command\(\s*name\s*=\s*'([^']+)'",
        ]
        names: set[str] = set()
        for pattern in patterns:
            names.update(re.findall(pattern, code))
        return names

    def extract_cog_names_from_module(self, code: str) -> set[str]:
        patterns = [
            r'class\s+\w+\(commands\.Cog,\s*name\s*=\s*"([^"]+)"',
            r"class\s+\w+\(commands\.Cog,\s*name\s*=\s*'([^']+)'",
        ]
        names: set[str] = set()
        for pattern in patterns:
            names.update(re.findall(pattern, code))
        return names

    def get_openai_client(self) -> OpenAI:
        if not self.openai_api_key:
            raise commands.CommandError("OPENAI_API_KEY is not set in the environment.")
        return OpenAI(api_key=self.openai_api_key)

    def generate_fun_code(
        self,
        prompt: str,
        current_modules: dict[str, str],
        current_requirements: str,
    ) -> tuple[str, str, str]:
        client = self.get_openai_client()
        modules_text = "\n\n".join(
            f"File: {name}\n```python\n{code}\n```"
            for name, code in current_modules.items()
        ) or "No generated command files currently exist."
        response = client.responses.create(
            model=self.openai_model,
            input=[
                {
                    "role": "system",
                    "content": (
                        "You are editing generated command modules for a Discord bot under cogs/generated/. "
                        "Return a JSON object with exactly three string keys: module_filename, module_code, and fun_requirements. "
                        "module_filename must be the target Python filename inside cogs/generated/, like cool_command.py. "
                        "module_code must be the full updated contents of exactly one generated module file. "
                        "fun_requirements must be the full updated contents of fun_requirements.txt. "
                        "Do not return or modify any other file. "
                        "Protected commands like hello and funhelp live in cogs/fun_controls.py and must stay there. "
                        "Keep at most 5 generated command files in cogs/generated/. "
                        "If a new file would exceed 5 generated files, the oldest generated file will be deleted by the application. "
                        "Use slash-friendly Discord commands only, preferably @commands.hybrid_command "
                        "or app_commands when appropriate. "
                        "Do not create prefix-only commands with @commands.command unless explicitly requested. "
                        "Only add third-party packages to fun_requirements.txt when they are truly needed. "
                        "Keep fun_requirements.txt minimal, one package specifier per line, with no comments. "
                        "Do not include packages that are already in the main requirements unless necessary. "
                        "Each generated module must be self-contained and define its own Cog with a unique name. "
                        "Each generated module must end with an async setup(bot) function that adds the cog. "
                        "Do not add subprocess calls, shell execution, environment variable access, "
                        "network requests, or file writes."
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        f"Feature request:\n{prompt}\n\n"
                        f"Current generated command files (oldest to newest by filename listing only if no timestamps are provided):\n{modules_text}"
                        f"\nCurrent fun_requirements.txt:\n```text\n{current_requirements}\n```"
                    ),
                },
            ],
        )
        return parse_generation_output(response.output_text)

    def install_fun_requirements(self) -> subprocess.CompletedProcess[str]:
        requirements_path = self.get_fun_requirements_path()
        return subprocess.run(
            [sys.executable, "-m", "pip", "install", "-r", str(requirements_path)],
            capture_output=True,
            text=True,
            cwd=str(self.bot.project_root),
        )

    def run_project_tests(self) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"],
            capture_output=True,
            text=True,
            cwd=str(self.bot.project_root),
        )

    @commands.hybrid_command(
        name="disconnect",
        description="Shut down the bot.",
    )
    @commands.is_owner()
    async def disconnect_bot(self, context: Context) -> None:
        await context.send(embed=self.build_embed("Shutting down Nira Bot."))
        await self.bot.close()

    @commands.hybrid_command(
        name="restart",
        description="Restart Nira Bot and apply the latest local code.",
    )
    @commands.is_owner()
    async def restart_bot(self, context: Context) -> None:
        await context.send(embed=self.build_embed("Restarting Nira Bot..."))
        self.bot.logger.info(
            "Restart requested by %s (%s)", context.author, context.author.id
        )
        subprocess.Popen(
            [sys.executable, *sys.argv],
            cwd=str(self.bot.project_root),
        )
        await self.bot.close()

    @commands.hybrid_command(
        name="request_feature",
        description="Generate a change for cogs/fun.py, test it, and reload on success.",
    )
    async def request_feature(self, context: Context, *, prompt: str) -> None:
        await self.ensure_feature_access(context)
        await context.defer()

        generated_dir = self.get_generated_dir()
        generated_dir.mkdir(parents=True, exist_ok=True)
        requirements_path = self.get_fun_requirements_path()
        current_modules = self.get_generated_modules()
        current_requirements = requirements_path.read_text(encoding="utf-8")
        previous_commands = self.get_generated_command_names()

        try:
            module_filename, new_code, new_requirements = self.generate_fun_code(
                prompt, current_modules, current_requirements
            )
        except Exception as error:
            raise commands.CommandError(f"Feature generation failed: {error}") from error

        safe_module_filename = self.sanitize_module_filename(module_filename)
        target_module_path = generated_dir / safe_module_filename
        previous_module_code = current_modules.get(safe_module_filename, "")
        new_command_names = self.extract_command_names_from_module(new_code)
        new_cog_names = self.extract_cog_names_from_module(new_code)
        new_normalized_stem = self.normalize_generated_stem(safe_module_filename)

        if previous_module_code.strip() == new_code.strip() and new_requirements.strip() == current_requirements.strip():
            await context.send(embed=self.build_embed("No code changes were generated."))
            return

        replaced_files: list[tuple[Path, str]] = []
        for existing_name, existing_code in current_modules.items():
            if existing_name == safe_module_filename:
                continue
            existing_normalized_stem = self.normalize_generated_stem(existing_name)
            existing_command_names = self.extract_command_names_from_module(existing_code)
            existing_cog_names = self.extract_cog_names_from_module(existing_code)
            same_feature = existing_normalized_stem == new_normalized_stem
            same_command = bool(new_command_names and existing_command_names & new_command_names)
            same_cog = bool(new_cog_names and existing_cog_names & new_cog_names)
            if same_feature or same_command or same_cog:
                existing_path = generated_dir / existing_name
                if existing_path.exists():
                    replaced_files.append((existing_path, existing_code))
                    existing_path.unlink()

        target_module_path.write_text(new_code, encoding="utf-8")
        requirements_path.write_text(new_requirements, encoding="utf-8")

        generated_files = sorted(
            (path for path in generated_dir.glob("*.py") if path.name != "__init__.py"),
            key=lambda path: path.stat().st_mtime,
        )
        removed_files: list[tuple[Path, str]] = []
        while len(generated_files) > 5:
            oldest = generated_files.pop(0)
            removed_files.append((oldest, oldest.read_text(encoding="utf-8")))
            oldest.unlink()

        install_result = self.install_fun_requirements()

        if install_result.returncode != 0:
            if previous_module_code:
                target_module_path.write_text(previous_module_code, encoding="utf-8")
            else:
                target_module_path.unlink(missing_ok=True)
            requirements_path.write_text(current_requirements, encoding="utf-8")
            for replaced_path, replaced_code in replaced_files:
                replaced_path.write_text(replaced_code, encoding="utf-8")
            for removed_path, removed_code in removed_files:
                removed_path.write_text(removed_code, encoding="utf-8")
            output = (install_result.stdout + "\n" + install_result.stderr).strip()
            summary = output[-1500:] if output else "Dependency installation failed with no output."
            await context.send(
                embed=self.build_embed(
                    "Generated dependency installation failed, so I rolled the files back.\n"
                    f"```text\n{summary}\n```"
                )
            )
            return

        test_result = self.run_project_tests()

        if test_result.returncode != 0:
            if previous_module_code:
                target_module_path.write_text(previous_module_code, encoding="utf-8")
            else:
                target_module_path.unlink(missing_ok=True)
            requirements_path.write_text(current_requirements, encoding="utf-8")
            for replaced_path, replaced_code in replaced_files:
                replaced_path.write_text(replaced_code, encoding="utf-8")
            for removed_path, removed_code in removed_files:
                removed_path.write_text(removed_code, encoding="utf-8")
            output = (test_result.stdout + "\n" + test_result.stderr).strip()
            summary = output[-1500:] if output else "Tests failed with no output."
            await context.send(
                embed=self.build_embed(
                    "Generated code failed tests, so I rolled it back.\n"
                    f"```text\n{summary}\n```"
                )
            )
            return

        generated_loader = self.bot.get_cog("generated_loader")
        if generated_loader is not None:
            await generated_loader.sync_generated_extensions()
        if context.guild is not None:
            self.bot.tree.clear_commands(guild=context.guild)
            self.bot.tree.copy_global_to(guild=context.guild)
            await self.bot.tree.sync(guild=context.guild)
        new_commands = sorted(self.get_generated_command_names() - previous_commands)
        command_summary = (
            "New command(s): " + ", ".join(f"`/{name}`" for name in new_commands)
            if new_commands
            else "No new command name was detected, but the generated command loader was refreshed."
        )
        requirements_summary = (
            "Updated `fun_requirements.txt` and installed its dependencies."
            if new_requirements.strip() != current_requirements.strip()
            else "No dependency changes were needed."
        )
        await context.send(
            embed=self.build_embed(
                f"Feature applied to `cogs/generated/{safe_module_filename}`, tests passed, generated commands were reloaded, "
                f"and slash commands were synchronized.\n{command_summary}\n{requirements_summary}"
            )
        )


async def setup(bot) -> None:
    await bot.add_cog(Controls(bot))
