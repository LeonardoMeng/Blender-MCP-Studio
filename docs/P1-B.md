# P1-B: Managing local folders and incremental scans

Python 0.3.0a3 offers the local command `studio-scan`. Put `--db /path/to/studio.db` before the subcommand to choose a library shared with studio-library. Keep the database outside the scanned folders. There is no background watching, network access or writing to source files. MCP keeps three read-only tools.

## Usage

In these examples, replace ROOT_A, ROOT_B and RUN with IDs printed by the commands.

```sh
studio-scan add "/path/to/models" --exclude "drafts" --exclude "*/cache"
studio-scan add "/path/to/props" --flat
studio-scan roots
studio-scan scan ROOT_A ROOT_B
studio-scan status RUN
studio-scan scan ROOT_A --verify
studio-scan scan ROOT_A --retry "characters/hand.glb"
studio-scan revoke ROOT_A
studio-scan authorize ROOT_A --exclude "private"
studio-scan archive ROOT_B
studio-scan add "/new/path" --previous ROOT_B
```

- add registers and authorizes. It is recursive by default and only indexes GLB files, ignoring the case of the extension. --flat covers only the current level. Exclusion rules can be repeated and match relative paths and parent paths with case-sensitive fnmatch. The separator is /, and an asterisk can match it. Excluding drafts skips the whole drafts subtree below the root.
- To change the scope, withdraw and authorize again with the full set of rules. Withdrawal interrupts old tasks at once. Archiving keeps history. When a folder moved, the original path was replaced or an old root has no device identity, archive it, register again and name --previous. The old authorization is not carried over.
- One command handles several roots in order. Several processes can handle different roots at the same time. The same request on the same root reuses the active task ID, and a conflicting scope reports that the root is busy. While a scan runs, get the root ID with roots in another terminal and repeat the same scan request to get the active task ID. status returns stage, committed files, coverage flag, counts and errors. A scan with errors or one that did not finish exits with 1, and a repeated request that returns active exits with 0.
- Changes are judged by device, file number, size, modification and status time. Metadata can be wrong, and --verify forces recalculating SHA-256 for every file. With equal content and parser version, the basic summary can be reused. Failures on damaged content are cached too. --retry only reads the given relative path again and retries a failed parse, without confirming other paths as missing. After a folder error, scan the whole root again.
- Ctrl+C cancels. After a crash, start a scan of the same root again. It can take over once the lease expires (60 seconds after the last renewal by default). It lists files again and reuses committed results. Being offline, a changed folder identity, links, a failed listing or a changed folder state all prevent confirming missing files for the whole run. Errors in single files are recorded separately. completed only means the task ended, so check errors and coverage_complete too.

## Data boundaries

Before opening an old library for the first time, stop other writes and save the review folder separately. Schema 4 uses the [backup and recovery process of schema 3](P1-A.5-R.md#local-acceptance-and-recovery-record) and creates a v3 snapshot in the same folder when upgrading from schema 3. To go back, save the current library, restore a copy of the snapshot and use the matching old program.

The new table inspections stores basic results or errors by digest and parser version, and inspection_claims coordinates concurrent parsing and is released when a task ends. Reading and parsing files happen outside write transactions. File history is kept by location, and one content can have several locations. The digest only links candidates before and after a rename, without creating logical assets or moving approvals automatically. The existing limits of the basic GLB check apply, 256 MiB per file and 8 MiB of JSON. Files over the limit still get a digest and a recorded parse error. Deep measurement of P1-C had not started.

## Local acceptance

macOS, Python 3.12.4, temporary databases and GLB files created by programs. See the [file system tests](../tests/test_scan.py) and the [package test](../tests/smoke_install.py).

| Scenario | Local result |
| --- | --- |
| Upgrade from schema 3, kept authorization, foreign key check and backup | Passed |
| Chinese paths, recursion, exclusion, withdrawal, archiving and replacing a root | Passed |
| Two roots reading equal content at once, rescan without changes, forced check | Parsed once in total the first time, and nothing parsed again in the rescan and forced check |
| Content changing back and forth, renames and the boundary of reviews | Old locations kept, approvals not moved |
| Bad file, single retry, file changed while reading | Passed, unstable versions were not registered |
| Symbolic links, a real subfolder without permission, offline, folder replaced during a scan | Nothing falsely reported missing, and missing files can be confirmed after a full scan works again |
| Cancellation, withdrawal during a run, child process killed | Committed results are kept, and taking over succeeded after moving the test clock past the lease |

Not measured: Windows directory junctions, Linux, network volumes and performance at large scale. POSIX uses directory descriptors level by level and opens files without following links. Windows uses checks of reparse points and file identity, and behavior under malicious concurrent replacement was not verified. A scan is not a snapshot of the file system, so scan folders that are being edited again once they are stable. A scan interface for two clients is left to P1-F.
