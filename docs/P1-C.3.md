# P1-C.3: Static geometry and space of a GLB

Python 0.3.0a6, macOS arm64, Python 3.12.4. Local acceptance passed on isolated samples. SQLite stays at schema 4, and P1-C.4 had not started.

## Usage

```sh
studio-scan roots
studio-scan validate ROOT_ID "characters/model.glb" --geometry
```

Use the ID of an authorized root and a relative path. To name a database, put the same --db argument before the subcommand. The option includes the [structure graph](P1-C.2.md) and uses the same authorization, lease, stability of source files and limits as the checks. The existing validate, --structure, scan and MCP interfaces behave as before. The report is printed by the command, and the database only records the task and kind of result.

## Reading the results

First check status and diagnostics at the top level, then read facts.geometry. IDs link to the components, source locations, original transforms and local and world matrices in facts.graph.

| Field | What it counts |
|---|---|
| resources | Every mesh in the file once, including resources in no scene |
| meshes | counts, primitives as parts and the local bounding box local_bounds of each mesh |
| instances | Every node that refers to a mesh and its world_bounds, keeping the original mesh ID |
| scenes | Instance IDs, counts and the merged world bounding box of the nodes the scene can reach. Several scenes are counted separately |

- Vertices are the sum of attribute entries per primitive, without welding in space. Different primitives that refer to the same accessor count separately. Indices are the entries of the index accessor, 0 for primitives without indices. Normal, tangent, UV and color channels are registered as declared, which does not mean that the quality of their data was verified.
- Topology is counted by index entries first, and by vertices without indices. Separate triangles have three elements per face, and strips and fans the number of elements minus two, keeping degenerate faces. Points and lines contribute no triangles. Illegal topology gets no invented counts.
- Coordinates use the right-handed system of glTF, Y up, in metres. The bounding box records minimum, maximum, size and center of the box. It is calculated from all POSITION entries, including vertices no index uses. The world bounding box applies the node's world matrix to every vertex before taking extremes. Only the static base geometry is measured, without skinning, morph weights or animation.
- Embedded float32 VEC3, interleaved strides, accessor offsets and sparse overrides of positions are supported. Missing positions, unavailable external data, unsupported compression and non-finite values record their reason. If something cannot be measured completely, the bounding box concerned is null, while trusted primitives and declared counts are kept. Quantized integer positions, values of sparse primitive indices and the extension for GPU instances are not supported yet. External URIs are not resolved.
- The [geometry reader](../src/blender_mcp_studio/geometry.py) reads at most 1,024 records per batch. The work per primitive is the number of vertices times one plus the number of referring nodes, limited to 8 million in total. Walking scenes is limited to 250,000 nodes in total, with the cooperative budget of 10 seconds. Going over returns skipped without unfinished geometry summaries.

## Acceptance record

The [11 geometry tests](../tests/test_geometry.py) use own temporary samples. The package command checked C01 to C03 separately, and source files stayed the same in bytes.

| Case | Measured |
|---|---|
| C01 indexed cube | 8 vertices, 36 indices, 12 triangles, range [-1, 1] on each axis, centered on the origin |
| C02 non-uniform scale | Local size 2×2×2, world size after scaling 4×6×8 |
| C03 shared mesh | Two shoes with the same name share a mesh and a material. The resource has 12 faces, the scene with two instances 24, and another scene that refers to only one node 12 |
| Other boundaries | Rotated triangle, parent translation, seven topologies, interleaved and sparse data, external dependencies, partly missing data, non-finite values, the instance extension and stopping by budget passed |

75 Python tests passed each for source and separate wheel, and the CLI and stdio restart of the package passed. TypeScript passed 4 and skipped 1, and Python MCP passed 5, covering reading each other's data.

An additional local sample is a GLB of 2,400,412 bytes with 200,001 vertices and two node instances. The CLI of the separate package took about 0.433, 0.427 and 0.448 seconds in a row, with a median of 0.433 seconds including process start and reading. The standard library stays, without NumPy as a new dependency. The sample is made of repeated triangles and allows no conclusion about real, complex characters. Windows, Linux and large real assets were not measured.
