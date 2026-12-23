# P1-E.2: Semantic inference and evidence

Python 0.3.0a20, rule version studio.semantics/1. E05 to E08 passed locally. Results are only kept in the caller's memory, and SQLite stays at schema 6. No CLI or MCP tool was added, and no assembly presets are generated.

## Input and location

[semantics.infer](../src/blender_mcp_studio/semantics.py) reads one completed, valid GLB analysis run or one Blender snapshot with a structure graph from an open library. Only one of the two can be chosen. db, run_id and snapshot_id in the example come from the caller.

```python
from blender_mcp_studio import archive, semantics, snapshots

report = archive.report(db, run_id)
nodes = report["report"]["facts"]["graph"]["components"]
node = next(c for c in nodes if c["kind"] == "node")
result = semantics.infer(db, node["id"], run=run_id)

scene = snapshots.report(db, snapshot_id)
objects = scene["report"]["graph"]["nodes"]
subject = next(k for k, v in objects.items() if v["kind"] == "OBJECT")
observation = semantics.infer(db, subject, snapshot=snapshot_id)
```

- For a GLB, the component's source ID and the locator within the source are used. With an explicit version, the binding of this result and location is checked. Without one, the scope stays within the source. Snapshots are always located on their own, and no file digest is invented for the active scene.
- scope gives type of input, ID, subject, version, digest and collector or analyzer. rules and vocabulary record the versions of rules and term packs. Each value of evidence is a list of paths starting at the root of the full report, followed by string keys or integer indices in turn. A slash within a path segment belongs to the original ID and is not split.
- Pass external observations as notes. Each Note binds type of input, input ID, subject, predicate, value, source and method. note:0 points to item 0 of notes in the result. The source is given by the caller. The system neither opens external references nor authenticates authors. At most 256 per call.
- candidates lists predicate, value, kind of source, confidence, reason, and supporting and opposing references separately. Conflicts keep both sides, the state of human review is pending, and that of functional verification unknown. Without a candidate, structural location and gaps are kept. Human decisions are not read yet, and evidence is not combined across snapshots.

## Scope of the rules

Names are matched exactly after normalization against the bilingual terms and aliases of [E.1](P1-E.1.md), and ambiguity keeps several. A GLB is followed along nodes, meshes, primitives and materials, recording parents, skins, joints and target transform channels. Blender is followed along object relationships. Depending on the capture level of the snapshot, it records the armature, or unmuted transform curves with samples or keyframes in the matching slot of the active action. Only definitions are checked, not how playback looks.

A candidate for equipment only rises from low to medium confidence when the meaning is unique, a mesh exists, and there are both the context of a mount and an object transform target. The context of a mount can come from a parent name that matches a mount term, or from a bone parent that can be found in the rig report. Ordinary parents, objects with equal names and shared meshes are not enough to pass on a motion. Levels are judgments by rule and express neither probability nor the ability to hold something.

The author's statement detachable_part says that a part inside the subject can be taken off on its own. If a GLB node only shows one primitive and no children, a structural conflict is reported, with a hint to check for a separate part. A single primitive does not prove that it cannot be split. The number of fingers seen, visible_fingers, comes from an explicit observation. When one input has mutually exclusive counts, both are reported. For finger_bones, the caller names the bone IDs of the finger region, and only bones bound to that mesh, marked as deforming and mapped to a group with positive weight are counted. The result does not stand for independent controls, and there is no automatic image recognition.

## Acceptance record

| Case | Sample and measured result |
|---|---|
| E05 | A decorative node without a mount is named Sword. Its ordinary parent and material can be traced, and only a name candidate with low confidence results |
| E06 | The author states that a mask can be removed, while the GLB only shows one primitive without children. Statement and opposing structure are listed together, and using them for a node with the same name is refused |
| E07 | With a mount as parent and a direct animation target, confidence is medium. Repeated queries are exactly equal and write nothing to the library. A node with the same name and a shared mesh stays low, and references across source versions are refused |
| E08 | The [hand fixture](../tests/semantic_fixture.py) in Blender 5.3.1 has five visible finger shapes, with the visible count given by the fixture. Of five named bones, one has deform turned off and one has no weights, so the other three count. Appearance and structure can be traced separately and are not judged a conflict |

The [dedicated tests](../tests/test_semantics.py) also cover ambiguous names, conflicting observations, unfinished runs and mixed input. Without Blender configured, E08 is skipped, which does not allow the conclusion that the whole group passed. Tests use temporary libraries and separate background Blender processes.

```sh
STUDIO_TEST_BLENDER=/Applications/Blender.app/Contents/MacOS/Blender \
.venv/bin/python -m unittest discover -s tests -p test_semantics.py -v
```

The full local Python regression on macOS passed 187 with the D.9 samples and Blender enabled. The separate wheel passed 6 semantic tests and the check of CLI and stdio restart. Python MCP interoperability passed 5, and the TypeScript comparison passed 4 and skipped 1 test only for Python. The structural regression of D.9 does not count as the P1-E recheck with five kinds of finished assets.
