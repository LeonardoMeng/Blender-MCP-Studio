from pathlib import Path
import os
import subprocess
import tempfile
import unittest

from blender_mcp_studio import archive, snapshots
from blender_mcp_studio.assembly import (
    Component,
    Part,
    Slot,
    Preset,
    Evidence,
    component,
    evaluate,
)
from blender_mcp_studio.library import library
from blender_mcp_studio.scanner import add
from blender_mcp_studio.ledger import Ledger
from test_semantics import model

BIN = os.getenv("STUDIO_TEST_BLENDER")


def source(key, binding=None):
    return Component(
        source="scene",
        observation="snapshot-1",
        subject=key,
        name="same",
        bindings=(binding,) if binding else (),
    )


def part(key, binding=None, **kwargs):
    return Part(id=key, component=source(key, binding), **kwargs)


def slot(key, *options, **kwargs):
    return Slot(
        id=key,
        options=options or (key,),
        default=options[0] if options else key,
        **kwargs,
    )


def preset(*, root=None, version="p1", **kwargs):
    return Preset(
        version=version,
        root=root or source("root"),
        reference="fixture/v1",
        complete=True,
        **kwargs,
    )


def heads(**kwargs):
    return preset(
        parts=(part("a", "rig"), part("b", "rig"), part("c", "other")),
        slots=(slot("head", "a", "b", "c", required=True),),
        **kwargs,
    )


def check(p, key, operation="replacement", passed=True):
    return Evidence(
        preset=p,
        selection=frozenset([key]),
        operation=operation,
        reference="test/" + key,
        passed=passed,
    )


