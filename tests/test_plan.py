import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

from test_outer import BIN, EAR, PACKS, Folder

from blender_mcp_studio import core, plan, save, server, setup_cli, shaping, starter


def row(name="Whale ears", **changes):
    return dict(name=name, kind="body", attach="sides of the head", moves="rigid", sure="high", why="Seen in front") | changes


UNSURE = row(sure="low", question="Are these ears, or ornaments in the hair?")
TAIL = row("Tail", attach="back of the hips", moves="swings", sure="medium")


class Place(Folder):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.object(core, "data_root", return_value=self.root / "data"))


class Plans(Place):
    def test_nothing_is_built_before_the_user_answers(self):
        never = lambda: self.fail("built")  # noqa: E731
        with self.assertRaisesRegex(ValueError, "plan_character"):
            plan.start(None, never, "chibi", "a", True)
        with self.assertRaisesRegex(ValueError, "No plan"):
            plan.start("../../etc", never, "chibi", "a", True)
        made = plan.plan_character("Whale girl", [UNSURE, TAIL], "none")
        self.assertEqual((made["status"], made["involvement"]), ("waiting", "confirm"))
        self.assertEqual([q["part"] for q in made["questions"]], ["Whale ears"])
        with self.assertRaisesRegex(ValueError, "not confirmed"):
            plan.start(made["plan"], never, "chibi", "a", True)
        with self.assertRaisesRegex(ValueError, "Quote what the user said"):
            plan.confirm_plan(made["plan"], "  ")

        done = plan.confirm_plan(made["plan"], "Ears. The tail is stiff", changed=[TAIL | dict(moves="rigid")])
        self.assertEqual(done["status"], "settled")
        self.assertEqual({r["name"]: (r["moves"], r["by"]) for r in done["parts"]},
                         {"Whale ears": ("rigid", "accepted"), "Tail": ("rigid", "user")})  # fmt: skip
        self.assertEqual(plan.start(made["plan"], dict, "chibi", "a", True)["plan"], made["plan"])
        self.assertEqual(plan.of("a")["userWords"][0]["words"], "Ears. The tail is stiff")
        cat = plan.start(made["plan"], dict, "cat", "b", False)  # Animals need a plan as well, and no note on human ears
        self.assertEqual((cat["plan"], "ears" in cat), (made["plan"], False))

    def test_left_to_the_client_needs_the_words_of_the_user_and_ends_with_a_list(self):
        with self.assertRaisesRegex(ValueError, "Quote"):
            plan.plan_character("a", [UNSURE], "none", "ai")
        made = plan.plan_character("a", [UNSURE, TAIL, row("Dress")], "none", "ai", "you decide")
        self.assertEqual(made["status"], "settled")
        plan.start(made["plan"], dict, "chibi", "a", False)
        told = plan.report("a", dict(warnings=[]))["plan"]
        self.assertEqual([r["name"] for r in told["decidedByClient"]], ["Whale ears", "Tail"])
        self.assertIn("list of the decisions", told["tellUser"])
        # A later change needs no question either, until the user wants to be asked.
        self.assertEqual(plan.plan_character("a", [row("Dress")], "none", plan=made["plan"])["status"], "settled")
        again = plan.plan_character("a", [row("Dress")], "none", user_words="ask me after all", plan=made["plan"])
        self.assertEqual((again["status"], again["involvement"]), ("waiting", "confirm"))

    def test_the_rest_can_be_handed_over_with_the_answer(self):
        made = plan.plan_character("a", [UNSURE, TAIL], "none")
        done = plan.confirm_plan(made["plan"], "They are ears, you decide the rest", [row()], rest_to_ai=True)
        self.assertEqual((done["involvement"], [r["by"] for r in done["parts"]]), ("ai", ["user", "client"]))

    def test_a_change_stops_the_work_and_asks_only_for_what_is_new(self):
        uid = plan.plan_character("a", [UNSURE, TAIL], "none")["plan"]
        plan.confirm_plan(uid, "fine")
        plan.start(uid, dict, "chibi", "a", True)
        starter.characters_root().mkdir()
        starter._character("a", new=True).touch()
        plan.going_on("a", dict, "b")
        self.assertEqual(plan.of("b")["id"], uid)
        same = plan.plan_character("a", [UNSURE, TAIL | dict(why="Also seen at the back")], "none", plan=uid)
        self.assertEqual(same["status"], "settled")
        new = plan.plan_character("a", [UNSURE, TAIL, row("Wings", sure="low", question="Wings or a cape?")], "none", plan=uid)
        self.assertEqual((new["status"], [q["part"] for q in new["questions"]]), ("waiting", ["Wings"]))
        with self.assertRaisesRegex(ValueError, "not confirmed"):
            plan.going_on("a", lambda: self.fail("built"), "c")
        self.assertEqual([r["by"] for r in plan.confirm_plan(uid, "no wings", removed=["Wings"])["parts"]], ["accepted"] * 2)
        for change in (dict(parts=[TAIL]), dict(human_ears="shown")):
            args = dict(name="a", parts=[UNSURE, TAIL], human_ears="none", plan=uid) | change
            with self.subTest(change):
                self.assertEqual(plan.plan_character(**args)["status"], "waiting")
                plan.confirm_plan(uid, "ok", human_ears="none", changed=[TAIL, row()])

    def test_characters_without_a_plan_go_on(self):
        starter.characters_root().mkdir()
        starter._character("old", new=True).touch()
        plan._link("new").parent.mkdir(parents=True)
        plan._link("new").write_text("0" * 12)  # Of a deleted character
        self.assertEqual(plan.going_on("old", lambda: dict(a=1), "new"), dict(a=1))
        self.assertFalse(plan._link("new").exists())
        self.assertNotIn("plan", plan.report("old", dict(warnings=[])))

    def test_unclear_tables_are_refused(self):
        for parts in ([], [row(), row("whale ears")], [row(sure="low")], [row(kind="thing")], [row("../x")]):
            with self.subTest(parts), self.assertRaises(ValueError):
                plan.plan_character("a", parts, "none")
        self.assertFalse(plan.plans_root().exists())

    def test_ears_of_the_body_are_mentioned(self):
        for wanted, body, visible, word in (
            ("none", "female", True, "cannot be removed"), ("shown", "chibi", True, "no human ears"),
            ("shown", "male", False, "unseen"), ("none", "chibi", True, None), ("shown", "male", True, None),
        ):  # fmt: skip
            with self.subTest(body=body, wanted=wanted):
                note = plan._ears(wanted, body, visible)
                self.assertIn(word, note) if word else self.assertIsNone(note)

    def test_plans_do_not_look_like_requests_to_save(self):
        plan.plan_character("a", [row()], "none")
        self.assertEqual(save.waiting(), [])

    def test_the_server_asks_for_a_plan(self):
        for call in (server.choose_body("chibi", "a"), server.choose_body("chibi", "a", plan="0" * 12)):
            with self.assertRaisesRegex(ValueError, "plan"):
                asyncio.run(call)
        self.assertIn("plan_character", server.INSTRUCTIONS)


