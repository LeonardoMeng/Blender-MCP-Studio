# P1-D.6: Materials, shader nodes and external resources

Python 0.3.0a16. It reuses the [scene identity of D.2](P1-D.2.md) and the [node structure of D.5](P1-D.5.md). Capture is read-only. No paths are replaced, no nodes rewired and no resources repaired. This is still an internal Python interface, and the public MCP tools and SQLite schema 5 do not change.

## Entry points and authorization

- The offline entry is `background.offline(path, target, allowed=check, trusted=True, level="materials", dependency_allowed=permit)`. check verifies the authorization of the project, and permit decides for each absolute path, resolved from the original location, whether it may be read. An allowlist of normalized paths confirmed in advance is recommended. Without permit, no external file is checked.
- The active entry is `await bridge.scene(target, level="materials")`. A trusted host offers get_scene_materials without arguments, which returns the text of active(session_id) of the [collector](../src/blender_mcp_studio/_blender_materials.py). Both observations have to agree. The client never opens external files by paths the upstream gives.
- The [dependency checker](../src/blender_mcp_studio/material_capture.py) resolves Blender's double-slash relative references only from the original project location. Linked data is traced back layer by layer through the library it belongs to, and absolute paths are checked for authorization directly. Without authorization, not even the existence of a file is probed. Symbolic links are refused at every segment, and file identity, authorization while reading and authorization before returning are checked again. Checking a single external file is limited to 256 MiB.
- The authorization callback only covers Studio's dependency check. Blender may resolve links on its own when it opens a file. The limit of [D.1](P1-D.1.md) to trusted, self-contained projects still applies, and missing files are tested with controlled temporary samples. This entry offers no sandbox at the operating system level and must not be used for projects of unknown origin. Linked content that cannot be loaded in the temporary copy stays unmeasured, and a readable original does not prove that the copy loaded that data.

## Reading the report

materials.objects records the index of material slots, kind of link, material ID and UV layers for each object of the target scene. materials.materials holds material properties, output nodes and hints of drivers. materials.trees identifies an embedded root tree by material ID and a shared definition by node group ID. Socket values of group instances are kept apart from interface defaults. Outputs, UV nodes and textures are traced through links, node names and socket identifiers. For drivers only property path, index and mute state are read.

materials.resources lists data blocks visible in the whole file and may contain items the target scene does not use. It records images, linked libraries, fonts, sounds, CacheFile, Alembic, VDB, mesh caches and point caches with references on disk. Textures are looked up by image.id in the nodes. Sequences, UDIM tiles and cache folders are not expanded. Without a path or a basis to resolve it, the state stays unknown.

| State | Meaning |
|---|---|
| packed | Embedded in the project. SHA-256 is recorded when a single readable packed item is no larger than 32 MiB |
| unchecked | A check was not requested, the path is unclear, or more work is needed, such as expanding a sequence |
| unauthorized | The path was not authorized or permission to read was withdrawn. No digest is given |
| missing | Authorized, but not found when checked at the original base location |
| read_error | Authorized, but the check of type, link, access or stable reading failed |
| available | Authorized, read stably with SHA-256 recorded. The effect on shading was not verified |

## Local acceptance

macOS, Python 3.12.4, Blender 5.3.1. The test fixture creates a temporary project whose bytes are identical before and after the offline capture. The active path uses a separate background Blender with a test bridge.

| ID | Measured result |
|---|---|
| D15 | Two materials keep their own output nodes and driver hints. The shared fabric node group has four links, and the parameters of its instances are 0.25 and 0.75. The fabric UV layer and the digest of the embedded texture can be traced |
| D16 | After saving, a relative texture and an absolute linked library were deleted, and both were confirmed missing. Another relative texture was unauthorized, and a folder with the name of a file reported a read error. The digest of a valid texture that only exists in the original project folder matches an independent calculation |

Also verified: external files are not read by default, a folder is not entered when authorization is refused, relative resolution from the owning library, refusal of symbolic links, clearing of digests after withdrawal and refusal of incomplete reports. Rerun with this command.

```sh
STUDIO_TEST_BLENDER=/Applications/Blender.app/Contents/MacOS/Blender .venv/bin/python -m unittest discover -s tests -p test_material_capture.py -v
```

Fonts, sounds, Alembic, VDB, external simulation caches and real projects with several layers of links were not measured type by type. Other operating systems, third-party graphical add-ons and large scenes over the 1 MiB capture limit were not verified.

Source code and separate wheel each passed 160 Python tests, 7 of them dedicated. The CLI and stdio restart of the package passed. TypeScript passed 4 and skipped 1, and Python MCP passed 5.
