# P1-E.3: Assembly presets and component roles

Python 0.3.0a21, local acceptance on macOS with Blender 5.3.1. The scope is [E09 to E14](P1-E.md#dedicated-acceptance-matrix). The [assembly module](../src/blender_mcp_studio/assembly.py) creates candidate descriptions in memory and keeps SQLite at schema 6. Source scenes are not modified, and no MCP tool or CLI was added.

## Describing a combination from existing evidence

component uses the subject ID, scope of the source and candidate meanings of [E.2](P1-E.2.md). It takes a run of a GLB, optionally with a bound version, or a snapshot of Blender. Input ID, digest if available, parent, bone mount, local matrix, binding target and versions of vocabulary and rules are kept. Local matrices are column-major and keep their own coordinate system. Attachment and skinning can form candidates for structural roles. A role name is only a hint, and instance IDs are independent of display names.

The example assumes that db is open and that sid, root_id and sword_id come from the same rig snapshot of a knight. The caller explicitly gives default slots and completeness from a sample that was checked.

```python
from blender_mcp_studio import assembly as a

root = a.component(db, root_id, snapshot=sid)
sword = a.component(db, sword_id, snapshot=sid)
preset = a.Preset(
    version="knight-v1", root=root, reference="D9/R04",
    form="mixed", wear="worn", complete=True,
    parts=(a.Part(id="blade", component=sword, role="weapon"),),
    slots=(a.Slot(id="right", options=("blade",), default="blade", mount=sword.bone),),
)
equipped = a.evaluate(preset)
unarmed = a.evaluate(preset, [], requested_slots=["right"])
assert equipped["selection"] == ["blade"]
assert unarmed["missing_slots"] == ["right"]
assert unarmed["whole"] == "candidate"
```

## Constraints and judgments

- A Preset fixes root, version and source of the statement. A whole asset may have no parts. form supports integrated, preworn, separate, mixed and unknown, and wear records the worn appearance separately. complete is given by an upstream reference and stays unknown without one. The system does not guess whether a hidden body exists.
- A Part refers to a component by instance ID, and requires names other instances it needs. Each part belongs to only one Slot. parent points to a parent instance and mount describes the mount. All alternative branches and dependencies are validated. Dangling references, repeated identifiers and cycles are refused, with the path involved in the error. Parts that exclude each other across slots use exclusions.
- When evaluate gets no selection, it only expands the default combination along enabled parent branches. A set passed explicitly is the complete selection for this call. A missing required part, parent instance or dependency blocks the combination. Several choices in one slot and exclusions across slots are located separately. requested_slots lists slots missing for the request, and removing an optional sword does not break the whole. A preset can make the round trip through model_dump_json and Preset.model_validate_json.
- completeness describes structural completeness, and whole says whether the whole is a candidate, unknown, to be reviewed or blocked. Recoloring and replacing each look for Evidence. Evidence is given by the caller and has to match the full definition of the preset, the set of chosen instances and the operation. An untested replacement is to be reviewed, and contradicting results keep both references. Within one source, a binding target that differs from the default part blocks a direct replacement. Across sources, armatures are not compared by name, and old evidence is not inherited automatically.
- This stage does not swap parts, recolor or test capabilities. Purpose of roles, what is required and the default combination still have to be stated explicitly. The result does not prove that arbitrary clothes are compatible, that publishing is allowed or that a motion is possible.

## Acceptance record

| Case | Input and measured result |
|---|---|
| E09 | A preset with a single root, declared complete and worn, was built from a bound GLB node. No extra body is needed, and neither changing clothes nor recoloring is inferred. Results are equal after a serialization round trip |
| E10 | Removing the required dressed torso returns missing slot and dependency, with the default combination unchanged |
| E11 | Heads with the same name are told apart by ID, binding and evidence for the combination. Only the tested combination passes, another version is to be reviewed, a different binding is blocked, and a record of recoloring does not prove a replacement |
| E12 | Two heads in one slot return the slot and conflicting parts, and restoring the default leaves only one head. A hat and hood that exclude each other across slots are detected too |
| E13 | After removing the optional sword, helmet and candidate for the whole stay, and a request to hold a sword reports a missing part in the right hand slot |
| E14 | Two attached chains are nested below the head, each with its own mount. After injecting a cycle, head → left → hair → head is located |

The [automated tests](../tests/test_assembly.py) also cover branches that are not enabled, dependency cycles and a rig snapshot from a real Blender. The state of wearing in E09 and the verification records in E11 use test statements. In addition, the working copies Knight12 and Unarmed of [D.9](P1-D.9.md) were checked locally. At frame 12 only 1H_Sword is gone, the helmet still hangs on head, and handslot.r of the right hand misses a part. The digests of both source files are the same before and after capture. This partial comparison does not count as the recheck with five kinds of finished assets of E.8.

```sh
STUDIO_TEST_BLENDER=/Applications/Blender.app/Contents/MacOS/Blender \
.venv/bin/python -m unittest discover -s tests -p test_assembly.py -v
```

The full local Python regression passed 195, the separate wheel passed 8 assembly tests, and the CLI and stdio restart work. Python MCP interoperability passed 5, and the TypeScript comparison passed 4 and skipped 1 test only for Python.
