# P1-C.7: Schema 5, persistence and final acceptance of P1-C

Python 0.3.0a10, macOS arm64, Python 3.12.4. C01 to C20 passed local acceptance. P1-D had not started.

## Usage

The local CLI shares the library of studio-library. Try it in a test library first, and put the same `--db /path/to/studio.db` before every subcommand. Keep the database outside the asset folders. Existing authorizations are listed by roots. Replace ROOT_ID, RUN_ID and RECORD_ID in the examples with real output.

```sh
studio-scan roots
studio-scan analyze ROOT_ID "characters/shoes.glb"
studio-scan history
studio-scan report RUN_ID
studio-scan bind RUN_ID shoes shoes-v1 --name "Shoes" --reason "source and version checked"
studio-scan trace RECORD_ID
```

1. scan keeps scanning folders and caching basics, and validate still prints a temporary report by its options. analyze explicitly analyzes one authorized GLB with structure, geometry, rig, materials and animation. The results are stored locally. The operation records content and location of a stable file and does not confirm other paths as missing. Source files do not change.
2. The id printed by analyze is the ID of this run, and result_id that of the shared result. history lists all attempts. report takes a run ID and returns the full JSON, settings, content digest, source and confirmed bindings of that location. It can still be read offline. A report may contain local paths and original URIs, so check it before sharing. Withdrawal stops further reading of the source and does not delete local history.
3. bind only serves the user's confirmation of what something belongs to. shoes and shoes-v1 are a logical asset ID and a version ID, unique in the whole library, that you choose. A new asset needs --name. When another analysis yields a new version, use `bind NEW_RUN shoes shoes-v2 --previous shoes-v1 --reason "source of the new version checked"`. The content of an old version cannot be replaced. Confirming does not mean approving. Component identity is not carried over between versions automatically.
4. bind returns records, which maps component IDs within the report's source to record IDs of that logical version. trace takes a record ID and returns component, relationships, version, digest, and current and past locations. is_source marks which location was confirmed. Follow target in links to trace further. evidence_reports lists the confirmed results and locations of the version separately. report_run points to the run in which that location first obtained this result, including cache hits, and can be used to get the original measurements. ordinal is the index in graph.components. Equal ends and relationship type are only recorded once in the logical relationship table, and detailed slots and reference paths stay in the original report.

## Storage and meaning of failures

See the [schema definition](../src/blender_mcp_studio/schema_v5.py) and [publication and queries](../src/blender_mcp_studio/archive.py).

| Object | Purpose |
|---|---|
| analysis_runs, analysis_history | Each attempt reuses lease, time and task state of scan_runs and also records input, location, analyzer, settings and reuse flag |
| analysis_results | Stores the whole report and its quality level. Only valid can be hit directly by content digest, analyzer version and digest of settings, with at most one valid result per key |
| analysis_components | Indexes ID, type, locator and order of components within the source per report. Measurements can be kept without confirmed identity |
| analysis_bindings, component_evidence | Explicit links between result, asset version, concrete location and basis of confirmation. Component evidence is queried by type and locator within a version and does not spread reviews across assets |

Different paths with equal content can share a full measurement. A changed analyzer or changed settings give new results, and history is not overwritten. After an upgrade, a new run ID can be bound to the original version again, and existing logical component IDs and human annotations do not change. observations keeps one measurement reference per version and result, with the actual data in the shared report. When changing the analysis logic, update the analyzer version or archive.REVISION.

A repeated request on the same root may return active, and across roots a lock on content and settings coordinates. When a valid result is hit, reused is 1, and the file is still checked again. Reports that are unresolved, unsupported, invalid or over budget are marked partial and exit with 1. Requesting again recomputes them, and partial reports with exactly equal content share storage. Only valid reports, and unknown or unsupported ones with a structure graph, can be bound explicitly. invalid, skipped and reports without a graph cannot.

Digest and parsing are calculated outside write transactions. The digest is rechecked before publishing, and root, path state, authorization and right to run are checked again within the transaction. Report, component index, run reference and completion of the task are committed atomically. Cancellation, withdrawal, a changed source, an expired lease, a database failure or a crash must never leave half a published result. File observations committed earlier may stay. After a crash, wait 60 seconds from the last renewal by default, then submit the task on the same root again to take over.

