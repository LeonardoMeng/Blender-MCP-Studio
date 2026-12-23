# P1-C.4: Skeletons, skinning and morph targets

Python 0.3.0a7, macOS arm64, Python 3.12.4. Local acceptance passed with temporary libraries and own GLB files. SQLite stays at schema 4. P1-C.5 had not started.

## Local usage

```sh
studio-scan roots
studio-scan validate ROOT_ID "characters/character.glb" --rig
```

Use the ID of an authorized folder and a path relative to the root. To name a database, put the same --db argument before the subcommand. --rig includes the structure graph automatically, and --geometry can be added for static geometry. Existing commands do not run the rig analysis by default. The report is printed by the command, and only the task and kind of result are written to the local index. MCP tools and source files do not change.

## How to check the report

Check status and diagnostics at the top level, then look at facts.rig. Component IDs lead back to source location and name in facts.graph. Node and vertex indices start at 0 and are only valid within the source file or primitive concerned.

- skins lists skins in source order. In joints, slot is the position in the joint array and node the node index. parent_joint is the nearest joint ancestor. Ordinary nodes take part in transforms and add no joint depth. local_matrix is relative to the direct parent node, and world_matrix is the static world matrix. depth counts from 0 at the joint root, and chain_length_m sums the path in world space from the root to the node, including ordinary nodes in between. branches and tips give branch and end nodes.
- The explicit matrices of inverse_bind are ordered by slot. If the source omits them, this is marked implicit_identity. With unknown external data or a wrong format, the joint hierarchy is kept and the state of the matrices reported separately. shared_joints is recognized by one node being referred to by several skins, and names play no part.
- bindings explains each primitive by combination of node, mesh and skin. vertex_influences counts different joints with positive weight per vertex. joint_coverage counts covered vertices by the slots of that skin. If a vertex refers to the same joint more than once, it counts once. positive_weights gives minimum, maximum, mean and number over all entries with positive weight. float32 and normalized unsigned 8 and 16 bit integer weights are supported.
- zero_vertices lists vertices without positive weight. When the sum of weights differs from 1 by more than 0.0001, non_unit gives the vertex and the measured sum. The measurements are kept, the top level is marked invalid and the CLI returns 1. Source files are not repaired automatically.
- morphs keeps optional name, default weight, node override, static effective value and the IDs of weights channels pointing to the node, by mesh and target slot. Targets with equal names are located separately. Without a default, zero is used. Animation sampling and interpolation are left to P1-C.6.
- All displacements are measured at unit target weight, without node weights, animation or skinning. affected counts vertex entries whose POSITION moves by more than 0.000001 metres, summed over primitives. affected_bounds is the local bounding box of affected vertices before deformation, and max_displacement_m the largest displacement. If only normals or tangents change, the number of affected positions is zero. The name of a target proves neither the meaning of an expression, a body part nor that clothes fit.

## Acceptance results

See the [implementation](../src/blender_mcp_studio/rig.py), the [dedicated tests](../tests/test_rig.py) and the [package check](../tests/smoke_install.py).

| ID | Local result |
|---|---|
| C05 | Three joints with an ordinary node in between, joint order 3, 0, 2 and depths 2, 0, 1. The chain to the tip is 6 metres long, and the three inverse bind matrices match their slots |
| C06 | Three vertices with weights of 0.25 and 0.75, zero weights and a sum of 0.5 are influenced by 2, 0 and 1 joints. The problems lead to vertices 1 and 2 |
| C07 | With separate meshes, body and skirt only share the hip node. One mesh with two skins of different order was also tested, each explained by its own slots |
| C08 | Attached chains with equal names share a mount. The two tips have different identities, with path lengths of 2 and 4 metres |
| C09 | Two morph slots with equal names are independent. The first affects 2 vertices with a largest displacement of 5 metres. Defaults and overrides of the two instances are kept apart, and only one instance is linked to the animation channel |

86 Python tests passed each for source and separate wheel, 11 of them dedicated. The CLI and stdio restart of the package passed. In a separate check of --rig --geometry, the normal and the faulty sample exited with 0 and 1, and the file bytes did not change. TypeScript passed 4 and skipped 1, and Python MCP passed 5, covering reading each other's data.

## Limits

The resource and time limits of the checks apply. At most 8 pairs of JOINTS and WEIGHTS per primitive. The default budget for detailed results is 250,000 items, used up by vertices, joints, matrices, instance weights and report sections, and the computing budget is 4 million units. Going over returns skipped without an incomplete rig report. External and compressed data keep the existing reading limits. Windows, Linux and large real characters were not verified. It only describes structure and measurements within the source. It does not infer Blender controllers and does no rebinding, cloth simulation or fitting of expressions.
