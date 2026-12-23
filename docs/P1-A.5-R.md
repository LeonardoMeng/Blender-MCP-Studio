# P1-A.5-R: Minimal refactoring for SQLite schema 3 and acceptance record

**0.3.0a2 passed local acceptance.** The baseline is schema 2 of P1-A. Following the [results of the five-case review](P1-A.5-REVIEW.md), this only handles persistent constraints, application rules and migration safety for R1 to R3. The schema number is the version of the project's database structure, unrelated to the version of the SQLite engine or the Python package.

This stage verifies rules with temporary databases, simulated observations, a controllable clock and separate connections. Walking real folders, watching files, scheduling scans and joint scanning tests with two clients are left to P1-B or later. The three read-only MCP tools and the human review entry stay.

## R1: Folder identity and authorization history

- **Database:** The root ID and the path first registered cannot be replaced. A normalized path is unique only among registrations that are not archived. Archiving keeps old locations, sources and authorization records. Every new authorization gets a new ID, and withdrawal records its time and reason. The first version only allows read permission.
- **Application:** A local operator authorizes explicitly. Normalize paths by the rules of the file system, and check escapes, symbolic links, directory junctions and available hints of device identity. Tell apart whether a registration is archived, a permission is valid and a folder is online. Equal paths do not prove the same device. When identity changes, pause. When information is missing, do not create a migration link automatically.
- **Linking again:** After the user confirms a move, register a new root with its own authorization, record where it came from and check locations by content. History can still be queried after the old folder's authorization is withdrawn. A new location cannot inherit the old authorization or unreviewed approvals. Being offline alone causes no withdrawal, archiving or deletion.
- **Withdrawal:** Check scope and current authorization again before opening each file. After withdrawal, stop reading and discard results in flight that are not committed. Writes, lease renewal and final confirmation all check the original authorization ID. A new authorization cannot revive an old task.

## R2: File observations, asset ownership and reviews

| Fact | What may happen automatically | Boundary that must be kept |
|---|---|---|
| The same digest appears at several locations | Share content and objective measurements made under equal conditions | Every location is kept separately. Ownership, license and approval are checked one by one |
| Content at one path changes from X to Y | In a short transaction, end the validity of X at the location and register Y | Without a confirmed business identity, it can be browsed as a separate candidate. Never create a predecessor link from path, file name or look alone |
| The path returns to X, or is renamed | Add location history and show hints of old events that apply | Past events are not rewritten. Showing them again does not restore a current approval |
| A trusted production record, verified external ID or human confirmation exists | Link logical asset and version by the evidence and keep the reason | Equal content is not forced to merge. Without a basis, a location may stay without a formal asset version |
| The file exists but is damaged or unreadable | Record that this run saw the path, and the stage that failed. Register content if a digest is available | With an unknown digest, do not invent content, claim that the old digest still holds or mistake it for missing. A new path keeps its trace in task errors and the temporary set of observations |

A candidate from an old review must lead to an exact location record and its validity. Before opening it, check current authorization, path and digest again. Results show technical measurement, visual rating, project adoption and permission to publish separately, and unclassified old events stay as they are. History and dependencies of missing files are kept by default. Deliberate cleanup will be designed separately.

## R3: Scan scope, concurrency and missing files

1. **Getting the right to run:** In a short transaction, tasks on the same root exclude each other. Repeating the same request with the same authorization returns the ID of the active task, and a conflicting request with another scope reports that the root is busy. Different roots can be analyzed in parallel. Freeze root, authorization version, recursion depth, include and exclude rules, file types, verification mode and analyzer version, and store a normalized snapshot and digest.
2. **Committing step by step:** Listing folders, computing digests and parsing happen outside write transactions. Existence and parse state of a file are independent. Commit verified results by file or small batch, and keep the task that last saw a path. Use a temporary set only for this run's comparison, and store changes, summaries and errors for the long term, not a full list from every run.
3. **Invalidation and recovery:** Every time the right to run is granted, assign a generation that only increases for that root. Every write checks root, task, executor, generation, lease, authorization and active state in the same transaction. Taking over an expired task first ends the old one, then creates a new one and lists files again. An old process may not renew, write or declare completion. Facts committed before an interruption are kept.
4. **Final confirmation:** Only with a complete listing, a clear scope, and original authorization and right to run still valid, end the validity of unseen locations within the scope and complete the task in one transaction. Candidates must have been valid when the task began and not replaced by a later observation. Excluded items do not count as missing. In the first version, any failure to list a subfolder, cancellation, offline state or withdrawal prevents confirming missing files for the whole run. A file that fails to parse does not make coverage incomplete.
5. **Separate states:** The task stage records preparing, discovering, checking and reconciling. The result records completed, partial, cancelled, failed or interrupted. Coverage, error count and reason for ending are recorded separately. A completion mark or parse success rate alone must not close past locations. Changed rules apply from the next run, and a narrower authorization applies at once.