## Upgrading from schema 4 and rolling back

Stop other writes, save the review folder separately and practice on a copy of the database first. When the new version first opens a schema 4 file, it creates `original name.v4-random.bak` in the same folder, then adds tables and checks foreign keys and integrity. A failure rolls back, and a library already at schema 5 is not migrated again.

To go back, close connections, save the schema 5 library and logs, and copy the schema 4 snapshot to a new empty path. Check sources, authorizations and reviews with the old program and the matching review folder. Keep records added after the upgrade separately. Do not change the version number or open the only old snapshot with the new program.

In a local exercise, the schema 4 program created and scanned a temporary library. The new version upgraded it to 5, and after binding, the node of the right shoe led to mesh, primitive, material and confirmed source in turn. The old program reopened a copy of the snapshot, and unchanged files hit the incremental cache. After upgrade and recovery, integrity was ok and foreign keys had no problems. An SQL failure injected at the end of the migration verified rollback and retry, keeping original old reviews, folder authorizations and the basic cache. No real user library was touched.

## Acceptance evidence

All of the following passed. Input, measuring rules and details of the own samples are in the linked tests and the documents of each stage. The analyzer combination is glb-geometry-rig-materials-animations-1@1, and C18 simulates a changed revision. Integers, identities and relationships are compared exactly, and rotation matrices with unittest's default approximate assertion.

| Case | Sample and measured result |
|---|---|
| [C01](../tests/test_geometry.py) | Cube with 8 vertices, 36 indices, 12 faces, range [-1,1] on all three axes |
| C02 | 2×2×2 before scaling, world size 4×6×8 |
| C03 | Two nodes with the same name share a mesh and a material, 12 faces as a resource and 24 for two instances |
| [C04](../tests/test_scene_graph.py) | The leaf node of three levels of transforms is at (7,4,0), 16 matrix elements match values calculated by hand, and a cycle is refused |
| [C05](../tests/test_rig.py) | Three joints with depths 2, 0, 1, a chain of 6 metres to the tip and correct order of inverse bind matrices |
| C06 | 2, 0 and 1 effective influences, with the problems at vertices 1 and 2 |
| C07 | Body and skirt only share the hip joint |
| C08 | Tips of attached chains with equal names are independent, with chain lengths of 2 and 4 metres |
| C09 | Morph slots with equal names are separate. The first affects 2 vertices with a largest displacement of 5 metres, with correct node overrides and link to the animation |
| [C10](../tests/test_materials.py) | Three material slots and two image sources share one content digest of a 2×3 PNG |
| [C11](../tests/test_animations.py) | Two clips with the same name last 3 and 3.5 seconds, and uneven time series are kept |
| C12 | Rotation and a two-slot expression are located separately, and cubic spline tangents do not count into the two weight keys |
| [C13](../tests/test_archive.py) | After reordering, old and new components are not merged automatically, and history and source can be queried after the old location ended |
| [C14](../tests/test_materials.py) | Neither the external file nor HTTPS was accessed, and unresolved dependencies are kept |
| [C15](../tests/test_preflight.py) | Unsupported Draco is marked unsupported, keeping the version |
| C16 | Truncation, out of range and wrong stride are marked invalid, and the valid file after them works |
| [C17](../tests/test_archive.py) | After a restart with parsing disabled, results are still reused, and binding again adds no components, relationships or measurements. Two roots at once parse only once |
| C18 | After an analyzer upgrade both results can be queried, with component identity and original reviews unchanged. Changed settings get their own record |
| C19 | Injected write failures, a child process killed while publishing, withdrawal, expiry and changes published nothing half-finished, and after taking over and retrying only one valid result exists |
| C20 | Two assets share a report, with logical component IDs, sources and reviews independent. A failed binding rolls back as a whole |

120 Python tests passed each for source and separate wheel, 13 of them on persistence. Reuse across processes by the package CLI and the stdio restart passed. TypeScript passed 4 and skipped 1, and Python MCP passed 5, covering reading each other's data. The three read-only MCP tools did not change. Windows, Linux, large real assets and deep analysis with two clients were not measured, and P1 as a whole has not been accepted.
