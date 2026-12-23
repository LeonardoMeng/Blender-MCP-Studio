# P1-D.2: Scenes, collections, objects and data blocks

Python 0.3.0a12 passed its dedicated local acceptance on macOS with Python 3.12.4 and Blender 5.3.1. The authorization and process boundaries of [D.1](P1-D.1.md) apply. Only an internal Python interface is offered. There are still three public MCP tools, and scene_summary keeps returning a summary.

## Two paths

- Offline, call background.offline(path, target, allowed=authorization check, trusted=True, level="structure"). It only handles trusted, self-contained projects that were explicitly authorized. The unique target is found by name in the copy. With None as target, the active scene after opening is read. When a scene that is not active is captured, its first view layer is the context of the report, and the graph records every layer. The default summary mode still only checks the active scene.
- For the active path, call await bridge.scene(target, level="structure"). A trusted upstream has to offer a fixed get_scene_structure without arguments that returns one piece of JSON text. Inside Blender it can call active(session_id) of the [collector](../src/blender_mcp_studio/_blender_structure.py), with the session identifier managed by the host. Both observations have to agree and match the target. If the upstream only supports summaries, reads differing states or exceeds the limit, the request is refused. Studio sends no arbitrary code and does not switch the user's scene.
- Both paths use the same [structure validation](../src/blender_mcp_studio/structure.py). Each response of the active path is limited to 1 MiB, and so are the combined logs of the offline path. There is no paging, so a capture over the limit has to be planned with a different scope. coverage stays partial, and fields that were not measured should not be taken as absent.

## How to read the structure

graph.sceneId points to the scene. nodes registers data by its ID within the source, and edges holds directed relationships. A data block is located by type, library path and name, and the master collection of a scene also by its scene. View layers are located by scene and index. Queries must keep the source version, or the session and snapshot identity, along with it. After renaming, reordering, or across projects or versions, identity must not be inferred from this ID alone.

| Question | How to query |
|---|---|
| Which objects does the scene reach directly | Take reachable from sceneId. Objects in an instanced collection may only appear as references |
| Which collections is an object in | Look up member by target ID and rebuild the hierarchy through child. Instance references are found through instance |
| Which objects share resources | Look up data and material by target. Objects keep their local matrix, and parent states the parent type and the bone it hangs on |
| Which dependencies can be traced | Follow the captured references to actions, node groups, images, library and override. Unrelated data in the project and all types of dependencies are not listed |
| Is the object visible | First check visibility of the view layer, then the excluded and hidden states of every collection path in paths. Outside a view layer, hidden and visible are null. The flag that disables rendering does not by itself prove whether the object appears in the final image |

## Acceptance record

| Case | Measured |
|---|---|
| D03 | Two own scenes share Cube. Both paths tell the scenes apart, and the object only in the second does not enter the first. Offline reading of a target that is not active left the source bytes unchanged. When the test bridge switched scenes between two reads, the result was refused |
| D05 | Two objects have different local matrices and share a mesh and a material. The object and the mesh both named Cube have different IDs. References to parents, collection instances, armature, action, node group and image were checked |
| D06 | Cube sits in two collections. Two memberships and one reachability from the scene are kept |
| D07 | The copy is hidden in the first layer and does not enter the second because its collection is excluded. The render flag was checked independently |

Incomplete view layer records, collection paths, invalid input and an upstream that only supports summaries were also tested. Rerun with this command.

```sh
STUDIO_TEST_BLENDER=/Applications/Blender.app/Contents/MacOS/Blender .venv/bin/python -m unittest discover -s tests -p test_structure.py -v
```

Source code and separate wheel each passed 132 Python tests, and the CLI and stdio restart of the package passed. TypeScript passed 4 and skipped 1, and Python MCP passed 5. The test bridge uses a separate background Blender, and only the test fixture switches scenes and refreshes view layers after creating samples. Not verified: an everyday graphical window, third-party structure bridges, real linked libraries and local overrides, other platforms and large projects. No geometry was measured and the database was not upgraded.
