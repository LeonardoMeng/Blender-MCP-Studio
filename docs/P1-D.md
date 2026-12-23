# P1-D: Measuring native Blender scenes

**[P1-D.1](P1-D.1.md), [P1-D.2](P1-D.2.md), [P1-D.3](P1-D.3.md), [P1-D.4](P1-D.4.md), [P1-D.5](P1-D.5.md), [P1-D.6](P1-D.6.md), [P1-D.7](P1-D.7.md), [P1-D.8](P1-D.8.md) and [P1-D.9](P1-D.9.md) passed local acceptance in a limited scope.** The stage ended at [SQLite schema 6](P1-D.8.md). It went through nine steps following the [roadmap](ROADMAP.md#p1-d-order-of-work). The text below describes the goals of the whole stage. What really works is stated in the record of each sub-stage.

The goal is to trace a measurement back to its project or snapshot, scene, object, frame, generation process and dependencies. For one skirt, for example, it should be possible to look up separately the original mesh, the armature and pin groups, the modifier order, the evaluated result at a given frame, and the dependencies that could not be obtained. It uses the [four-layer asset description](DOMAIN_MODEL.md#four-layer-asset-description) and delivers evidence of structure and measurements first.

## Two scene capture paths

| Agreement | A: active scene | B: offline project |
|---|---|---|
| Question it answers | What state is the scene in front of the user in, including unsaved changes | What does a given authorized .blend contain under given conditions |
| Identity of the input | Blender session ID and snapshot ID, plus a baseline on disk if it can be checked | Root ID, relative path, location, stable file digest, digest of the controlled copy |
| Execution environment | The existing bridge gives a summary, and limited read-only capture interfaces give structure and details | A separate background process of a compatible local Blender running the capture program built into the project |
| Protecting state | Does not switch scene, frame, mode or selection, and does not save the project | Does not take over the user's window or write back to the source file, and cleans up copy and process afterwards |
| Handling failure | Keeps clear diagnostics when the bridge is disconnected, the scope is unclear or output is truncated | Isolates failures from being offline, unavailable dependencies, timeouts or damage, and continues other tasks |

### A: Capturing the active scene

First compare the target the user named with the scene that is really active. The existing [P0.5 bridge](../src/blender_mcp_studio/bridge.py) asks the upstream for at most 20 objects and returns at most 16,384 characters. Text that was not truncated does not prove a complete list of objects either. scene_summary stays, and the following internal levels are added as needed.

| Level | What is captured | Coverage |
|---|---|---|
| Summary | Current scene, overview of available objects and connection state | States the upstream count limit, local truncation and unknown range |
| Structure | Collections, objects, shared data and references of a given scene | Returns the range really covered, and paging or interruption |
| Detailed | Geometry, rigging, nodes and animation of given objects or collections | Declares per module which fields were measured, not measured, not permitted, not supported or failed |

Session, scene, view layer and frame are checked before and after capture. If the target changes during capture or one state cannot be guaranteed, the result stays marked as partial, and different states must not be pieced together into a full snapshot. If the upstream only supports the active scene, a different target should return that limit clearly. Never switch silently to the version on disk. When several frames have to be evaluated, prefer path B and state clearly how it differs from the unsaved state.

### B: Analyzing an offline project

1. Authorize the range of .blend files explicitly through a local entry. An existing GLB authorization does not widen by itself. Root identity, exclusion rules, protection against path tricks, leases and stable reading are reused.
2. Check the source digest and list of dependencies. A full report can only be reused directly when dependencies and capture conditions can both be rechecked. Without a usable cache, prepare a controlled copy and keep the mapping between original relative paths and paths of the copy.
3. Only open the copy, permitted dependencies and a dedicated output folder to the separate process. Disable auto-run scripts of the project, and limit network, file access, time, memory and output size. Disabling auto-run scripts is only one of the measures. If the isolation needed cannot be provided, refuse to analyze an untrusted project and report the reason.
4. Run the built-in collector of a fixed version, and validate output structure, actual target, input identity and completeness. Arbitrary scripts, saving the original project and automatic baking are not allowed. When the start fails, or on timeout, cancellation or a crash, terminate the processes involved and clean up temporary folders.
5. Before publishing, recheck authorization, right to run, source file and the dependencies that were read. If something changed, stop this publication and keep the last trusted result. Record the source digest before and after analysis. A failure does not affect local GLB scans.

Both paths share a result format. Every record states method and time of capture, versions of Blender and collector, identity of the input, requested and actual range, scene, view layer, frame and subframe, frame rate, unit scale, coordinate space, evaluation conditions, abilities of the modules and diagnostics. Fields that cannot be captured stay unknown, and something may only be reported as absent once coverage is confirmed.

## Nine sub-stages

### P1-D.1 Capture interfaces and execution environment

Detect candidate Blender programs, version, connection, background mode and the ability to capture at each level, and allow choosing a version explicitly. The core is separate from the collectors inside Blender, and the base installation keeps supporting GLB analysis without Blender. Check dependencies, distribution and license boundaries before bringing in bpy. First take a minimal active scene and an offline copy through target checks, limits, cleanup after failure and protection of the original. Assess the smallest change for schema 6, its queries and the way to recover.

### P1-D.2 Scenes, collections, objects and data blocks

Register Scene, View Layer, Collection, Object, Mesh, Armature, Material, Image, Action, Node Group and external Library separately. Record collection membership, parent transforms, reachability from the scene, instance references, shared data blocks, links and local overrides apart from each other. Keep hidden, excluded, viewport and render states and the scope of each judgment. Shared objects are deduplicated by identity within the source, and where they appear in each scene is stored as well.

### P1-D.3 Original geometry and evaluated results

Uses [generation process and evaluation state](DOMAIN_MODEL.md#generation-process-and-evaluation-state). Compare the source mesh with the result at a given frame, view layer and evaluation conditions, and record vertices, edges, faces, triangles, bounding box, transforms, UV, color attributes, vertex groups and hints of shape keys. Link the modifiers and whether they are enabled. Keep the basis for conversions of units and coordinates. Exports are measured separately. The first version does not walk the whole timeline and does not take evaluated vertex indices as evidence of correspondence with the source mesh.

### P1-D.4 Armatures, skinning, constraints and drivers

Tell rest armature, pose, deform flags, bone collections and controller candidates apart. Check which Armature things belong to, vertex groups, weights, mounts and shared joints. The first round covers IK, Copy Location, Rotation and Transforms, Child Of, tracking, limits, Stretch To and Transformation constraints. Record order, target objects and bones, influence, spaces and enabled state. For drivers only definition, property path, source of variables, type of expression and target are captured, and external expressions are not evaluated. Differences caused by limited evaluation are marked unverified.

### P1-D.5 Modifiers, geometry nodes and physics

Store modifier order, parameters, input objects, vertex groups and viewport and render switches. Cover Mirror, Array, Solidify, Subdivision, Bevel, Armature, Lattice, Curve, surface fitting, Boolean, geometry nodes and cloth. Geometry and material nodes share one model of node groups, interfaces, sockets, links, defaults and nested references. The skirt sample has to lead to pin group, cloth parameters, colliders, simulation proxy and cache state. Only existing evidence is read. No generator is rewritten and nothing is baked.

### P1-D.6 Materials, shader nodes and external resources

Trace from the material slots of an object to material, output node, shared node groups, UV and textures, and record parameters, hints of drivers and links. The list of dependencies covers images, linked libraries, caches, fonts, sounds, Alembic and VDB. Tell packed, relative and absolute references apart, and keep original location, basis of resolution, authorization and digest if available. Unauthorized, unchecked, confirmed missing and failed to read are reported separately. Avoid blaming the source project for paths that fail to resolve in the temporary folder.

### P1-D.7 Animation, shape keys and performance controls

Handle Action, slots, F-Curves, keyframes and interpolation according to the Blender version. Tell action resources apart from the instances used in NLA tracks and strips, and record target, data path, time mapping, blending, repeats, scale and mute. Record the range of the timeline, markers, current frame and actual frame rate. Shape keys keep basis, relative relation, range, current value, and dependencies on face bones and drivers. Hints of control through materials and UV are kept. Compare with a baked GLB and list the source controls that are lost or cannot be verified.

### P1-D.8 Snapshots, persistence and links across formats

Storage follows the conclusions of the review below and reuses the separation of sources, versioned analysis and atomic publication of schema 5. An unsaved scene only gets a snapshot ID, and the baseline on disk is referred to separately. A snapshot describes one observation and cannot guarantee restoring a full editing session. Source project and export keep separate version identities. A derivation is only created from an export task that can be checked, a trusted stable identifier, a verified manifest or confirmation by a person. Names, times and geometric similarity only give candidate evidence and are left to P1-E.

### P1-D.9 Acceptance with real Blender

D01 to D24 are all repeated, and there is a separate [acceptance with real finished assets R01 to R05](ASSEMBLY_PRESETS.md#acceptance-with-five-kinds-of-real-assets). All five kinds need real third-party samples, each reported as passed, failed or blocked. Own fixtures cannot replace real finished assets, and third-party samples cannot replace repeatable failure tests. D.9 only closes when both groups have passed. Only structure and measurements are captured here. Judging preworn outfits and replaceability is left to P1-E.

Run active capture and background analysis on own projects. Record platform, versions of Blender and collectors, digest of the sample, expected and measured values, numerical error, coverage and failure diagnostics. Check the state of the active window, source digests, cleanup of resources, history and human records. Rerun the regressions of P1-B, P1-C and the existing MCP. Binary samples that are needed use Git LFS by the rules of the repository. Items that were not verified are listed separately, and simulated tests do not replace acceptance with a real Blender.

## Design suggestion for SQLite schema 6

**[D.8 implemented schema 6](P1-D.8.md).** Analysis records of schema 5 are linked by file digest and file location, and no file record may be invented for an unsaved editing state. The table keeps the design goals. What was really added are four tables and the view analysis_inputs, and derivations currently only support confirmation by a person.

| Candidate | Content and constraints |
|---|---|
| capture_sessions | Connection, session identity, capture path, Blender version and declared abilities. A reconnect must not attach to an old session by mistake |
| scene_snapshots | Snapshot ID, session, optional baseline on disk, saved state, scene, view layer, frame, range, capture time and completeness |
| analysis_inputs | One way to refer to file content or a snapshot, with exactly one main identity per input. Existing foreign keys to files and source constraints stay |
| dependency_records | Per input: type of dependency, original reference, state of resolution and authorization, digest if available, related evaluation conditions and reason for being missing |
| derivation_links | From the derived version to the source version or snapshot, with export settings, basis, operator and time. One source may have several products |

**Cache decisions.** Identity of the file or snapshot, digests and states of resolved dependencies, versions of Blender and collectors, scene, view layer, range, frame and subframe, evaluation mode and related settings decide together what can be reused. Even when the source file is unchanged, linked libraries, images and caches have to be rechecked. A changed dependency only invalidates the results related to it, and old evidence can still be queried. When a dependency is unresolved, permission has ended or a state cannot be rechecked, no full hit is returned. Unsaved changes cannot use the full result of the file on disk.

**Migration and recovery.** On a copy of schema 5, compare GLB reports, bindings, components, locations, reviews and foreign keys before and after migration. Verify reopening, rollback after failure, interrupted publication and restoring the backup with the old program. Rolling back by only lowering the version number is not allowed.

## Acceptance matrix

D01, D02, D04 and D23 passed the dedicated local acceptance of D.1, D03, D05, D06 and D07 that of D.2, D08 and D09 that of D.3, D10, D11 and D13 that of D.4, D12 and D14 that of D.5, D15 and D16 that of D.6, D17 and D18 that of D.7, and D19 to D22 that of D.8. [D.9](P1-D.9.md) completed D24 and all repeats.

| ID | Main stage | Scenario and steps | Pass condition |
|---|---|---|---|
| D01 | D.1 | Blender is not installed or no executable is configured | Native abilities are clearly unavailable, and GLB scan, analysis and history queries work |
| D02 | D.1 | Capture a given active scene, then disconnect the bridge | Target, time and range can be checked. After the disconnect it returns unavailable and does not pass off an old scene as the current state |
| D03 | D.2 | Two scenes share objects. Switch the active scene and name an offline target | Which scene things come from can be told apart, shared objects can be traced, and exclusive objects do not leak across scenes |
| D04 | D.1 | More than 20 objects and a very long summary trigger the two limits separately | The upstream count limit and local truncation are told apart, and a range not measured does not count as missing |
| D05 | D.2 | Two objects share mesh and material | Two object IDs with their own transforms, one mesh and one material, with references that can be looked up in reverse |
| D06 | D.2 | One object is in two collections | Two memberships are kept, and the source object is not registered twice |
| D07 | D.2 | Hide an object and exclude its collection in another view layer | Existence, visibility and range of view layers can be queried separately |
| D08 | D.3 | A known mesh goes through Mirror and Subdivision in turn | Original and evaluated counts and sizes match the reference of the sample, and the modifier order can be queried |
| D09 | D.3 | A parent transform combined with constraints | The local source transform and the world transform at a given frame each match the expectation, and the constraint target can be traced |
| D10 | D.4 | A humanoid armature with IK targets and controllers | Deform flags, constraint order, control targets, influence and spaces can be queried |
| D11 | D.4 | A skirt shares the hip and has its own chain | Shared and exclusive joints and their skinning and attachments can be told apart |
| D12 | D.5 | A cloth skirt with pin group at the waist and collision proxy | Pin group, collision and cache settings can be traced from the skirt, without starting a new bake |
| D13 | D.4 | Several attached chains with equal names on one mount | Chains and tips are independent with clear ownership, and are not merged by name |
| D14 | D.5 | A parametric geometry node generator with nested groups | Inputs, outputs, defaults, overrides per object, links and nesting can be traced |
| D15 | D.6 | Several materials share a complex shader node group | The shared identity, parameters per instance, textures and UV dependencies are kept |
| D16 | D.6 | Delete the test texture and linked library, plus an unauthorized dependency | Confirmed missing and unauthorized are separate, the original path can be queried, and nothing is read out of bounds |
| D17 | D.7 | One custom property drives several facial shape keys | Basis, range, data path, source of variables and targets are complete, and expressions are not run |
| D18 | D.7 | Several actions repeat and blend in the NLA | Identity of actions and instances of strips are separate, with correct time range, scale, repeats and blending |
| D19 | D.8 | A new unsaved project, and a project changed again after saving | The two snapshots can be told apart, only the latter can be linked to a known baseline on disk, and no content digest is invented |
| D20 | D.8 | Capture the same project at two given frames | Frame, evaluation conditions and changed results can be traced, and caches are not mixed up |
| D21 | D.8 | A source project and its baked GLB, plus an unrelated file with the same name | The basis of the derivation can be queried, controls only in the source are listed, and the file with the same name is not linked automatically |
| D22 | D.8 | With the project digest unchanged, replace texture, linked library or cache in turn | Related results give no false hit, and old evidence can still be queried after the update |
| D23 | D.1 | Damaged copy, timeout, crash and withdrawal | The digest of the original is unchanged, no process or temporary copy is left, no false record of success exists, and GLB scans continue |
| D24 | D.9 | Upgrade, restart, rollback after failure and provenance | Old and new reports, snapshots, human records and derivations can be queried, and the restored copy passes integrity and foreign key checks |

## Stage boundary

P1-D does not modify the original project and does not rig, bake, rewrite nodes or approve assets automatically. Semantic classification and confirming capabilities belong to P1-E and the specialist stages, full management queries over MCP to P1-F, and a proper workbench and Blender add-on are planned separately. The stage is only marked done when all required items of the nine sub-stages have passed.
