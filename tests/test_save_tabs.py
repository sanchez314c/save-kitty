#!/usr/bin/env python3
"""Tests for save-tabs.py"""

import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from importlib.machinery import SourceFileLoader

save_tabs = SourceFileLoader("save_tabs", os.path.join(
    os.path.dirname(__file__), "..", "src", "save-tabs.py"
)).load_module()


SAMPLE_KITTY_STATE = [
    {
        "tabs": [
            {
                "title": "|MAINLINE|",
                "windows": [
                    {
                        "cwd": "/home/user",
                        "foreground_processes": [
                            {
                                "cmdline": [
                                    "/usr/bin/bash", "-lc",
                                    "sleep 2 && /home/user/.local/bin/claude "
                                    "--resume abc12345-1234-1234-1234-123456789abc "
                                    "--dangerously-skip-permissions; exec bash"
                                ]
                            },
                            {
                                "cmdline": [
                                    "/home/user/.local/bin/claude",
                                    "--resume", "abc12345-1234-1234-1234-123456789abc",
                                    "--dangerously-skip-permissions"
                                ]
                            }
                        ]
                    }
                ]
            },
            {
                "title": "GOAT",
                "windows": [
                    {
                        "cwd": "/projects/goat-arena",
                        "foreground_processes": [
                            {
                                "cmdline": [
                                    "/home/user/.local/bin/claude",
                                    "--resume", "def67890-5678-5678-5678-567890123def",
                                    "--effort", "max"
                                ]
                            }
                        ]
                    }
                ]
            },
            {
                "title": "SHELL",
                "windows": [
                    {
                        "cwd": "/home/user",
                        "foreground_processes": [
                            {"cmdline": ["/bin/bash"]}
                        ]
                    }
                ]
            }
        ]
    }
]


class TestExtractSessionId(unittest.TestCase):

    def test_direct_claude_binary(self):
        fg = [{"cmdline": ["/home/user/.local/bin/claude", "--resume", "abc-123-456", "--verbose"]}]
        self.assertEqual(save_tabs.extract_session_id(fg), "abc-123-456")

    def test_bash_wrapper(self):
        fg = [{"cmdline": [
            "/usr/bin/bash", "-lc",
            "sleep 2 && claude --resume abc12345-1234-1234-1234-123456789abc; exec bash"
        ]}]
        self.assertEqual(
            save_tabs.extract_session_id(fg),
            "abc12345-1234-1234-1234-123456789abc"
        )

    def test_no_claude(self):
        fg = [{"cmdline": ["/bin/bash"]}]
        self.assertIsNone(save_tabs.extract_session_id(fg))

    def test_mcp_server_ignored(self):
        fg = [
            {"cmdline": ["node", "/usr/bin/mcp-vnc"]},
            {"cmdline": [
                "/home/user/.local/bin/claude",
                "--resume", "real-session-id-here-1234567890ab"
            ]}
        ]
        self.assertEqual(
            save_tabs.extract_session_id(fg),
            "real-session-id-here-1234567890ab"
        )

    def test_empty_processes(self):
        self.assertIsNone(save_tabs.extract_session_id([]))

    def test_empty_cmdline(self):
        fg = [{"cmdline": []}]
        self.assertIsNone(save_tabs.extract_session_id(fg))


class TestBuildSessionConfig(unittest.TestCase):

    def test_basic_output(self):
        config = save_tabs.build_session_config(SAMPLE_KITTY_STATE)
        self.assertIn("title |MAINLINE|", config)
        self.assertIn("title GOAT", config)
        self.assertIn("title SHELL", config)
        self.assertIn("abc12345-1234-1234-1234-123456789abc", config)
        self.assertIn("def67890-5678-5678-5678-567890123def", config)
        self.assertIn("bash --login", config)

    def test_first_tab_no_new_tab(self):
        config = save_tabs.build_session_config(SAMPLE_KITTY_STATE)
        lines = config.split("\n")
        # First non-empty line should NOT be new_tab
        first_content = [l for l in lines if l.strip()][0]
        self.assertFalse(first_content.startswith("new_tab"))

    def test_subsequent_tabs_have_new_tab(self):
        config = save_tabs.build_session_config(SAMPLE_KITTY_STATE)
        self.assertIn("new_tab GOAT", config)
        self.assertIn("new_tab SHELL", config)

    def test_cwd_preserved(self):
        config = save_tabs.build_session_config(SAMPLE_KITTY_STATE)
        self.assertIn("cd /projects/goat-arena", config)

    def test_shell_tab_gets_bash_login(self):
        config = save_tabs.build_session_config(SAMPLE_KITTY_STATE)
        self.assertIn("launch bash --login", config)

    def test_claude_flags_included(self):
        config = save_tabs.build_session_config(
            SAMPLE_KITTY_STATE, claude_flags="--effort max"
        )
        self.assertIn("--effort max", config)

    def test_empty_state(self):
        config = save_tabs.build_session_config([])
        self.assertEqual(config.strip(), "")

    def test_no_windows(self):
        state = [{"tabs": [{"title": "empty", "windows": []}]}]
        config = save_tabs.build_session_config(state)
        self.assertEqual(config.strip(), "")


class TestFindKittySocket(unittest.TestCase):

    def test_returns_none_when_no_socket(self):
        result = save_tabs.find_kitty_socket("nonexistent-pattern-xyz")
        self.assertIsNone(result)


if __name__ == "__main__":
    unittest.main()
