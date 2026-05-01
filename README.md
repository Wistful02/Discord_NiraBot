# Nira Bot

Nira Bot is a Discord music bot with a small experimental command sandbox.

## What is in this repo

- Music playback commands in `cogs/music.py`
- Bot control commands in `cogs/controls.py`
- Protected fun commands in `cogs/fun_controls.py`
- AI-generated experimental commands in `cogs/generated/`

The generated-command system is intentionally isolated so experimental features only touch:

- `cogs/generated/`
- `fun_requirements.txt`

## Environment setup

Copy `.env.example` to `.env` and fill in your own values:

```env
TOKEN=YOUR_BOT_TOKEN_HERE
PREFIX=!
INVITE_LINK=https://discord.com/oauth2/authorize?client_id=YOUR_APPLICATION_ID_HERE&permissions=YOUR_PERMISSION_INTEGER&scope=bot%20applications.commands
APPLICATION_ID=YOUR_APPLICATION_ID_HERE
PUBLIC_KEY=YOUR_PUBLIC_KEY_HERE
FFMPEG_PATH=ffmpeg
OPENAI_API_KEY=YOUR_OPENAI_API_KEY_HERE
OPENAI_CODE_MODEL=gpt-5.2-codex
```

## Local run

Install dependencies:

```bash
python3 -m pip install -r requirements.txt
```

Start the bot:

```bash
python3 bot.py
```

Startup tests run automatically before the bot logs in.

## Docker

Build and run:

```bash
docker compose up --build -d
```

Follow logs:

```bash
docker compose logs -f
```

## Public repo checklist

- Never commit `.env`
- Rotate any Discord or OpenAI keys that were ever pasted into chat, logs, screenshots, or commit history
- Keep `discord.log`, `__pycache__/`, and local virtualenv folders out of Git
- If a secret was ever committed before cleanup, rewrite history before publishing

## Notes

- The bot uses FFmpeg for voice playback.
- Slash commands are synced per guild on startup.
- Generated commands are reloaded dynamically after `/request_feature`.
