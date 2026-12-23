import json
import os
from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from blender_mcp_studio import bridge, core, online, setup_cli, starter

POINTER = b"version https://git-lfs.github.com/spec/v1\noid sha256:0\nsize 9\n"


class SetupTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        clean = {k: v for k, v in os.environ.items() if not k.startswith("STUDIO_")}
        self.enterContext(patch.dict(os.environ, clean, clear=True))
        self.enterContext(patch.object(core, "data_root", return_value=self.root / "data"))
        self.folder = self.root / "my assets"

    def test_nothing_works_before_a_folder_is_chosen(self):
        for place in (core.library_path, starter.packs_root, starter.characters_root, online.online_root):
            with self.assertRaisesRegex(ValueError, "No asset library is set.*studio-init"):
                place()
        self.assertIn(core.command("studio-init"), bridge.status()["library"]["problem"])
        self.assertFalse((self.root / "data").exists())

    def test_commands_can_be_copied_from_a_message(self):
        scripts = self.root / "my env"
        scripts.mkdir()
        suffix = ".exe" if os.name == "nt" else ""
        with patch.object(core.sys, "executable", str(scripts / "python")):
            self.assertEqual(core.command("studio-init"), "studio-init")
            tool = scripts / f"studio-init{suffix}"
            tool.touch()
            self.assertEqual(shlex.split(core.command("studio-init"), posix=os.name != "nt")[0].strip('"'), str(tool))

    def test_init_makes_a_library_that_all_places_use(self):
        made = setup_cli.init(self.folder)
        self.assertEqual(made, dict(library=str(self.folder), notes=[]))
        self.assertEqual(core.library_root(), self.folder)
        self.assertEqual(core.asset_path("a.glb"), self.folder / "assets/a.glb")
        self.assertEqual(starter.packs_root(), self.folder / "packs")
        self.assertEqual(core.library_path(), self.folder / "studio.db")
        self.assertTrue(bridge.status()["library"]["ready"])
        with patch.dict(os.environ, STUDIO_PACKS="/elsewhere"):
            self.assertEqual(starter.packs_root(), Path("/elsewhere"))

    def test_existing_files_are_kept(self):
        self.folder.mkdir()
        (self.folder / ".git").mkdir()
        (self.folder / "README.md").write_text("mine")
        (self.folder / ".gitignore").write_text("mine")
        setup_cli.init(self.folder)
        setup_cli.init(self.folder)
        self.assertEqual((self.folder / ".gitignore").read_text(), "mine")
        self.assertIn("*.glb filter=lfs", (self.folder / ".gitattributes").read_text())

    def test_unsuitable_folders_are_refused_and_nothing_is_recorded(self):
        (self.root / "file").write_text("x")
        full = self.root / "documents"
        full.mkdir()
        (full / "letter.txt").write_text("x")
        code = Path(setup_cli.__file__).resolve().parents[2]
        for folder, reason in ((self.root / "file", "is a file"), (full, "letter.txt"), (code / "lib", "apart from the code")):
            with self.assertRaisesRegex(ValueError, reason):
                setup_cli.init(folder)
        self.assertEqual([p.name for p in full.iterdir()], ["letter.txt"])
        self.assertFalse((code / "lib").exists())
        self.assertIsNone(core.chosen())

    def test_a_lost_or_wrong_folder_is_explained(self):
        setup_cli.init(self.folder)
        self.folder.rename(self.root / "moved")
        with self.assertRaisesRegex(ValueError, "was not found"):
            core.library_root()
        self.assertFalse(self.folder.exists())
        for value, reason in (("relative", "full path"), (str(self.root), "not set up")):
            with patch.dict(os.environ, STUDIO_LIBRARY=value), self.assertRaisesRegex(ValueError, reason):
                core.library_root()
        for text in ("{", "[]", '{"library": 1}'):
            core.config_path().write_text(text)
            with self.assertRaisesRegex(ValueError, "Cannot read"):
                core.library_root()

    def test_switching_and_older_files_are_reported(self):
        (self.root / "data/packs").mkdir(parents=True)
        self.assertIn("earlier version", setup_cli.init(self.folder)["notes"][0])
        self.assertIn("former library", setup_cli.init(self.root / "data")["notes"][0])
        self.assertEqual(starter.packs_root(), self.root / "data/packs")

    def test_files_missing_from_git_lfs_are_named(self):
        setup_cli.init(self.folder)
        (self.folder / "assets/a.glb").write_bytes(POINTER)
        self.assertIn("git lfs pull", setup_cli.init(self.folder)["notes"][0])
        with self.assertRaisesRegex(ValueError, "git lfs pull"):
            core.measure("a.glb")
        name, pack = next(iter(starter.DATA["packs"].items()))
        place = self.folder / "packs" / name
        place.mkdir()
        for file in (*pack["files"], "LICENSE.txt"):
            (place / file).write_bytes(b"data")
        (place / pack["files"][-1]).write_bytes(POINTER)
        with self.assertRaisesRegex(ValueError, "git lfs pull"):
            starter._source(name, pack["files"][0])

    def test_git_keeps_local_state_out(self):
        setup_cli.init(self.folder)
        git = ["git", "-C", str(self.folder)]
        subprocess.run([*git, "init", "-q"], check=True)
        local = ["studio.db", "studio.db-wal", "requests/a.json", "exports/a.glb", "characters/previews/a.png"]
        shared = ["assets/a.glb", "characters/a.blend", core.LIBRARY_MARK]
        found = subprocess.run([*git, "check-ignore", *local, *shared], capture_output=True, text=True)
        self.assertEqual(found.stdout.split(), local)
        self.assertEqual(json.loads((self.folder / core.LIBRARY_MARK).read_text()), {"format": 1})


class NameTests(unittest.TestCase):
    def test_poly_haven_sees_the_name_of_the_project(self):
        with patch.dict(os.environ, STUDIO_USER_AGENT=""), online._client() as client:
            self.assertEqual(client.headers["User-Agent"], "Blender MCP Studio")


if __name__ == "__main__":
    unittest.main()
