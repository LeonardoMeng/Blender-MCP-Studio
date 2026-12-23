# P1-C.1: Checks before reading a GLB and local acceptance

Python 0.3.0a4, macOS arm64, Python 3.12.4. Only own samples in temporary folders were used. P1-C.2 had not started, no component graph was built and SQLite was not upgraded.

## Local usage

Choose a single GLB in an authorized folder. Replace ROOT_ID with an ID from studio-scan roots. The path is relative to that root. When naming a database, use the same --db argument in all commands.

```sh
studio-scan roots
studio-scan validate ROOT_ID "characters/hand.glb"
```

- The [validation entry](../src/blender_mcp_studio/scanner.py) reuses authorization, exclusion rules, root identity, leases, stable reading and final checks of P1-B. It only writes the task state and kind of result of schema 4. It writes no locations, components, reviews or cache, and does not settle missing files. The detailed report is printed by the command. The existing scan and three read-only MCP tools do not change.
- The [internal registry](../src/blender_mcp_studio/analysis.py) passes stream, budget and checkpoints to an adapter. Only GLB is registered. For other formats the core interface returns the format name and unsupported without opening the file. The CLI still only authorizes GLB and does not widen the scan.
- The [GLB reader](../src/blender_mcp_studio/glb_reader.py) checks header, chunk boundaries, JSON, buffer views, range and alignment of accessors, padding of matrix columns, order of sparse indices, index range of ordinary primitives, core references and node cycles. It only checks that references are legal and creates no scenes or components.
- The report contains format, analyzer, facts, dependencies, diagnostics and status. The overall status from most to least severe is invalid, skipped, unsupported, unknown, valid. At most 100 diagnostics are returned. When cut off, this is marked and the most severe reason is kept. valid means that the checks of this stage passed. It guarantees neither full conformance with the glTF specification nor that the asset was approved. A repeated active request returns active. valid and active exit with 0, other reports with 1, and argument or access errors with 2.
- External URIs are not read and data URIs not decoded. Dependencies that were not read are unknown. Required extensions, unsupported compression and value checks of sparse primitive indices may return unsupported. The original text of an external URI may carry local paths or query parameters, so check a report before sharing it.

## Resource limits

Files 256 MiB, JSON 8 MiB, 256 MiB of logical accessor data in total, 256 levels of node parents. Before parsing JSON, the number of commas, left braces and left brackets is used as a conservative estimate with a limit of 250,000, which also counts punctuation inside strings. Indices are read in batches of at most 16,384. The time budget of 10 seconds is cooperative and checked while reading and at loop checkpoints, so it cannot interrupt a blocked system call. Going over budget returns skipped. The budget for logical data is not a limit on process memory.

## Acceptance record

See the [dedicated tests](../tests/test_preflight.py) and the [package test](../tests/smoke_install.py).

| Item | Local result |
|---|---|
| C14 external dependencies | Files, relative paths and network URIs are only registered. The test passes with opening files and creating sockets blocked. C.5 verifies use by materials |
| C15 unsupported compression | A Draco sample without fallback reports unsupported, keeping the version read and diagnostics |
| C16 illegal input | Truncation, out of range, illegal stride and alignment, and errors in sparse and ordinary indices can be located. The package run in sequence returned unknown, unsupported, invalid and valid, and an error did not affect the next file |
| Resources and authorization | Reduced budgets trigger skipped. Cycles, paths out of bounds, exclusion, withdrawal and changes while reading were all stopped |
| Regression | 56 Python tests passed each for source and package, 13 of them dedicated. The CLI and stdio restart of the package passed. TypeScript passed 4 and skipped 1, and Python MCP passed 5, covering reading each other's data |

Windows, Linux, network volumes, large real models and hard isolation were not verified. C01 to C13 and C17 to C20 are left to later stages.

## Assessing dependencies

Separate processes of the same local Python 3.12.4 compared taking the maximum per axis of 200,000 little-endian float32 triples. The median of 5 runs is given, and the peak is the largest resident memory of the whole process. The input repeats (1, 2, 3) and is already in memory, without disk reads. The experiment only serves the choice of dependencies.

| Approach | Median time | Process peak | Installation and start |
|---|---:|---:|---|
| Standard library, struct.iter_unpack and comparing item by item | 12.79 ms | 13.88 MiB | No new dependency |
| NumPy 1.26.4, frombuffer and maximum per axis | 2.12 ms | 33.53 MiB | Package folder about 30 MiB locally, one import about 103 ms, without other system libraries |

P1-C.1 needs no bulk numerics, so the standard library stays. The project wheel was 29,101 bytes, without runtime dependencies. If optional acceleration is assessed later, it needs retesting with a real workload.

## Assessing the smallest change for schema 5

The report on a single file does not need long-term reuse, so schema 4 is enough. inspections is unique by content and analyzer and cannot express several attempts, different settings and atomic publication. observations has to be bound to a formal version and cannot store results for content without an owner. The suggestion is to verify this smallest plan in P1-C.7.

1. analysis_runs stores attempt ID, content digest, analyzer version, digest of settings, time, outcome and completeness. Published results are queried by content, analyzer and settings, and failed attempts can exist alongside.
2. Result records for content, organized by run and location within the source, store field, state, method and diagnostics. They are mapped to existing component records by source version and locator. No logical asset is created without confirmed ownership. C20 tests whether a separate mapping table is needed.
3. Visible results are switched in one transaction, after rechecking authorization, right to run and digest of the input. C17 to C19 verify idempotent retries, history across upgrades and interrupted publication. Before migrating, check backup, rollback and foreign keys on a copy, and keep the original basic cache and human records.
