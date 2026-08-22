#!/usr/bin/env python3
"""Tests for save-tabs.py"""

import json
import os
import tempfile
import unittest
from importlib.util import spec_from_file_location, module_from_spec
from pathlib import Path

_spec = spec_from_file_location(
    "save_tabs", os.path.join(os.path.dirname(__file__), "..", "src", "save-tabs.py")
)
assert _spec and _spec.loader
save_tabs = module_from_spec(_spec)
_spec.loader.exec_module(save_tabs)


UUID_A = "abc12345-1234-1234-1234-123456789abc"
UUID_B = "def67890-5678-5678-5678-567890123def"


def window(cwd, procs):
    return {"cwd": cwd, "foreground_processes": [{"cmdline": c, "pid": None} for c in procs]}


SAMPLE_KITTY_STATE = [
    {
        "tabs": [
            {
                "title": "|MAINLINE|",
                "layout": "fat",
                "windows": [
                    window("/home/user", [
                        [
                            "/usr/bin/bash",
                            "-lc",
                            f"sleep 2 && /home/user/.local/bin/claude "
                            f"--resume {UUID_A} "
                            f"--dangerously-skip-permissions; exec bash",
                        ],
                    ]),
                ],
            },
            {
                "title": "SPLITS",
                "layout": "splits",
                "windows": [
                    window("/projects/goat-arena", [
                        ["/home/user/.local/bin/claude", "--resume", UUID_B, "--effort", "max"],
                    ]),
                    window("/tmp", [["/bin/bash"]]),
                ],
            },
            {
                "title": "SHELL",
                "windows": [window("/home/user", [["/bin/bash"]])],
            },
        ]
    }
]


class TestClassify(unittest.TestCase):
    def test_direct(self):
        self.assertEqual(save_tabs.classify(["/home/u/.local/bin/claude", "--resume", "x"]), "direct")
        self.assertEqual(save_tabs.classify(["claude"]), "direct")

    def test_claude_x(self):
        self.assertEqual(
            save_tabs.classify(["/usr/bin/bun", "/home/u/dev/cli.js", "--resume", "x"]),
            "claude-x",
        )

    def test_wrapper(self):
        self.assertEqual(
            save_tabs.classify(["bash", "-lc", f"sleep 2 && claude --resume {UUID_A}; exec bash"]),
            "wrapper",
        )

    def test_plain_bash(self):
        self.assertEqual(save_tabs.classify(["/bin/bash", "-lc", "ls"]), "")

    def test_mcp_server_ignored(self):
        self.assertEqual(save_tabs.classify(["node", "/usr/bin/mcp-vnc"]), "")

    def test_empty(self):
        self.assertEqual(save_tabs.classify([]), "")


class TestParseClaudeArgs(unittest.TestCase):
    def test_direct_preserves_extra_args(self):
        resume, extra = save_tabs.parse_claude_args(
            ["/u/claude", "--resume", UUID_A, "--plugin-dir", "/x", "--verbose", "--effort", "max"],
            "direct",
        )
        self.assertEqual(resume, UUID_A)
        self.assertEqual(extra, ["--plugin-dir", "/x"])

    def test_claude_x_skips_bun_and_script(self):
        resume, extra = save_tabs.parse_claude_args(
            ["/usr/bin/bun", "/app/cli.js", "--resume", UUID_B], "claude-x"
        )
        self.assertEqual(resume, UUID_B)
        self.assertEqual(extra, [])

    def test_wrapper(self):
        resume, extra = save_tabs.parse_claude_args(
            ["bash", "-lc", f"sleep 2 && claude --resume {UUID_A}; exec bash"], "wrapper"
        )
        self.assertEqual(resume, UUID_A)
        self.assertEqual(extra, [])

    def test_unknown_flavor(self):
        self.assertEqual(save_tabs.parse_claude_args(["whatever"], ""), (None, []))


