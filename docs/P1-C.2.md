# P1-C.2: Scenes, nodes and component relationships

Python 0.3.0a5, macOS arm64, Python 3.12.4. Isolated local acceptance passed. Only the structure within a GLB is handled, and SQLite stays at schema 4. P1-C.3 had not started.

## Usage

```sh
studio-scan roots
studio-scan validate ROOT_ID "characters/shoes.glb" --structure
```

ROOT_ID is the ID of an authorized folder. To name a database, put the same --db argument before the subcommand. validate still runs the [P1-C.1 checks](P1-C.1.md) by default. With --structure, the structure analyzer reuses the checks, authorization, stable reading and protection of the right to run. Source files stay read-only.

Look at status, diagnostics and facts.graph in the JSON. With unresolved external URIs, unknown and verified structure within the source can be returned together. Unsupported extensions or animation targets leave diagnostics, and unknown targets are not guessed. When the checks find illegal references or cycles, or building the graph finds illegal transforms or exceeds the budget, no half graph is returned. The resource limits of the checks apply, and components plus relationships are limited to 50,000 by default.

## The structure report

- sha256 is of the whole source file. default_scene is the ID of the default scene, null if none is declared. Several scenes may refer to the same root node.
- components lists id, kind, locator and name of the objects within the source. Nodes store the source transform source_transform, local matrix local_matrix and static world matrix world_matrix. Matrices are column-major. The local matrix multiplies translation, rotation and scale, and the world matrix is the parent's world matrix times the local one. Trees that are in no scene keep their transform relative to their root too.
- links states directed relationships with source, target and the types of both ends, and via keeps the locator of the original reference. Follow root_node and parent_of to a node, then uses_mesh, has_primitive and uses_material to a material. Looking up the sources of uses_mesh in reverse finds other instances that share it.
- Texture slots of a material, textures, images and samplers are told apart. References from skin to joint, clip to channel and channel to target node are kept. For each mesh, the morph target locators of its first primitive identify the slots, and each primitive points to a slot with contributes_to and keeps its own source. Only relationships are expressed here.
- An ID within the source is determined by file digest, kind of resource and locator. A copy with the same bytes reuses the same IDs, and changed content gets new ones. Names, array positions and file locations cannot directly pass on the identity of a logical component. Logical versions confirmed otherwise can give a trusted stable identifier or human basis through the existing register_component interface.
- The structure report is printed by the command. The database only records the validation task and kind of result, and does not automatically register logical assets, components, assembly entities or approvals. Storing analysis runs and past reports is left to P1-C.7.

## Acceptance record

The [structure tests](../tests/test_scene_graph.py) use temporary libraries and own GLB files. The [package test](../tests/smoke_install.py) checks the CLI report and digest of the source file. The implementation is in the [scene graph module](../src/blender_mcp_studio/scene_graph.py).

| Case | Measured locally | Later scope |
|---|---|---|
| C03 shoes with the same name | One scene, two different nodes, one mesh, one primitive and one material. The two nodes are moved by −1 and +1 in X and lead to the same material | P1-C.3 checks geometry and instance statistics |
| C04 parent transforms | Two scenes share a parent chain of three levels. The parents have a rotation of 90 degrees around Z, scale and translation, and the leaf node has a world translation of (7, 4, 0). All 16 matrix elements match values calculated by hand, and a cycle was refused | Passed in the current scope |
| C13 reordered nodes | Identity is stable when the same content is queried again, and swapping nodes with the same name creates no automatic link. Two versions were registered in a temporary library through the existing storage interface. Reuse without a basis was refused, and after confirmation by a person and reopening, old records can be queried | P1-C.7 repeats it with automatic persistence and history |
| Other boundaries | Shared texture slots, morph targets, skin joints, animation channels, withdrawal, invalid transforms, error locations and stopping by budget passed | Windows, Linux and large real models were not measured |

64 Python tests passed each for source and separate wheel, 8 of them on structure. The CLI and stdio restart of the package passed. TypeScript passed 4 and skipped 1, and Python MCP passed 5, covering reading each other's data. MCP still has the original three read-only tools.
