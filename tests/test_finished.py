"""D.9 real third-party character regression, opt in with pinned local GLBs."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from blender_mcp_studio import background, rig_capture

BIN = os.getenv("STUDIO_TEST_BLENDER")
INPUT = os.getenv("STUDIO_TEST_FINISHED")
HERE = Path(__file__).resolve().parent
DIGESTS = {
    "Adventurer.glb": "2caf3ea58a06744c44a360c941c3355b499ba5adf8edf549b98fc347c45faa28",
    "Fox.glb": "d97044e701822bac5a62696459b27d7b375aada5de8574ed4362edbba94771f7",
    "Knight.glb": "60428e3abc09ba83e595d256e3af8c5c976b46cdae599f0802fc82b4a3445168",
    "Medieval.glb": "a95c3a4cbd188aff19901edc305a52bf8db9a0f3e4341765350d3f5f58915c30",
    "Suit.glb": "500ae95582c31288606934f6d28a8d2c5122e1e96a5b99a776da36197250de12",
    "Worker.glb": "8d0f454336c2effc5c08f63a177af3a82d1a7af025ca9588b40e4c90c4703534",
}
CASES = {
    "R01": ["Worker"],
    "R02": ["Medieval", "Medieval12"],
    "R03": ["Suit", "SuitWalk", "Suit12"],
    "R04": ["Knight", "Knight12", "Unarmed"],
    "R05": ["Fox", "Fox12"],
}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@unittest.skipUnless(BIN and INPUT, "requires reviewed D.9 GLBs and Blender")
class Finished(unittest.TestCase):
    def test_dual_capture(self):
        source = Path(INPUT).resolve()
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            copies = root / "inputs"
            copies.mkdir()
            for name, expected in DIGESTS.items():
                data = (source / name).read_bytes()
                self.assertEqual(hashlib.sha256(data).hexdigest(), expected)
                (copies / name).write_bytes(data)
            subprocess.run(
                [
                    BIN,
                    "-b",
                    "-t",
                    "4",
                    "--factory-startup",
                    "--disable-autoexec",
                    "--offline-mode",
                    "--python-exit-code",
                    "7",
                    "-P",
                    str(HERE / "finished_fixture.py"),
                    "--",
                    str(copies),
                    str(root),
                    str(background.WORKER.with_name("_blender_rig.py")),
                ],
                check=True,
                timeout=180,
                cwd=root,
                env={**os.environ, "HOME": str(root)},
            )
            for case, labels in CASES.items():
                for label in labels:
                    with self.subTest(case=case, label=label):
                        file = root / (label + ".blend")
                        before = digest(file)
                        active = json.loads(file.with_suffix(".json").read_text())
                        rig_capture.validate(active)
                        disk = background.offline(
                            file,
                            active["scene"],
                            allowed=lambda: True,
                            trusted=True,
                            level="rig",
                            binary=BIN,
                        )
                        self.assertEqual(before, digest(file))
                        self.assertEqual(before, disk["sha256"])
                        print(
                            "D9",
                            case,
                            label,
                            before,
                            active["frame"],
                            active["objectCount"],
                            flush=True,
                        )
                        for field in (
                            "scene",
                            "version",
                            "fps",
                            "frame",
                            "viewLayer",
                            "subframe",
                            "unitScale",
                            "objectCount",
                            "graph",
                            "rig",
                        ):
                            self.assertTrue(active[field] == disk[field], field)
            for name, expected in DIGESTS.items():
                self.assertEqual(digest(source / name), expected)
                self.assertEqual(digest(copies / name), expected)