## Smallest change from schema 2 to 3

Fields and constraints are in [schema_v3.py](../src/blender_mcp_studio/schema_v3.py). Existing structures are reused first.

| Object | Change | Key constraints |
|---|---|---|
| roots | Keeps ID, original path and last success, adds normalized path, identity hints, creation and archive time, and optional migration source | Global path uniqueness becomes uniqueness among valid registrations. Folder history is separate from access |
| root_authorizations (new) | Authorization ID, root ID, permission, scope, operator, times of authorization and withdrawal, reason | At most one valid read authorization per root. Authorization and task must share the root, and none is ever issued automatically |
| locations | Adds IDs of the first and last task that saw it, modification time, file identity hints and reason for invalidation | Keeps location ID, digest, validity and uniqueness of the current path. The tasks referred to must share the root. Modification time is only a filter |
| scan_runs | Adds authorization ID, scope snapshot and digest, mode, stage, coverage flag, heartbeat, lease expiry, executor, generation and reason for ending | Active tasks are unique per root. Generations are not reused, and coverage defaults to unconfirmed. Old records have no right to run |
| review_candidates (view) | Returns event, location ID, root, relative path, content digest, validity and a mark for the current record | Keeps separate periods of history. The mark only says that the registration has not ended, not that the file is online or approved |

Kept are blobs, assets, asset_versions, version_sources, components and relationships, observations, annotations, original old reviews and scan_errors. The application layer wraps registering observations, confirming identity and querying reviews in one place. No tables are added yet for every observation over time, for details of full scans or for inferred identity. Separate histories of identity suggestions and human decisions are assessed in P1-E, and versioned analysis results before P1-C.

## Accepting migration and recovery

| ID | Planned step | Pass condition |
|---|---|---|
| M1 | Back up the schema 2 database and original review folder, upgrade a copy, and create an empty library for comparison | The application identifier stays, and empty and upgraded libraries end with the same structure. A restart does not migrate again. Libraries of other applications and future schemas are refused |
| M2 | Handle the old unique path constraint and related foreign keys, and compare snapshots before and after | Migrations are appended, and published schemas 1 and 2 do not change. Affected tables are rebuilt where needed, keeping IDs, digests, sources, components, validity and original reviews in full. Foreign key and integrity checks pass |
| M3 | Use copies with old roots, past tasks, old reviews and conflicting normalized paths | Times, devices and task links without a basis stay unknown. Old roots are not authorized automatically, and old tasks take no part in deciding what is missing. Path conflicts name the original records and stop safely, and are never merged silently |
| M4 | Inject failures before changing structure, before copying data and before updating the version | The migration transaction rolls back, with the original schema and data still readable. Checks finish before the commit, and the schema number is updated within the successful transaction |
| M5 | Practice recovery on a copy, and rerun the nine existing Python tests and the package check | Stop writing and save the state, restore the matching schema 2 backup and old program, and check sources and reviews. Never just lower the schema number. Data added in schema 3 is saved separately and checked before service resumes |

## 16 core acceptance scenarios

Everything in the middle column passed local rule tests. P1-A.5-R verifies it with constructed records, simulated events and competing transactions. The right column lists what is to be retested in a real environment and does not count as implemented here.

