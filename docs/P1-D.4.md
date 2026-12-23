# P1-D.4: Armatures, skinning, constraints and drivers

Python 0.3.0a14. The [execution boundaries](P1-D.1.md) and the [scene structure](P1-D.2.md) apply. This stage only reads the state as observed. It creates no rigs, writes nothing to SQLite and offers no motion retargeting or cloth simulation.

## Entry points and scope

- The internal Python interface `background.offline(path, target, allowed=check, trusted=True, level="rig")` reads a copy of a trusted, self-contained project that was authorized. It captures the target scene at its saved frame and records the actual view layer. Auto-run scripts stay disabled and temporary folders are cleaned up as before.
- `await bridge.scene(target, level="rig")` needs a trusted host with a fixed tool get_scene_rig without arguments, which returns the text of active(session_id) of the [collector](../src/blender_mcp_studio/_blender_rig.py). Two observations in a row have to agree. There are still three public MCP tools.
- Both paths capture the whole target scene. Armatures or bound meshes that are being edited are refused. The active response and the combined background output are each limited to 1 MiB, and exceeding it is a failure. Dense weights are not paged yet. The report as a whole stays partial.

## How to interpret the results

| Field | How to read it |
|---|---|
| rig.armatures, bones | The armature object ID is linked to its data block. A bone ID combines the armature object ID and the bone name and is only valid within the given source and snapshot. Recorded are bone collections, parents, the connected and deform flags, and rest and pose matrices in armature space. Outside the view layer, the pose is null |
| controllerEvidence | Custom shapes, IK targets and pole targets give evidence for controller candidates. Not deforming alone does not confirm a controller |
| attachments | Attached objects keep the parent object, parent type and target bone. Independent bone chains on a shared mount keep their own roots and tips |
| groups, skins | Positive weights of source vertex groups per mesh object. For each Armature modifier its index, target, enabled state, mask and envelope settings. Within a known target armature, groups are matched by name to deform bones, and groups without a match are kept |
| weightedMeshes | From bindings and positive weights, the [core validator](../src/blender_mcp_studio/rig_capture.py) builds a reverse lookup from joint to mesh objects. The table reflects the binding setup and does not prove the final deformation after masks, envelopes, switches and constraints |
| constraints | Per object or pose bone: order, type, target and subtarget, influence, spaces, enabled and mute states. IK keeps the chain length, and its target list holds the target first and the pole target second. If a bone cannot be resolved, the original reference is kept |
| drivers | Driver definitions on scene objects, object data and shape keys, with property path, array index, driver type, variables and their sources. Expressions are treated as untrusted text. The collector neither calls expressions nor evaluates external scripts. Blender itself may already have results, so the verification state of drivers and poses stays unverified |

## Local acceptance

macOS, Python 3.12.4, Blender 5.3.1. Four armatures, two skinned meshes and one muted scripted driver were built temporarily, and active and offline captures were compared, with the original project unchanged in bytes.

| Case | Measured result |
|---|---|
| D10 | The leg bones of the body deform and the IK control bone does not. Rest and pose matrices can be told apart. IK influence of 0.75, target bone and bone collections can be queried. The order of 11 constraints was checked, covering Copy Location, Rotation and Transforms, Child Of, tracking, three kinds of limits, Stretch To and Transformation. Copy Location uses LOCAL and POSE space |
| D11 | Body and skirt refer to the hip bone of the body through their own Armature bindings. The skirt also has its own skirt bones, and only the skirt uses their tips. The hip weights of vertices 0 and 1 are all 0.75. The group on the body with the same name as the tip, and the control bone group, were not miscounted as shared joints |
| D13 | The skirt bones and two attached armatures all hang on the same hip bone. The three chains use the same names for root and tip, belong to three separate objects and were not merged by name |

Also checked were the custom property a driver variable comes from, equality of active and offline constraints, and refusal of missing attachments, parents across armatures, wrong constraint order, vertices out of range, wrong mappings and forged verification states. Rerun with this command.

```sh
STUDIO_TEST_BLENDER=/Applications/Blender.app/Contents/MacOS/Blender .venv/bin/python -m unittest discover -s tests -p test_rig_capture.py -v
```

The active path was verified with a separate background Blender and a test bridge. Third-party graphical add-ons, other systems, large production projects and pose consistency under external scripted drivers were not measured.

Source code and separate wheel each passed 146 Python tests, and the CLI and stdio restart of the package passed. TypeScript passed 4 and skipped 1, and Python MCP passed 5.