class Limits(Place):
    def limited(self, own=None):
        uid = plan.plan_character("a", [row()], "none", "ai", "you decide", own)["plan"]
        plan.start(uid, dict, "chibi", "a", False)
        return plan.report("a", dict(triangles=60_000, warnings=[]))

    def test_there_is_no_limit_unless_the_user_sets_one(self):
        made = self.limited()
        self.assertEqual((made["triangleLimit"], made["warnings"]), (None, []))
        guide = shaping.shaping_guide()
        self.assertNotIn("150000", guide)
        self.assertIn("as close to the picture as possible", guide)

    def test_the_limit_of_the_character_comes_first(self):
        self.assertIn("limit of 50000", self.limited(50_000)["warnings"][0])
        setup_cli._record(triangles=40_000)
        self.assertIn("limit of 40000", self.limited()["warnings"][0])
        self.assertEqual(self.limited(70_000)["warnings"], [])
        self.assertIsNone(self.limited(0)["triangleLimit"])
        starter.characters_root().mkdir()
        starter._character("a", new=True).touch()
        plan.follow("a", None)
        self.assertIn("limit of 40000", plan.shaped("a", lambda: dict(triangles=50_000, notes=[]), None)["notes"][0])

    def test_studio_init_keeps_the_library_and_the_limit_apart(self):
        env = {k: v for k, v in os.environ.items() if k != "STUDIO_LIBRARY"} | dict(HOME=str(self.root), XDG_DATA_HOME=str(self.root))
        env |= dict(LOCALAPPDATA=str(self.root))
        run = lambda *args: subprocess.run([sys.executable, "-m", "blender_mcp_studio.setup_cli", *args], env=env, capture_output=True, text=True)  # noqa: E731
        self.assertIn("No asset library", run("--triangles", "5").stderr)
        first, second = str(self.root / "one"), str(self.root / "two")
        self.assertEqual(json.loads(run(first, "--triangles", "50,000").stdout), dict(library=str(Path(first).resolve()), triangles=50000, notes=[]))
        self.assertEqual(json.loads(run(second).stdout)["triangles"], 50000)
        self.assertIn("no limit", json.loads(run("--triangles", "none").stdout)["triangles"])
        self.assertEqual(json.loads(run().stdout)["library"], str(Path(second).resolve()))
        for wrong in ("0", "-5", "many"):
            self.assertIn("above 0", run(f"--triangles={wrong}").stderr)


@unittest.skipUnless(BIN, "requires Blender")
class Built(Place):
    def test_both_ways_carry_the_plan_to_the_end(self):
        call = lambda work: asyncio.run(work)  # noqa: E731
        uid = call(server.plan_character("cat", [row("Cat ears", sure="medium")], "none", "ai", "you decide", 9000))["plan"]
        with patch.dict(os.environ, BLENDER_BIN=BIN):
            self.assertNotIn("ears", call(server.choose_body("chibi", "a", uid)))
            call(server.attach_parts("a", [plan_part(EAR)], "b"))
            found = call(server.check_character("b")).structuredContent
            self.assertEqual(found["plan"]["decidedByClient"][0]["name"], "Cat ears")
            self.assertGreater(found["triangles"], 5000)
            self.assertEqual(found["triangleLimit"], 9000)
            made = call(server.export_character("b"))
            self.assertEqual(made["triangles"], found["triangles"])
            self.assertIn("tellUser", made["plan"])
            if sys.platform == "darwin":
                call(server.choose_body("chibi", "s", uid, visible=False))
                script = "studio.part('Head', studio.ball((0, 0, .8), .2), '#ffeedd', on='hair', outline=.002)"
                shaped = call(server.shape_character("s", "t", script)).structuredContent
                self.assertTrue(any("limit of 9000" in n for n in shaped["notes"]))
                found = call(server.check_character("t")).structuredContent
                self.assertEqual((found["plan"]["id"], found["triangles"]), (uid, shaped["triangles"]))


def plan_part(data):
    return server.outer.Part.model_validate(data)


if __name__ == "__main__":
    unittest.main()
