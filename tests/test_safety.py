"""Safety rules: allowed folders, path checks, links, secrets and access."""

import os

from tests.helpers import ADMIN, USER, TreeCase, tool_module, write


class AllowedFolders(TreeCase):
    def test_top_level_lists_allowed_folders_only(self):
        out = self.call("files_list")
        self.assertIn("docs/", out)
        self.assertIn("other/", out)
        self.assertNotIn("docs_private", out)
        self.assertNotIn("outside", out)
        self.assertNotIn(str(self.tmp), out, "server paths are not revealed")

    def test_no_roots_configured(self):
        out = self.call("files_list", valves={"ROOTS": ""})
        self.assertIn("no folders are shared", out)

    def test_missing_root_is_reported(self):
        out = self.call("files_list", valves={"ROOTS": f"docs={self.docs}\ngone={self.tmp / 'nope'}"})
        self.assertIn("docs/", out)
        self.assertIn("'gone' is missing", out)

    def test_unknown_first_folder(self):
        out = self.call("files_read", path="secrets/x.txt")
        self.assertTrue(out.startswith("Error:"))
        self.assertIn("must start with one of: docs, other", out)

    def test_root_names_are_case_insensitive_and_unique(self):
        roots, _ = tool_module.parse_roots(f"{self.docs}\n{self.docs}")
        self.assertEqual([r.name for r in roots], ["docs", "docs-2"])
        out = self.call("files_read", path="DOCS/readme.md")
        self.assertIn("Hello world", out)


class PathEscapes(TreeCase):
    def assertDenied(self, out, text=""):
        self.assertTrue(out.startswith("Error:"), out)
        if text:
            self.assertIn(text, out)
        for content in ("outside secret", "sibling secret", "supersecret", "PRIVATE KEY"):
            self.assertNotIn(content, out, "no file content leaks")

    def test_dot_dot_is_rejected(self):
        self.assertDenied(self.call("files_read", path="docs/../outside/secret.txt"), "'..' is not allowed")
        self.assertDenied(self.call("files_read", path="docs/guide/../../docs_private/secret.txt"), "'..'")

    def test_sibling_with_shared_prefix_is_outside(self):
        # The bug behind CVE-2025-53110: a string prefix check would allow docs_private.
        out = self.call("files_read", path=str(self.tmp / "docs_private" / "secret.txt"))
        self.assertDenied(out, "outside the allowed folders")

    def test_absolute_path_inside_a_root_is_accepted(self):
        out = self.call("files_read", path=str(self.docs / "readme.md"))
        self.assertIn("docs/readme.md", out)
        self.assertIn("Hello world", out)

    def test_absolute_path_outside(self):
        self.assertDenied(self.call("files_read", path="/etc/passwd"), "outside the allowed folders")

    def test_file_link_leaving_the_root(self):
        self.assertDenied(self.call("files_read", path="docs/link_out"), "outside the allowed folder")

    def test_folder_link_leaving_the_root(self):
        self.assertDenied(self.call("files_list", path="docs/link_dir"), "outside the allowed folder")
        self.assertDenied(self.call("files_read", path="docs/link_dir/secret.txt"), "outside the allowed folder")

    def test_link_loop_fails_closed(self):
        self.assertDenied(self.call("files_read", path="docs/loop"), "cannot be opened")

    def test_link_inside_the_root_shows_the_real_path(self):
        out = self.call("files_read", path="docs/link_in")
        self.assertTrue(out.startswith("docs/readme.md"), out)

    def test_null_byte(self):
        self.assertDenied(self.call("files_read", path="docs/readme.md\x00.txt"), "null byte")

    def test_walks_never_reach_outside(self):
        for name, args in [("files_find", {"pattern": "*secret*"}), ("files_search", {"query": "secret"}),
                           ("files_list", {"path": "docs", "depth": 5})]:
            out = self.call(name, **args)
            self.assertNotIn("outside secret", out, name)
            self.assertNotIn("sibling secret", out, name)
            self.assertNotIn("docs/link_dir/", out, name)

    def test_fifo_is_not_opened(self):
        if not hasattr(os, "mkfifo"):
            self.skipTest("no FIFOs here")
        os.mkfifo(self.docs / "pipe")
        out = self.call("files_read", path="docs/pipe")
        self.assertDenied(out, "not a regular file")
        self.assertNotIn("pipe", self.call("files_search", query="x", path="docs"))


