# P1-D.8: Snapshots, persistence and links across formats

Dedicated local acceptance passed on macOS with Blender 5.3.1. P1-D now stands at 23 of 24, with D24 and five kinds of real finished assets left to D.9. Only a local CLI was added, and the public MCP tools were not extended.

## How to use it

After installing 0.3.0a18, work in one database. In a source environment, python -m blender_mcp_studio.scene_cli can replace studio-scenes. Replace the path, snapshot ID and the ID of a completed GLB analysis run in the example with real values.

```sh
studio-scenes --db demo.db capture /absolute/scene.blend --trusted --scene Scene --level geometry --object Cube --frame 12
studio-scenes --db demo.db active --scene Scene --level structure
studio-scenes --db demo.db history
studio-scenes --db demo.db report SNAPSHOT_ID
studio-scenes --db demo.db confirm-export SNAPSHOT_ID RUN_ID --reason 'export record checked'
studio-scenes --db demo.db sources RUN_ID
studio-scenes --db demo.db compare SNAPSHOT_ID RUN_ID
```

Only open projects you trust. The background Blender has no sandbox at the operating system level. Passing --allow-file with an absolute path, repeatedly if needed, authorizes checking the digest of external files and cannot limit what Blender itself accesses. Paths and reports in the database should be protected as private local data.

## Identity and reuse

- capture_sessions records connection, capture path and Blender version. scene_snapshots stores observation conditions and report. The view analysis_inputs tells file digests and snapshot IDs apart and keeps using the existing GLB analysis records.
- Every capture of the active scene stands alone. It is linked to an offline baseline only when --baseline and --allow-baseline are given explicitly and project path and digest on disk check out. After a background script changes data in Blender, is_dirty may still be false. The saved flag is only a hint, and missing information is recorded as unknown. A snapshot cannot restore a full editing session.
- dependency_records stores evidence of dependencies. Offline capture creates a new snapshot by default. --reuse rechecks the recorded dependencies for equal path, content, version and capture conditions, and a hit returns the original ID with reused=true. When something is missing, no longer authorized or has a changed digest, nothing is reused. Coverage of the report is still limited to the resources the collector really found.
- derivation_links records a link between snapshot and GLB analysis run confirmed by a person, with operator, time, reason and optional export settings (--settings takes a JSON object). Create the target run with studio-scan analyze first. The comparison marks source controls that cannot be verified in the export, and does not allow the conclusion that controls are equivalent or lost.

## Upgrading from schema 5 and rolling back

1. Stop other processes that read or write, and back up the database, its WAL/SHM files and the review folder separately.
2. When studio-library, studio-scan or studio-scenes first opens a schema 5 library, it creates a backup named .v5-<uuid>.bak in the same folder and then upgrades to schema 6 in a transaction. Afterwards check past reports, component bindings, foreign keys and integrity.
3. To go back, close connections, keep the new library, copy the backup from before the upgrade to a new path, open the copy with version 0.3.0a17 for schema 5 and check the matching review folder. Do not simply lower user_version. The old backup does not contain records added after the upgrade.

## Acceptance record

tests/test_snapshots.py verifies the following in temporary libraries and isolated Blender processes.

| Case | Local result |
|---|---|
| D19 | A new unsaved project and a project edited again after saving each create a snapshot, and wrong or changed baselines are refused. Active data comes from a test script, without a joint test of two clients |
| D20 | The same project records different evaluated results at frames 1 and 12, results are not mixed when conditions change, and repeated requests can reuse and query the report |
| D21 | A baked GLB was really exported. After confirmation by a person and reopening the database it can be looked up and compared, and an unrelated file with the same name was not linked |
| D22 | With the project content unchanged, image, linked library and cache file were replaced one by one. None gave a false hit, and past evidence was kept. The cache uses a disabled modifier and a placeholder file, so only invalidation by dependency is verified |
| Migration and atomicity | Verified were keeping the history of schema 5, reopening, rollback after a failure, restoring the backup and an interrupted snapshot commit. The recovery test simulates schema 5 with the old set of migrations |