| ID and scenario | P1-A.5-R acceptance of data and rules | Later retest in integration |
|---|---|---|
| R1-01 Moved folder | Old and new roots are authorized separately, and old sources still show the original path | Link again by digest after a real move |
| R1-02 Other disk at the same path | Conflicting identity hints refuse to reuse the authorization | Mount a device again and check the pause notice |
| R1-03 Withdrawal midway | The original task cannot renew, commit or confirm missing files, and a new authorization still refuses the old task | Check that no new file is read after withdrawal |
| R1-04 Offline and back | Being offline does not change location history, and identity and authorization are checked before resuming | Disconnect and reconnect a folder |
| R2-01 Same content at several paths | One content, several locations, with the confirmed source distinguishable | Parse only once under equal conditions |
| R2-02 Other model at the same path | The old location closes, and the new observation does not become a successor of the original asset automatically | Replace the original with an entirely different model |
| R2-03 X → Y → X | Three periods of history can be told apart, Y inherits no approval, and X only regains hints of old records | Really replace files, and check the digest before opening a candidate |
| R2-04 Same content from different sources | License, approval and ownership do not spread | Query a private root and a public source separately |
| R2-05 Parse failure | Seen, failed to parse and unknown content can be expressed separately and never marked missing | Scan damaged and normal files together |
| R3-01 Cancellation | Committed observations stay, and unverified locations are not closed | Cancel a real task midway |
| R3-02 Crash | Uncommitted batches are discarded, and an expired task cannot settle | End the process and list again |
| R3-03 Competition for one root | Of two competing connections only one succeeds, and a repeated request reuses the task ID | Two separate clients request at the same time |
| R3-04 Expired executor returns | After a new generation takes over, late writes and settlement of the old one all fail | Pause an old process and let it continue |
| R3-05 Changed exclusion rules | Settlement uses the frozen scope, and locations outside it are not closed | Change rules during a run and compare the next one |
| R3-06 Subfolder refuses access | Coverage is incomplete, and nothing is confirmed missing in the whole run | Real permission error and recovery |
| R3-07 Rescan without changes | Committing the same observations again adds no version, component or duplicate analysis result | Verify that nothing is really parsed again |

A positive control is needed as well. With complete coverage and valid authorization and lease, only old locations in scope that were really not seen are marked missing. Settling again must not change history twice. Unrelated roots are verified to be unaffected, so that the negative cases cannot be passed by never confirming anything missing.

## Exit conditions

Deliver a comparison before and after migration, a rollback record, M1 to M5, the 16 rule cases, the positive control and regression results. State environment, evidence and passed, failed or not verified for each. The refactoring only counts as done once all required rule and migration items pass. Tests on real folders move to P1-B, and retests with two clients to P1-F and P1-G. Passing does not start the next stage automatically.

## Local acceptance and recovery record

macOS, CPython 3.12.4, SQLite 3.45.3. Acceptance only used temporary folders and test copies, and no real user library was opened. Passed means local acceptance of data and rules. Retests on Windows, Linux and real file systems are still to be run.

| Item | Steps and result |
|---|---|
| M1, M2 | The 0.3.0a1 package created a schema 2 sample and imported one test review. Library and original review folder were copied, 0.3.0a2 upgraded the copy to 3, and importing again added 0. Empty and upgraded libraries have the same structure. Original root, locations, versions, components, tasks, errors and reviews were checked. Integrity and foreign key checks passed |
| M3, M4 | No authorization was filled in, and old tasks have no generation. Conflicting normalized paths kept the old library. Dropping the old roots table, copying locations and setting the schema number were each refused in turn, and all three rolled back to schema 2 with the original records readable |
| M5 | The automatic backup was copied to a separate recovery path and read as schema 2 by 0.3.0a1. Importing again added 0, and the original review folder matched the backup |
| R1–R3 | The [rule tests](../tests/test_v3.py) cover the 16 scenarios and the positive case with complete coverage, plus renewal, scopes beyond the authorization, conflicting concurrent requests and protection of new locations after the task began. Of two SQLite connections competing for one root, only one got the right to run |
| Regression | 30 Python tests passed (the original 9 and 21 new ones). The CLI and stdio restart of the package passed. 5 Python MCP integration tests and 4 TypeScript tests passed, with cross-language cases in the Python round |

Retest with `python -m unittest discover -s tests -v` and `python tests/smoke_install.py` in the Python environment. For cross-language regression see [P0.5](P0.5.md). The migration entry is in [library.py](../src/blender_mcp_studio/library.py) and the rules are in [ledger.py](../src/blender_mcp_studio/ledger.py). The latter only receives observations and claims of completeness from outside and cannot replace authorization checks and walking of folders. content_verified says whether a verifiable digest was last obtained at that location, and location_cutoff protects locations created after the task began.

Stop writing and save the review folder separately before upgrading. When an old database is first opened, a snapshot named "original name.v2-random.bak" is created next to it. After a failure, keep the state first. To go back, close all connections, keep the schema 3 library and logs separately, copy the verified schema 2 snapshot to a new empty path, and check sources and history with the matching old program and review folder. Handle data added after the upgrade separately before restoring. Do not just change the schema number, and do not open the only old backup with the new program.
