# P1-D.1: Capture interfaces and execution environment

Python 0.3.0a11 passed local acceptance in the limited scope below on macOS with Python 3.12.4 and Blender 5.3.1. Of the [P1-D plan](P1-D.md), only Summary is supported at this point. Structure and Detailed are unavailable. Object lists, structure graphs and persistence are not implemented.

## Entry points and limits

- Python MCP keeps three tools. studio_status reports the program version and bridge configuration. A configuration being present does not guarantee a connection. scene_summary accepts an exact scene name as target and reads the active scene when it is omitted. It calls get_scene_info twice over the same stdio connection and keeps the second summary. If the target does not match, or a given target cannot be verified, nothing is returned. After a disconnect it does not read history.
- The [bridge](../src/blender_mcp_studio/bridge.py) understands short text, quoted scene titles and JSON summaries. All summaries are untrusted data. connectionId only stands for this connection, and sessionId is supplied by the upstream. stateVerified is false when session, view layer or frame is missing. Two equal observations still do not guarantee a complete listing. upstreamLimit is the requested maximum of 20, enumeration is marked limited or unknown by the total available, and truncated only means that the local text exceeded 16,384 characters. Both paths give partial coverage.
- In the [background module](../src/blender_mcp_studio/background.py), candidates lists candidate paths and probe(binary) starts a background handshake. An explicit binary wins over BLENDER_BIN, and there is no fallback when the given path is unusable. Without one, local installations and PATH are checked. Only choose programs you trust.
- offline(path, target, allowed=authorization check, trusted=True, binary=executable path) is an internal Python interface. The caller has to confirm that the project at one normalized absolute path is trusted and self-contained, and keep checking the authorization of that file. The default is to refuse. No file path is opened up to MCP, and the authorization for GLB scans is not reused. Only the active scene after opening the project is checked.
- The POSIX runner limits input to 256 MiB, combined logs to 1 MiB and time to 30 seconds by default. It checks path, file identity, digest of the copy and digest of the source after the run. A separate process group only receives a temporary read-only copy and a fixed script, and uses factory settings, disabled auto-run scripts and offline mode. On timeout or withdrawal it terminates the process group and cleans up the work folder. The deadline is checked by polling, so interrupting a blocked file system call is not guaranteed.
- There is no sandbox for files and network at the operating system level, no hard memory limit, no mapping of external dependencies and no process group implementation for Windows. trusted is a statement by the caller, and the program does not verify that a project is self-contained. Do not use this entry point for untrusted projects. This stage stores no results and does not claim complete dependencies.

## Distribution and the review of schema 6

Resources/text/copyright.txt shipped with the local Blender and the project LICENSE were checked. Blender declares the GPL. The project does not package Blender, add-ons or bpy and adds no installation dependency. The [fixed capture script](../src/blender_mcp_studio/_blender_summary.py) ships as source code in the wheel and is only run by the Blender the user installed. If a runtime is bundled or an add-on is distributed later, license and distribution requirements have to be reviewed again.

In schema 5, analysis_results depends on blobs and analysis_runs on file locations. For D.8 the suggestion is to keep the old tables and GLB queries, and to add snapshots and links to independent inputs, with a constraint that every input refers to exactly one of file version or snapshot. Query snapshots by session, scene and capture time, and look up dependencies and derivations through the input. Whether sessions, dependencies and derivations get their own tables depends on the queries really needed. Unsaved states must not get an invented file digest. Back up before migrating, compare history, report, trace and foreign keys on a copy, and verify transaction rollback and recovery with the old version after a simulated interruption. The database did not change in this stage.

## Local acceptance

| Case | Measured result |
|---|---|
| D01 | Pointing explicitly to a program that does not exist reports it as unavailable. GLB scan, analysis, history and report work |
| D02 | An isolated stdio test bridge read an active scene with a Chinese name in the memory of a real background Blender. Switching the target between two reads, an upstream that quits and a disabled configuration were also tested, and all refused a wrong result |
| D04 | The real scene has 24 objects. A synthetic upstream also reported 21 objects and text of more than 20,000 characters, verifying that count limit and truncation are independent |
| D23 | A real Blender read a valid copy, a wrong target and a damaged file. A simulated runner verified timeout, abnormal exit, withdrawal during the run, excessive output and invalid responses. Checked were the original, exit of child processes, cleanup of temporary folders and later GLB operations |

Source code and separate wheel each passed 125 Python tests, and the CLI and stdio restart of the package passed. 5 Python MCP interoperability tests passed. Rerun the dedicated tests with this command.

```sh
STUDIO_TEST_BLENDER=/Applications/Blender.app/Contents/MacOS/Blender .venv/bin/python -m unittest discover -s tests -p test_capture.py -v
```

Without STUDIO_TEST_BLENDER, cases with a real Blender are skipped. The user's graphical window, third-party add-ons, other systems and other Blender versions were not retested. The full check of both paths is left to D.9.