class TestLookupActiveSession(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = save_tabs.SESSIONS_DIR
        save_tabs.SESSIONS_DIR = Path(self.tmp.name)

    def tearDown(self):
        save_tabs.SESSIONS_DIR = self.old
        self.tmp.cleanup()

    def test_pid_map_lookup(self):
        (save_tabs.SESSIONS_DIR / "123.json").write_text(json.dumps({"sessionId": UUID_A}))
        self.assertEqual(save_tabs.lookup_active_session(123), UUID_A)

    def test_missing_pid(self):
        self.assertIsNone(save_tabs.lookup_active_session(99999))

    def test_invalid_uuid_rejected(self):
        (save_tabs.SESSIONS_DIR / "124.json").write_text(json.dumps({"sessionId": "not-a-uuid"}))
        self.assertIsNone(save_tabs.lookup_active_session(124))

    def test_corrupt_json(self):
        (save_tabs.SESSIONS_DIR / "125.json").write_text("{oops")
        self.assertIsNone(save_tabs.lookup_active_session(125))


class TestResolveWindow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = save_tabs.SESSIONS_DIR
        save_tabs.SESSIONS_DIR = Path(self.tmp.name)

    def tearDown(self):
        save_tabs.SESSIONS_DIR = self.old
        self.tmp.cleanup()

    def test_falls_back_to_pid_map(self):
        pid = 4242
        (save_tabs.SESSIONS_DIR / f"{pid}.json").write_text(json.dumps({"sessionId": UUID_A}))
        w = {"cwd": "/x", "foreground_processes": [
            {"pid": pid, "cmdline": ["/u/claude", "--plugin-dir", "/p"]}
        ]}
        info = save_tabs.resolve_window(w)
        self.assertIsNotNone(info)
        self.assertEqual(info["resume"], UUID_A)
        self.assertEqual(info["extra"], ["--plugin-dir", "/p"])

    def test_resume_in_cmdline_wins(self):
        w = {"cwd": "/x", "foreground_processes": [
            {"pid": 1, "cmdline": ["/u/claude", "--resume", UUID_B]}
        ]}
        self.assertEqual(save_tabs.resolve_window(w)["resume"], UUID_B)

    def test_prefers_direct_over_wrapper(self):
        w = {"cwd": "/x", "foreground_processes": [
            {"pid": 1, "cmdline": ["bash", "-lc", f"claude --resume {UUID_A}"]},
            {"pid": 2, "cmdline": ["/u/claude", "--resume", UUID_B]},
        ]}
        self.assertEqual(save_tabs.resolve_window(w)["resume"], UUID_B)

    def test_no_claude(self):
        w = {"cwd": "/x", "foreground_processes": [{"pid": 1, "cmdline": ["/bin/bash"]}]}
        self.assertIsNone(save_tabs.resolve_window(w))


class TestBuildLaunch(unittest.TestCase):
    def test_launch_line_contents(self):
        line = save_tabs.build_launch({"flavor": "direct", "resume": UUID_A, "extra": ["--plugin-dir", "/x"]})
        self.assertIn("launch bash -lc", line)
        self.assertIn(f"--resume {UUID_A}", line)
        self.assertIn("--plugin-dir /x", line)
        self.assertIn("--dangerously-skip-permissions", line)
        self.assertIn("sleep 2", line)
        self.assertIn("exec bash", line)

    def test_claude_x_uses_wrapper_when_configured(self):
        with tempfile.NamedTemporaryFile(suffix="-claude-x") as f:
            os.chmod(f.name, 0o755)
            old = save_tabs.CLAUDE_X_BIN
            save_tabs.CLAUDE_X_BIN = f.name
            try:
                line = save_tabs.build_launch({"flavor": "claude-x", "resume": UUID_A, "extra": []})
                self.assertIn(f.name, line)
            finally:
                save_tabs.CLAUDE_X_BIN = old

    def test_claude_x_falls_back_when_wrapper_missing(self):
        old = save_tabs.CLAUDE_X_BIN
        save_tabs.CLAUDE_X_BIN = "/nonexistent/claude-x"
        try:
            line = save_tabs.build_launch({"flavor": "claude-x", "resume": UUID_A, "extra": []})
            self.assertNotIn("/nonexistent", line)
            self.assertIn(save_tabs.CLAUDE_BIN, line)
        finally:
            save_tabs.CLAUDE_X_BIN = old


class TestSerialize(unittest.TestCase):
    def setUp(self):
        # Isolate from the live machine: no codex serializer, no global CLAUDE.md
        self.old_codex = save_tabs.CODEX_SERIALIZER_PATH
        save_tabs.CODEX_SERIALIZER_PATH = ""
        self.old_md = save_tabs.GLOBAL_CLAUDE_MD
        save_tabs.GLOBAL_CLAUDE_MD = Path("/nonexistent/CLAUDE.md")

    def tearDown(self):
        save_tabs.CODEX_SERIALIZER_PATH = self.old_codex
        save_tabs.GLOBAL_CLAUDE_MD = self.old_md

    def test_basic_output(self):
        config = save_tabs.serialize(SAMPLE_KITTY_STATE)
        self.assertIn("title '|MAINLINE|'", config)  # | is shell-quoted
        self.assertIn("title SPLITS", config)
        self.assertIn(UUID_A, config)
        self.assertIn(UUID_B, config)
        self.assertIn("launch bash --login", config)

    def test_layout_preserved(self):
        config = save_tabs.serialize(SAMPLE_KITTY_STATE)
        self.assertIn("layout fat", config)
        self.assertIn("layout splits", config)

    def test_first_tab_no_new_tab(self):
        config = save_tabs.serialize(SAMPLE_KITTY_STATE)
        first_content = [line for line in config.split("\n") if line.strip()][0]
        self.assertFalse(first_content.startswith("new_tab"))

    def test_subsequent_tabs_have_new_tab(self):
        config = save_tabs.serialize(SAMPLE_KITTY_STATE)
        self.assertIn("new_tab SPLITS", config)
        self.assertIn("new_tab SHELL", config)

    def test_multiple_windows_per_tab(self):
        config = save_tabs.serialize(SAMPLE_KITTY_STATE)
        # SPLITS tab: one claude window + one shell window
        tab_block = config.split("new_tab SPLITS")[1].split("new_tab")[0]
        self.assertEqual(tab_block.count("launch "), 2)
        self.assertIn("launch bash --login", tab_block)

    def test_window_cwd_change_emitted(self):
        config = save_tabs.serialize(SAMPLE_KITTY_STATE)
        self.assertIn("cd /projects/goat-arena", config)
        self.assertIn("cd /tmp", config)

    def test_multiline_title_sanitized(self):
        state = [{"tabs": [{"title": "two\nlines", "windows": [window("/h", [["/bin/bash"]])]}]}]
        config = save_tabs.serialize(state)
        self.assertIn("title 'two lines'", config)

    def test_empty_state(self):
        self.assertEqual(save_tabs.serialize([]).strip(), "")

    def test_no_windows(self):
        state = [{"tabs": [{"title": "empty", "windows": []}]}]
        self.assertEqual(save_tabs.serialize(state).strip(), "")

    def test_build_session_config_compat(self):
        config = save_tabs.build_session_config(SAMPLE_KITTY_STATE, claude_flags="--effort low")
        self.assertIn("--effort low", config)
        self.assertNotIn("--dangerously-skip-permissions", config)


class TestNormalizeAppendPrompt(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old_cache = save_tabs.APPEND_PROMPT_CACHE
        self.old_md = save_tabs.GLOBAL_CLAUDE_MD
        save_tabs.APPEND_PROMPT_CACHE = Path(self.tmp.name) / "prompts"
        save_tabs.GLOBAL_CLAUDE_MD = Path(self.tmp.name) / "CLAUDE.md"

    def tearDown(self):
        save_tabs.APPEND_PROMPT_CACHE = self.old_cache
        save_tabs.GLOBAL_CLAUDE_MD = self.old_md
        self.tmp.cleanup()

    def test_short_inline_kept(self):
        self.assertEqual(
            save_tabs.normalize_append_prompt("be nice"),
            ["--append-system-prompt", "be nice"],
        )

    def test_multiline_promoted_to_file(self):
        result = save_tabs.normalize_append_prompt("line1\nline2")
        self.assertEqual(result[0], "--append-system-prompt-file")
        self.assertTrue(Path(result[1]).is_file())
        self.assertEqual(Path(result[1]).read_text(), "line1\nline2")

    def test_global_claude_md_matched_directly(self):
        save_tabs.GLOBAL_CLAUDE_MD.write_text("global prompt")
        result = save_tabs.normalize_append_prompt("global prompt")
        self.assertEqual(result, ["--append-system-prompt-file", str(save_tabs.GLOBAL_CLAUDE_MD)])


class TestExtractSessionId(unittest.TestCase):
    def test_direct_claude_binary(self):
        fg = [{"cmdline": ["/home/user/.local/bin/claude", "--resume", UUID_A, "--verbose"]}]
        self.assertEqual(save_tabs.extract_session_id(fg), UUID_A)

    def test_bash_wrapper(self):
        fg = [{"cmdline": ["/usr/bin/bash", "-lc", f"claude --resume {UUID_A}; exec bash"]}]
        self.assertEqual(save_tabs.extract_session_id(fg), UUID_A)

    def test_no_claude(self):
        self.assertIsNone(save_tabs.extract_session_id([{"cmdline": ["/bin/bash"]}]))
        self.assertIsNone(save_tabs.extract_session_id([]))
        self.assertIsNone(save_tabs.extract_session_id([{"cmdline": []}]))


class TestFindKittySocket(unittest.TestCase):
    def test_returns_none_when_no_socket(self):
        self.assertIsNone(save_tabs.find_kitty_socket("nonexistent-pattern-xyz"))


if __name__ == "__main__":
    unittest.main()