class Assembly(unittest.TestCase):
    def test_e09_complete_root(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            folder = root / "models"
            folder.mkdir()
            (folder / "one.glb").write_bytes(model(name="Clothing"))
            with library(root / "catalog.db") as db:
                ledger = Ledger(db)
                run = archive.analyze_file(
                    ledger, add(ledger, folder, "test"), "one.glb"
                )["id"]
                archive.bind(db, run, "asset", "v1", "tester", "fixture", name="one")
                graph = archive.report(db, run)["report"]["facts"]["graph"]
                subject = next(
                    c["id"] for c in graph["components"] if c["locator"] == "/nodes/1"
                )
                before = db.total_changes
                ref = component(db, subject, run=run, version="v1")
                self.assertEqual(db.total_changes, before)
                self.assertEqual(ref.roles, ("studio:clothing",))
                self.assertEqual(ref.sha256, graph["sha256"])
                self.assertEqual(len(ref.local), 16)
                with self.assertRaises(ValueError):
                    component(db, subject, run=run, version="wrong")
        p = preset(root=ref, form="integrated", wear="worn")
        result = evaluate(p)
        self.assertEqual(result["whole"], "candidate")
        self.assertEqual(result["selection"], [])
        self.assertEqual(result["wear"], "worn")
        self.assertEqual(result["replacement"], "unknown")
        self.assertEqual(result["recolor"], "unknown")
        self.assertEqual(
            result, evaluate(Preset.model_validate_json(p.model_dump_json()))
        )

    def test_e10_required(self):
        p = preset(
            form="preworn",
            parts=(
                part("torso", role="clothed_body"),
                part("coat", requires=("torso",)),
            ),
            slots=(slot("torso", required=True), slot("coat")),
        )
        before = evaluate(p)
        result = evaluate(p, ["coat"])
        self.assertEqual(result["completeness"], "incomplete")
        self.assertEqual(result["whole"], "blocked")
        self.assertIn(
            {"reason": "missing_required", "slot": "torso", "options": ["torso"]},
            result["issues"],
        )
        self.assertEqual(before, evaluate(p))
        self.assertEqual(before["whole"], "candidate")

    def test_e11_scoped_replacement(self):
        p = heads()
        proof = check(p, "b")
        self.assertEqual(evaluate(p, ["b"], evidence=[proof])["replacement"], "tested")
        for other in (heads(version="p2"), heads(root=source("new"))):
            result = evaluate(other, ["b"], evidence=[proof])
            self.assertEqual(result["whole"], "review")
            self.assertEqual(result["completeness"], "complete")
        invalid = evaluate(p, ["c"], evidence=[proof, check(p, "c")])
        self.assertEqual(invalid["whole"], "blocked")
        self.assertEqual(invalid["issues"][0]["reason"], "binding_mismatch")
        conflict = evaluate(p, ["b"], evidence=[proof, check(p, "b", passed=False)])
        self.assertEqual(conflict["replacement"], "conflict")
        self.assertEqual(conflict["whole"], "review")
        color = evaluate(p, ["b"], evidence=[check(p, "b", "recolor")])
        self.assertEqual(color["recolor"], "tested")
        self.assertEqual(color["replacement"], "unknown")

    def test_e12_exclusive(self):
        p = heads()
        conflict = evaluate(p, ["a", "b"])
        self.assertEqual(conflict["whole"], "blocked")
        self.assertEqual(
            conflict["issues"][0],
            dict(reason="slot_conflict", slot="head", parts=["a", "b"]),
        )
        self.assertEqual(evaluate(p)["selection"], ["a"])
        hats = preset(
            parts=(part("hat"), part("hood")),
            slots=(slot("hat"), slot("hood")),
            exclusions=(("hat", "hood"),),
        )
        self.assertEqual(evaluate(hats)["issues"][0]["reason"], "exclusive")

    def test_e13_optional(self):
        p = preset(
            parts=(part("helmet"), part("sword")),
            slots=(slot("helmet", mount="head"), slot("sword", mount="hand.r")),
        )
        result = evaluate(p, ["helmet"], requested_slots=["sword"])
        self.assertEqual(result["whole"], "candidate")
        self.assertEqual(result["missing_slots"], ["sword"])
        self.assertEqual(result["links"][0]["mount"], "head")
        self.assertFalse(evaluate(p, requested_slots=["sword"])["missing_slots"])

    def test_e14_nested(self):
        parts = (part("head"), part("hair"), part("left"), part("right"))
        slots = (
            slot("hair", parent="head"),
            slot("left", parent="hair", mount="L"),
            slot("right", parent="hair", mount="R"),
        )
        p = preset(parts=parts, slots=(slot("head"), *slots))
        result = evaluate(p)
        self.assertEqual([x["mount"] for x in result["links"][-2:]], ["L", "R"])
        self.assertEqual(evaluate(p, ["left"])["issues"][0]["reason"], "missing_parent")
        with self.assertRaisesRegex(ValueError, "head -> left -> hair -> head"):
            preset(parts=parts, slots=(slot("head", parent="left"), *slots))
        with self.assertRaisesRegex(ValueError, "unknown dependency"):
            preset(parts=parts, slots=(slot("head", parent="absent"), *slots))

    def test_optional_branch_and_dependency_cycle(self):
        p = preset(
            parts=(part("hair"), part("short"), part("ribbon")),
            slots=(
                slot("style", "short", "hair"),
                slot("ribbon", parent="hair", required=True),
            ),
        )
        self.assertEqual(evaluate(p)["selection"], ["short"])
        self.assertEqual(evaluate(p, ["hair"])["whole"], "blocked")
        with self.assertRaisesRegex(ValueError, "cycle"):
            preset(
                parts=(part("a", requires=("b",)), part("b", requires=("a",))),
                slots=(slot("a"), slot("b")),
            )
        with self.assertRaisesRegex(ValueError, "Unknown instance"):
            evaluate(p, ["missing"])

    @unittest.skipUnless(BIN, "real Blender")
    def test_blender_attachment_source(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            path = root / "scene.blend"
            subprocess.run(
                [
                    BIN,
                    "-b",
                    "--factory-startup",
                    "--disable-autoexec",
                    "--offline-mode",
                    "--python-exit-code",
                    "7",
                    "-P",
                    str(Path(__file__).with_name("semantic_fixture.py")),
                    "--",
                    str(path),
                ],
                env={**os.environ, "HOME": str(root)},
                check=True,
                timeout=45,
            )
            with library(root / "db") as db:
                sid = snapshots.capture_file(
                    db,
                    path,
                    binary=BIN,
                    level="rig",
                    trusted=True,
                    allowed=lambda: True,
                )["snapshotId"]
                graph = snapshots.report(db, sid)["report"]["graph"]
                objects = {
                    n["name"]: key
                    for key, n in graph["nodes"].items()
                    if n["kind"] == "OBJECT"
                }
                sword = component(db, objects["Sword"], snapshot=sid)
                hand = component(db, objects["Hand"], snapshot=sid)
                self.assertEqual((sword.parent,), hand.bindings)
                self.assertEqual(sword.bone, "palm")
                self.assertIn("skinned", hand.roles)
                self.assertIn("studio:attachment", sword.roles)
                self.assertIn("studio:sword", sword.roles)
                p = preset(
                    root=hand,
                    parts=(Part(id="prop", component=sword),),
                    slots=(slot("prop", mount=sword.bone),),
                )
                self.assertEqual(
                    evaluate(p)["links"][0]["candidates"], list(sword.roles)
                )
