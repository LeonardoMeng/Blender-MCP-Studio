# P1-C.5: Materials, textures and dependencies

Python 0.3.0a8, macOS arm64, Python 3.12.4. Isolated local acceptance passed. SQLite stays at schema 4, and P1-C.6 had not started.

## Usage

```sh
studio-scan roots
studio-scan validate ROOT_ID "characters/character.glb" --materials
```

Use the ID of an authorized folder and a relative path. To name a database, put the same --db argument before the subcommand. --materials includes the structure graph automatically and can be combined with --geometry and --rig. The default checks, incremental scans and the three read-only MCP tools behave as before.

First check status and diagnostics at the top level, then look at facts.materials. Component IDs and the uses_material relationship in facts.graph lead from a primitive to these records.

| Field | Content |
|---|---|
| materials | Base color, metallic, roughness, emission, transparency mode and cutoff, double-sided setting. declared lists the original fields, and basic parameters that were not declared are reported with the defaults of the format |
| materials[].slots | Slots for base color, metallic-roughness, normal, occlusion and emission. Texture ID, original UV set, UV set chosen after the transform, normal scale and occlusion strength are kept |
| textures | Texture ID, image ID, sampler ID and names of extensions. Without an explicit sampler its ID is null |
| images | Image ID, location within the source, embedded or external URI, declared format and SHA-256 if available |
| contents | Keyed by SHA-256 of the image file bytes, with byte count, recognized format, width, height and state. The same picture in different encodings may have different digests |

## Boundaries

- The parameters above are supported for KHR_texture_transform, KHR_materials_unlit and KHR_materials_emissive_strength. For other extensions mostly the name is kept, and required extensions that are unsupported report unsupported. UV records reflect what the material declares. Whether each mesh really has that UV set was not checked.
- Embedded bufferView images and Base64 data URIs are only parsed with --materials. Images are deduplicated by the bytes of the encoded image file, without GLB padding and Base64 wrapping. Different images in the source keep their own IDs. Deduplication is limited to the report and nothing is written to the long-term library automatically.
- For PNG, IHDR and CRC of the header are checked, and for JPEG the frame header is read. At most 1 MiB of header is kept, and the digest is calculated in chunks of 64 KiB. The default budget is 64 MiB of image bytes in total, and a buffer range referred to repeatedly is only read once. Going over reports skipped. Only header and digest are measured and no pixels decoded, so there is no guarantee that the whole image can be rendered.
- External images and buffers are only kept as unresolved dependencies, and unknown does not mean that a file is lost. A report may contain local paths or URL parameters, so check it before sharing. If one image is faulty, other usable records are kept. With unresolved dependencies or errors at the top level, the CLI exits with 1.

## Local acceptance

The implementation is in the [material analysis module](../src/blender_mcp_studio/materials.py), and samples are in the [dedicated tests](../tests/test_materials.py).

| Case | Measured |
|---|---|
| C10 shared image | Two materials, three slots, two textures and two separate image IDs. The same 2×3 PNG, referred to by bufferView and Base64, has only one content record. The three choices of UV set are 1, 0 and 2 |
| C14 external references | Relative path, file URI and HTTPS URI are all kept as unknown. The test passes with opening files, creating sockets and resolving domains intercepted, and references between materials and textures can still be queried |
| Faults and budget | Illegal parameters, damaged headers, MIME conflicts, invalid Base64, unknown formats, external buffers, reuse of a buffer range and the byte budget are all tested |
| Package check | --materials --geometry --rig together read a 37×19 PNG and a progressive JPEG with matching size and digest. With an unresolved external texture added, measured results are kept, and the source file bytes do not change |

96 Python tests passed each for source and separate wheel, 10 of them on materials. The CLI and stdio restart passed. TypeScript passed 4 and skipped 1, and Python MCP passed 5, covering reading each other's data. No runtime dependency was added. Windows, Linux and large real assets were not measured.
