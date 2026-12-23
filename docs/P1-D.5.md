# P1-D.5: Modifiers, geometry nodes and physics

Python 0.3.0a15. The [execution boundaries of D.1](P1-D.1.md) and the [identity within a scene of D.2](P1-D.2.md) apply. Existing settings are only read. No modifier is applied, no node rewritten, no frame changed and nothing baked. SQLite stays at schema 5.

## Entry points

- Offline, call `background.offline(path, target, allowed=check, trusted=True, level="modifiers")`. The given scene is read in a controlled copy of a trusted, self-contained project. Rechecking of authorization, digest checks and cleanup stay as before.
- For the active scene, call `await bridge.scene(target, level="modifiers")`. A trusted host has to offer a fixed tool get_scene_modifiers without arguments, which returns the text of active(session_id) of the [collector](../src/blender_mcp_studio/_blender_modifiers.py). If two observations differ, the result is refused. No public MCP tool was added.
- Both paths capture the whole scene. The active response and the combined background output are each limited to 1 MiB, without paging. Results stay partial. Node names, paths and input strings are all treated as data.

## How to trace things

| Field in modifiers | Interpretation |
|---|---|
| stacks | Modifier stacks per object ID, with name, type, index and viewport and render switches in the original order. Writable scalars, arrays, enums and recognizable data block references are read from RNA, including input objects and vertex group names. Complex collections and unsupported pointers are not taken as absent |
| groups | Deduplicated by source node tree ID. Interface identifier, direction, type and default are stored separately. Nodes in a group are located by name, and ends of links by node name, direction and socket identifier. Nested groups refer to a shared definition, and instance sockets keep their own defaults |
| inputs in stacks | Geometry node modifiers store the input value and attribute source of each object by interface identifier. Zero does not fall back to the default. A stored value cannot prove that a user changed it by hand |
| cloth | Name and index of the pin group at the waist, number of source vertices with positive weight, and fields for cloth, collision, self collision and point cache. Groups that are being edited or cannot be located stay unknown. The cache record holds frame range, step, disk settings and present state |
| colliders | Collision objects of the scene and their readable parameters. Candidates are filtered by the given collision collection and its children, together with the switches. A candidate does not prove that a collision happens |
| simulationProxies | Traced from the target of a Surface Deform or Mesh Deform modifier to an object with a cloth modifier. Owner, stack index, proxy ID and actual bound state are stored separately. A target reference alone does not prove a successful bind |

[Core validation](../src/blender_mcp_studio/modifier_capture.py) checks object coverage, order, references to the scene graph, interface inputs, ends of links, pin groups and cache fields. The members of external collections that were not expanded cannot be checked independently. Node records can be reused by later stages. This round only expands node trees that geometry node modifiers refer to. Materials, shaders and external resources were not analyzed.

## Local acceptance

macOS, Python 3.12.4, Blender 5.3.1. An own fixture creates projects in a temporary folder. The Surface Deform bind and refresh of the view layer only happen while preparing the sample, and the collector creates no bind. The offline test compares the bytes of the original, and the active test compares frame and bake state before and after the capture.

| Case | Measured result |
|---|---|
| D12 | The outer skirt is bound to the simulated skirt, whose waist group has 8 vertices with positive weight, with 7 quality steps and a mass of 0.4. Self collision is on. Only one of two colliders is in the given collection. The point cache ends at frame 81, is not baked, and no bake was started |
| D14 | Two objects share one generator and one nested group. The interface default for size is 1.5, and the modifiers store 2.0 and 0.0. Both levels have three links each, and the node group records of active and offline capture agree |

The stack order of Mirror, Array, Solidify, Subdivision, Bevel, Armature, Lattice, Curve, Shrinkwrap and Boolean was also verified, with spot checks of the array count, switches and the Boolean target. Altered indices, collision candidates out of range, missing inputs, broken links and missing node groups were refused. Rerun with this command.

```sh
STUDIO_TEST_BLENDER=/Applications/Blender.app/Contents/MacOS/Blender .venv/bin/python -m unittest discover -s tests -p test_modifier_capture.py -v
```

The active path uses an isolated background Blender with a test bridge. Not measured: third-party graphical add-ons, the branch for input storage of older Blender versions, other operating systems, complex production node trees and baked external caches. Accepting the settings does not verify how well the cloth moves.

Source code and separate wheel each passed 153 Python tests, 7 of them dedicated. The CLI and stdio restart of the package passed. TypeScript passed 4 and skipped 1, and Python MCP passed 5.