class Secrets(TreeCase):
    def test_secret_files_and_folders_cannot_be_read(self):
        for p in ["docs/.env", "docs/keys/id_rsa", "docs/.ssh/config", "docs/.ENV", "docs/Keys/ID_RSA.pub"]:
            out = self.call("files_read", path=p)
            self.assertTrue(out.startswith("Error:"), p)
            self.assertNotIn("supersecret", out)
            self.assertNotIn("PRIVATE KEY", out)

    def test_secrets_hidden_even_with_hidden_files_shown(self):
        v = {"SHOW_HIDDEN": True}
        listing = self.call("files_list", path="docs", depth=3, valves=v)
        self.assertIn(".hidden.md", listing)
        self.assertNotIn(".env", listing)
        self.assertNotIn(".ssh", listing)
        self.assertNotIn("id_rsa", listing)
        self.assertNotIn("supersecret", self.call("files_search", query="API_KEY", valves=v))
        self.assertNotIn(".env", self.call("files_find", pattern="*env*", valves=v))

    def test_links_inside_the_folder_to_secrets(self):
        import os
        os.symlink(self.docs / ".env", self.docs / "notes")
        os.symlink(self.docs / ".ssh" / "config", self.docs / "conf_link")
        os.symlink(self.tmp / "other" / "data.csv", self.tmp / "other" / "data_link")
        for name, args in [("files_search", {"query": "API_KEY"}), ("files_search", {"query": "Host"}),
                           ("files_find", {"pattern": "*"}), ("files_list", {"path": "docs", "depth": 3})]:
            out = self.call(name, **args)
            self.assertNotIn("supersecret", out, name)
            self.assertNotIn("Host *", out, name)
            self.assertNotIn("docs/notes", out, name)
            self.assertNotIn("conf_link", out, name)
        for p in ["docs/notes", "docs/conf_link"]:
            self.assertIn("hidden by the tool's safety rules", self.call("files_read", path=p))
        v = {"EXTRA_HIDDEN": "data.csv"}
        self.assertIn("No matches", self.call("files_search", query="1,2", valves=v))
        self.assertIn("hidden by the tool's safety rules", self.call("files_read", path="other/data_link", valves=v))

    def test_broken_root_name_does_not_reveal_server_path(self):
        out = self.call("files_list", valves={"ROOTS": f"docs={self.docs}\n{self.tmp / 'nope'}"})
        self.assertIn("'nope' is missing", out)
        self.assertNotIn(str(self.tmp), out)

    def test_extra_hidden_valve(self):
        out = self.call("files_read", path="other/data.csv", valves={"EXTRA_HIDDEN": "*.csv"})
        self.assertIn("hidden by the tool's safety rules", out)
        self.assertNotIn("data.csv", self.call("files_list", path="other", valves={"EXTRA_HIDDEN": "*.csv"}))

    def test_secret_patterns(self):
        for name in [".env", ".env.local", "prod.env", "server.key", "cert.pem", "id_ed25519", "credentials",
                     ".netrc", ".git-credentials", "vault.kdbx"]:
            self.assertTrue(tool_module.is_secret((name,)), name)
        for name in ["readme.md", "environment.md", "keyboard.txt", "monkey.py"]:
            self.assertFalse(tool_module.is_secret((name,)), name)


class Access(TreeCase):
    def test_admin_only_by_default(self):
        out = self.call("files_list", user=USER)
        self.assertIn("limited to admins", out)
        self.assertIn("limited to admins", self.call("files_read", user=USER, path="docs/readme.md"))

    def test_missing_user_is_denied(self):
        import asyncio
        self.tool.valves = self.tool.Valves(**self.valves)
        out = asyncio.run(self.tool.files_list())
        self.assertIn("limited to admins", out)

    def test_users_allowed_when_switched_off(self):
        out = self.call("files_read", user=USER, path="docs/readme.md", valves={"ADMIN_ONLY": False})
        self.assertIn("Hello world", out)

    def test_admin_allowed(self):
        self.assertIn("Hello world", self.call("files_read", user=ADMIN, path="docs/readme.md"))


class SwapDuringOpen(TreeCase):
    def test_file_replaced_by_a_link_after_the_check(self):
        target = self.docs / "swap.txt"
        write(target, "safe\n")
        real = target.resolve()
        original_stat = os.stat
        swapped = []

        def swapping_stat(path, *a, **k):
            # The first stat (the check) sees the real file; then it is replaced by a link.
            st = original_stat(path, *a, **k)
            if not swapped and str(path) == str(real):
                swapped.append(True)
                os.unlink(target)
                os.symlink(self.tmp / "outside" / "secret.txt", target)
            return st

        tool_module.os.stat = swapping_stat
        try:
            with self.assertRaises(tool_module.ToolError):
                tool_module.open_regular_file(real)
        finally:
            tool_module.os.stat = original_stat


class SystemFolders(TreeCase):
    def test_whole_disk_and_system_folders_cannot_be_roots(self):
        roots, problems = tool_module.parse_roots(f"root=/\ndevices=/dev\ndocs={self.docs}")
        self.assertEqual([r.name for r in roots], ["docs"])
        self.assertTrue(any("'root' is the whole disk" in p for p in problems), problems)
        self.assertTrue(any("'devices' is a system folder" in p for p in problems), problems)
        out = self.call("files_list", valves={"ROOTS": "root=/"})
        self.assertIn("no folders are shared", out)
        self.assertIn("whole disk", out)

    def test_system_folders_are_blocked_inside_a_root(self):
        # macOS has no /proc, so a folder inside the test tree stands in for one.
        os.symlink(self.docs / "guide" / "intro.md", self.docs / "sys_link")
        original = tool_module.SYSTEM_DIRS
        tool_module.SYSTEM_DIRS = (str(self.docs / "guide"),)
        try:
            for p in ["docs/guide/intro.md", "docs/guide", "docs/sys_link"]:
                out = self.call("files_read", path=p)
                self.assertIn("system folders", out, p)
            self.assertNotIn("intro.md", self.call("files_list", path="docs", depth=3))
            self.assertNotIn("sys_link", self.call("files_list", path="docs", depth=3))
            self.assertIn("No matches", self.call("files_search", query="hello again", path="docs"))
            self.assertIn("No files", self.call("files_find", pattern="intro*"))
        finally:
            tool_module.SYSTEM_DIRS = original

    def test_real_dev_is_blocked(self):
        if os.name == "nt":
            self.skipTest("POSIX only")
        self.assertTrue(tool_module.is_system_path(tool_module.Path("/dev/null")))
        self.assertTrue(tool_module.is_system_path(tool_module.Path("/proc/self/environ")))
        self.assertFalse(tool_module.is_system_path(tool_module.Path("/devices/x")))

    def test_open_webui_secret_key_file(self):
        write(self.docs / ".webui_secret_key", "FAKE-KEY\n")
        out = self.call("files_read", path="docs/.webui_secret_key")
        self.assertIn("hidden by the tool's safety rules", out)
        self.assertNotIn("FAKE-KEY", self.call("files_search", query="FAKE", valves={"SHOW_HIDDEN": True}))
