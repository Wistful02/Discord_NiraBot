import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from discord.ext import commands

from cogs.controls import Controls, extract_code_output, parse_generation_output
from cogs.music import Music, Track


class TrackTests(unittest.TestCase):
    def test_duration_text_for_live_track(self) -> None:
        track = Track(
            title="live",
            webpage_url="https://example.com",
            stream_url="https://stream.example.com",
            requester_id=1,
            duration=None,
        )
        self.assertEqual(track.duration_text, "live")

    def test_duration_text_for_hour_minute_second(self) -> None:
        track = Track(
            title="long mix",
            webpage_url="https://example.com",
            stream_url="https://stream.example.com",
            requester_id=1,
            duration=3665,
        )
        self.assertEqual(track.duration_text, "1:01:05")


class MusicQueryParsingTests(unittest.TestCase):
    def test_parse_queries_splits_on_commas_and_newlines(self) -> None:
        parsed = Music.parse_queries("song one, song two\nsong three")
        self.assertEqual(parsed, ["song one", "song two", "song three"])

    def test_parse_queries_strips_whitespace_and_skips_empty_parts(self) -> None:
        parsed = Music.parse_queries("  song one  , ,\n  song two \n")
        self.assertEqual(parsed, ["song one", "song two"])


class ControlHelpersTests(unittest.TestCase):
    def test_extract_code_output_handles_fenced_python_block(self) -> None:
        output = "```python\nprint('hi')\n```"
        self.assertEqual(extract_code_output(output), "print('hi')\n")

    def test_extract_code_output_handles_plain_text(self) -> None:
        output = "print('hi')"
        self.assertEqual(extract_code_output(output), "print('hi')\n")

    def test_parse_generation_output_reads_json_payload(self) -> None:
        payload = (
            '{"module_filename": "roll.py", '
            '"module_code": "print(\\"hi\\")", '
            '"fun_requirements": "requests==2.0.0"}'
        )
        module_filename, module_code, fun_requirements = parse_generation_output(payload)
        self.assertEqual(module_filename, "roll.py")
        self.assertEqual(module_code, 'print("hi")\n')
        self.assertEqual(fun_requirements, "requests==2.0.0\n")

    def test_sanitize_module_filename_collapses_repeated_py_suffixes(self) -> None:
        controls = Controls(SimpleNamespace())
        self.assertEqual(controls.sanitize_module_filename("postmeme_py_py.py"), "postmeme.py")

    def test_extract_cog_names_from_module_reads_named_cogs(self) -> None:
        controls = Controls(SimpleNamespace())
        code = (
            'class GeneratedPostMeme(commands.Cog, name="generated_postmeme"):\n'
            "    pass\n"
        )
        self.assertEqual(controls.extract_cog_names_from_module(code), {"generated_postmeme"})


class MusicPlayCommandTests(unittest.IsolatedAsyncioTestCase):
    async def test_play_rejects_more_than_ten_tracks(self) -> None:
        fake_bot = SimpleNamespace(embed_color=0x9FC5E8, logger=SimpleNamespace(info=lambda *a, **k: None))
        music = Music(fake_bot)
        music.ensure_voice = AsyncMock()
        context = SimpleNamespace(guild=SimpleNamespace(id=123), interaction=None)
        query = ",".join(f"song {index}" for index in range(11))

        with self.assertRaises(commands.CommandError) as error:
            await music.play.callback(music, context, query=query)

        self.assertIn("up to 10 songs", str(error.exception))


if __name__ == "__main__":
    unittest.main()
