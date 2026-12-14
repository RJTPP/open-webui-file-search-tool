import asyncio
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import tool as tool_module  # noqa: E402
from tests.owui_standin import Events, call_tool  # noqa: E402

ADMIN = {"id": "a1", "role": "admin", "name": "Admin"}
USER = {"id": "u1", "role": "user", "name": "User"}


def write(path: Path, content="", binary=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    if binary:
        path.write_bytes(content)
    else:
        path.write_text(content, encoding="utf-8")
    return path


class TreeCase(unittest.TestCase):
    """
    Builds a temporary layout:
      base/
        docs/            allowed folder "docs"
          readme.md, guide/intro.md, guide/deep/notes.txt
          .env, keys/id_rsa, .ssh/config, .hidden.md
          node_modules/pkg/index.js, image.bin (binary)
          link_out -> ../outside/secret.txt   (file link leaving the root)
          link_dir -> ../outside              (folder link leaving the root)
          link_in -> readme.md                (file link inside the root)
          loop -> loop                        (self link)
        docs_private/    sibling with a shared name prefix (not allowed)
        outside/secret.txt
        other/           allowed folder "other"
    """

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="fs-tool-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        d = self.tmp / "docs"
        write(d / "readme.md", "# Readme\nHello world\nTODO: write more\n")
        write(d / "guide" / "intro.md", "Intro line\nhello again\n")
        write(d / "guide" / "deep" / "notes.txt", "deep notes\nTODO deep\n")
        write(d / ".env", "API_KEY=supersecret\n")
        write(d / "keys" / "id_rsa", "PRIVATE KEY\n")
        write(d / ".ssh" / "config", "Host *\n")
        write(d / ".hidden.md", "hidden TODO\n")
        write(d / "node_modules" / "pkg" / "index.js", "TODO in deps\n")
        write(d / "image.bin", b"\x89PNG\x00\x00TODO", binary=True)
        write(self.tmp / "docs_private" / "secret.txt", "sibling secret\n")
        write(self.tmp / "outside" / "secret.txt", "outside secret\n")
        write(self.tmp / "other" / "data.csv", "a,b\n1,2\n")
        os.symlink(self.tmp / "outside" / "secret.txt", d / "link_out")
        os.symlink(self.tmp / "outside", d / "link_dir")
        os.symlink(d / "readme.md", d / "link_in")
        os.symlink(d / "loop", d / "loop")
        self.docs = d
        self.tool = tool_module.Tools()
        self.valves = {"ROOTS": f"docs={d}\nother={self.tmp / 'other'}"}

    def call(self, name, user=ADMIN, valves=None, events=None, **args):
        v = dict(self.valves)
        v.update(valves or {})
        return asyncio.run(call_tool(self.tool, name, args, user=user, valves=v, events=events))
