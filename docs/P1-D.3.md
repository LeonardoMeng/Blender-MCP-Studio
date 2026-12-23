# P1-D.3: Original geometry and evaluated results

Python 0.3.0a13. The [execution boundaries of D.1](P1-D.1.md) and the [structural identity of D.2](P1-D.2.md) apply. One mesh object, named explicitly, is observed at a time, and the result holds the scene graph, the measuring conditions and geometry. SQLite stays at schema 5, and nothing is written to the analysis history.

## Internal Python entry points

- Offline, call `background.offline(path, target, allowed=check, trusted=True, level="geometry", object_name="Sample", frame=12, view_layer="Second layer")`. Only trusted, self-contained projects are handled. check keeps verifying the authorization of the file. Switching scene, choosing a view layer and setting the frame only happen in the background copy. When frame or view layer is omitted, the actual context is recorded.
- For the active scene, call `await bridge.scene(target, level="geometry", object_name="Sample")`. A trusted host has to offer the fixed tool get_scene_geometry, which takes object_name and returns the text of active(session_id, object_name) of the [collector](../src/blender_mcp_studio/_blender_geometry.py). Only the current scene, view layer and frame are read, and both responses have to agree. No public MCP tool was added.
- The capture is refused when the target name is ambiguous, is not a mesh, is being edited, is excluded from the view layer, cannot be evaluated or exceeds the existing limits. [Response validation](../src/blender_mcp_studio/mesh_capture.py) checks source, measuring conditions, counts, matrices and bounding boxes. Coverage is still partial.

## What is measured

| Field | Meaning |
|---|---|
| objectId, source.meshId | The object and source mesh in the scene graph, with identity limited to the snapshot |
| source | Counts and local bounding box of the original mesh, names of vertex groups and shape keys. basis holds the channel matrix. With an ordinary object parent, localMatrix is parentInverse times basis, without object constraints |
| evaluated | The temporary mesh and world matrix from the current viewport dependency graph. The world bounding box aligned to the axes is computed after converting every vertex, and the temporary mesh is released afterwards |
| modifiers, constraints | Order of modifiers with viewport and render switches. Names, types and influence of constraints, with the name and library path of a single target where readable |
| unitSystem, metersPerUnit | Values keep Blender's native units with XYZ coordinates and Z up. Multiply physical lengths by the unit scale to get metres. Without defined units the scale is null |

For both meshes, the numbers of vertices, edges, polygons and triangles are recorded, plus names of UV layers and name, type and domain of color attributes. An empty mesh has a null bounding box. Correspondence of vertices stays unknown. Exports still use the independent measurement of P1-C. Not covered are render evaluation, the full timeline, expansion of non-mesh instances, the special transforms of bone parents and complete analysis of constraint dependencies.

## Local acceptance

macOS, Python 3.12.4, Blender 5.3.1. The own sample was saved in a temporary folder, with a default scene on disk that differs from the target scene. After the offline capture the original file was identical in bytes. Counts matched exactly. The absolute tolerance for bounding boxes is 0.00001 Blender units, and the report keeps the actual floating point values.

| ID | Result |
|---|---|
| D08 | A quad goes through Mirror and one level of Simple subdivision, with Solidify disabled in the viewport. Vertices, edges, faces and triangles go from 4, 4, 1, 2 to 18, 24, 8, 16. The local size goes from (2,2,0) to (6,2,0). Modifier order, attributes, groups, shape keys and unit scale were verified |
| D09 | The parent is moved by 10 in X, the source has a local translation of (2,3,1), and the object is scaled by 2 in X. A Copy Location constraint only acts on Y. In the second view layer at frame 12 the world translation is (12,9,1) and the world bounding box runs from (6,9,1) to (18,11,1). The isolated active bridge read Y as 5 at frame 1 |

Non-mesh objects, missing objects, wrong frames and view layers, and damaged counts and matrices were also tested. Rerun with this command.

```sh
STUDIO_TEST_BLENDER=/Applications/Blender.app/Contents/MacOS/Blender .venv/bin/python -m unittest discover -s tests -p test_mesh_capture.py -v
```

The active path uses a background Blender with a test bridge. Third-party graphical add-ons, other platforms and large production projects were not verified.

Source code and separate wheel each passed 138 Python tests, and the CLI and stdio restart of the package passed. TypeScript passed 4 and skipped 1, and Python MCP passed 5.
