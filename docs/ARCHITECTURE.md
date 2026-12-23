# Technical design

## Product goal

Build an open platform for AI-assisted 3D creation that keeps accumulating assets, component structure, capabilities and production processes. Users state what they want in natural language. The system checks the existing inventory first, then decides whether to reuse something directly, make a variant, build one part or create something new. Game projects are potential consumers. The platform does not need to read their source code and does not gain rights to their assets by default.

## Top-level design

| Document | Helps decide |
|---|---|
| [Domain model](DOMAIN_MODEL.md) | How to tell assets, versions, entities and components apart, and how to express relationships, capabilities, constraints and evidence |
| [Architecture principles](ARCHITECTURE_PRINCIPLES.md) | What each layer is responsible for, which way dependencies point, and when a refactoring is worth it |
| [Extension mechanism](EXTENSIONS.md) | How new requirements first reuse data, templates, strategies and processes, and how compatibility and permissions are kept |
| [P1-A.5 review plan](P1-A.5.md) | How five domain cases reveal gaps between the implementation and the target design |
| [P1-A.5-R minimal refactoring](P1-A.5-R.md) | How to protect folder authorization, location history, review scope and task consistency before scanning |

One requirement specification runs through search, planning and acceptance. The object model describes composition, state and behavior. The production process records input versions, steps and outputs. Application orchestration connects the two. The designs for bodies, clothes and faces below follow these conventions. Every specialist capability has to state the conditions it applies under and its evidence.

The first domain is humanoid characters. It supports adding claws, tails and wings, extra arms or fingers, changed legs and crawling on all fours. Spiders, wyverns and octopuses get their own archetypes and are postponed. Later, search, components, versions and acceptance can extend to buildings, props and machinery.

## Entry points and core boundary

A lightweight MCP that Codex and Claude Code can start comes first. The client handles natural language and model reasoning, Studio provides the 3D tools. In lightweight mode the client starts the service over stdio, and the service calls the Python core within its own process. Users do not need to start a workbench, a local HTTP service or a model service.

| Module | Responsibility and boundary |
|---|---|
| Python core | Defines tasks, asset versions, results and errors. Applies path limits, license checks, reuse planning and review rules in one place. Can be tested alone, without loading the MCP SDK, a user interface or bpy |
| MCP interface | Registers tools, validates protocol arguments, calls the core and converts results and errors. Client differences stay in the adapter layer. Human approval remains with a dedicated review entry |
| Standalone workbench (later) | Browse, compare, annotate and review without an AI client. Calls the core through a local service, and saves choices by task ID and asset version for MCP to read later |
| Blender add-on (later) | Entry point inside Blender that requests tasks from the core. The add-on runs limited scene operations in Blender and returns the target scene, results and diagnostics |

The core requests scene operations through abstract interfaces implemented by an external bridge or add-on. Without a connection it clearly reports that scene features are unavailable, and local file analysis still runs. Workbench and add-on read and write shared state through the core, never by changing SQLite directly or keeping their own review rules. A local service can be used when several entry points work together. Lightweight mode still runs alone.

## P2 asset search and creation planning

The [planning core](P2.md) receives [structured intent and context](DOMAIN_MODEL.md#creation-planning-concepts). Codex, Claude Code or a workbench handles interaction and aesthetic choices. MCP passes structured requests and explanations. The core does technical checks, completes requirements, combines candidates and generates plans on its own. Calling the core directly needs no extra model service.

Context providers fill missing fields by priority. Source adapters read local evidence and enabled catalog caches in the same way. Hard conditions are checked with composable specification rules, scoring strategies depend on the production profile, and the plan builder gathers versions, preconditions, permissions, verification and recovery points. The executors of P3 and later run the plan command by command and check again that it is still valid before the handover. Asset descriptions and upstream text are used only as data.

### Decision and interaction boundary

In the [P2-F decision service](P2-F.md) the core judges whether the user has to choose, which steps pause, how an answer is validated and how planning resumes. The core saves task checkpoints and decision history through a storage interface, and does not depend on the MCP SDK, a chat interface or a persistent connection. Rules can complete low-risk items. High-impact items that only the user can decide stay open.

The MCP adapter handles capability negotiation, native elicitation forms and the structured fallback. Without native support, the tool returns what needs confirming, and the client can pass it on and submit the answer in a later call. Add-on, workbench and batch processing reuse the same contract. Switching channels changes neither business constraints nor authorization. See [task recovery and decision history](P2-F.md#task-recovery-and-decision-history).

## Production flow

1. Turn the request into a specification with units, required conditions, preferences and acceptance measures. Keep the original request and what is uncertain.
2. For candidate assets, first check the license for the use, the source file, technical budgets, and skeleton and mount requirements. Assets with unknown licenses may be analyzed, but publishing needs human confirmation.
3. Search whole and partial assets, and return evidence, differences, estimated work and risks. The planner has to call the search, and an empty result records its reason, so that the model does not simply start from zero.
4. The user confirms candidates or replacement parts. Lock dependency versions, create a variant from a copy of the source file, and record parameter overrides and an operation log.
5. Automatically check geometry, rig, motions and exports, and generate previews from several angles. A local failure can be rolled back and redone. Publishing requires a person to confirm quality and use. A published version cannot be overwritten in place.
6. Store accepted components, motions, processes and the reasons for changes. Human ratings influence later ranking. Negative samples are kept.

## Layers and technology

The table describes the target architecture. The original [P0](P0.md) uses TypeScript, Node.js and Zod. The [P0.5 version](P0.5.md) moved the core to Python, which makes it easier to reuse 3D computation and the Blender toolchain. A future web workbench stays in TypeScript.

| Layer | Responsibility and choice |
|---|---|
| MCP interface | Python and the official MCP Python SDK, with Pydantic for validation. stdio carries structured arguments, errors and results, logs go to stderr |
| Task orchestration | Search, difference plans, human review, checkpoints, retries and rollback. Tasks have unique IDs, and repeated calls do not write twice |
| Local asset service | P1 uses Python sqlite3 to manage paths, content, versions, measurements and review history. Source files and previews live in the file system |
| Public asset service | P1.5 publishes an [open catalog and motion packs](REGISTRY.md) separately. The client caches the catalog, downloads on demand and registers versions. P2 merges local and public candidates |
| Executors | The existing Blender MCP is an optional external service. Batch work prefers isolated processes. Interactive operations name the target scene, selection and scope of change. Confirm licensing separately before adding bpy or Rigify integration |
| Workbench | React and Three.js: comparing candidates, skeleton mapping, weight heat maps, parameter editing, human notes and approval history |
| Export | Keep the .blend and generator, prefer GLB for delivery, and adapt FBX and game engines as needed. Large files use Git LFS or object storage as their license allows |

## Migration and installation

- Before switching the default entry point, compare the names, arguments, results and errors of the three tools on the same samples. Retest path escapes, symbolic links, damaged GLBs, offline fallback of the upstream and refusal of old digests. Keep the behavior and history files of the existing human review CLI.
- The Python service uses its own environment, distributed preferably with uvx and pip. The basic installation needs no Blender, GPU, paid API, account or database server. Geometry and AI dependencies are installed on demand. User data goes to the standard user data folder of the system, and an existing asset folder can be specified.
- Executors inside Blender are separate from the service and enabled on demand. Original core code stays under MIT. If a Blender add-on is added, assess GPL-compatible licensing and the way it is published separately. Record the license of every public asset.

## P1-C deep analysis

[P1-C.1](P1-C.1.md) implements the internal registry and the checks before reading a GLB. [P1-C.2](P1-C.2.md) prints the structure graph within a source and distinguishes objects by content digest, type and locator. [P1-C.3](P1-C.3.md) reads static vertices per mesh and computes the world bounding box of each node, summarizing resources and scene instances separately. [P1-C.4](P1-C.4.md) recognizes shared joints by node references, interprets weights per binding, and separates default mesh deformation, instance overrides and animation channels. [P1-C.5](P1-C.5.md) keeps the identities of material slots, textures and images apart and reuses measurements by image digest within one report. [P1-C.6](P1-C.6.md) keeps time series, keyframes and tangents per channel and links joints and morph targets by IDs within the source. The GLB adapter outputs the structure and measurement layers of the [four-layer asset description](DOMAIN_MODEL.md#four-layer-asset-description) in stages, and the repository layer stores them. Hierarchy and resource references are expressed separately. The analyzer does not directly decide asset ownership, semantic classification or capability results.

## P1-D Blender capture

The [two capture paths](P1-D.md#two-scene-capture-paths) share capture requests, result validation, provenance and diagnostics in the core. Blender is an optional execution environment, and neither the core nor the MCP interface imports bpy. The licenses of the collector and related dependencies are reviewed before distribution.

- The bridge adapter captures the live scene read-only. The existing summary is limited to 20 objects and 16384 characters, and the upstream scope and local truncation are recorded separately. [Structured capture](P1-D.2.md) needs a trusted upstream with a fixed get_scene_structure interface, without opening arbitrary script execution.
- For offline analysis, a separate Blender process reads an approved copy of the project and its dependencies. The executor isolates file and network access, limits resources, disables automatic scripts, stops on timeout and cleans up. On failure the last trusted report is kept.

Results are interpreted by [generation process and evaluation state](DOMAIN_MODEL.md#generation-process-and-evaluation-state). A complete result is reused only when input identity, dependencies, authorization, versions and observation conditions can all be verified. Live snapshots and disk baselines are labeled separately. [Schema 6](P1-D.8.md) records observation conditions and dependencies in independent snapshots, and human-confirmed export relationships refer to existing GLB analysis runs.

## P1-E semantics and evidence

[Three architecture decisions](P1-E.md#three-architecture-decisions) state that the core runs offline, categories are open to extension and capabilities carry conditions. The first version uses explainable rules on evidence published by P1-C and P1-D. Rules are registered as strategies, combine conditions to judge candidates, and keep supporting and opposing evidence. Assemblies are expressed through existing component relationships. Decision strategies handle scope, conflicts and review after version changes. An optional AI adapter only offers candidates. The core depends on neither MCP, an LLM nor a Blender process.

[Seven domain concepts](DOMAIN_MODEL.md#asset-semantics-and-evidence) reach original records and human history through repository interfaces. The runtime is at schema 7, which only added the [part marks of P1-F.1](P1-F.1.md). The [minimal design for schema 8](P1-E.md#minimal-design-for-sqlite-schema-8) proposes four tables, for semantic runs, assertions, evidence references and human decisions, plus a view of effective semantics. A local CLI verifies it first, P1-F exposes MCP queries, P2 plans across libraries and P3 handles instances.

## SQLite and asset versions

The [file analysis introduced in schema 5](P1-C.7.md) reuses measurements by content, analyzer version and configuration, and tracks completeness and publishing state per analysis run. Explicit version mappings link logical components, keeping history and human revisions. analyze reuses the scan lease and commits results, component index and run state in one transaction. bind separately confirms the exact version and its source, and trace follows record IDs. validate still only produces a temporary report.

[Schema 4](P1-B.md) adds the basic parse cache and records of concurrent parsing to [schema 3](P1-A.5-R.md). The storage layer leaves persistent identity, location validity, authorization events, scope snapshots, mutual exclusion of tasks on the same root and conditional writes to SQLite. The Python layer validates the paths, device hints, authorizations and coverage claims passed in. scanner checks devices, opens paths and lists files, and scan_cli is the local management entry. The original authorization and execution generation are checked again inside the transaction, so that neither a permission change after the check nor a late write from an old process slips through.

A file observation only proves that a location held certain content at a certain time. Linking it to a logical version needs further evidence, and the scope of a review is judged separately. A missing file only ends the validity of the location and keeps known sources, components and past reviews. Moving a folder needs a new root, a new authorization and a confirmed source link.

Every user keeps an SQLite database on their own machine. Content is deduplicated by SHA-256, and links between paths and content keep their change history. Several paths with equal content share measurements. Importing P0 reviews keeps the original file name, digest, reviewer, time and reason, and importing again must not duplicate records. Neither renaming nor changed content inherits an approval automatically.

The public catalog cache, installed versions and the user's own variants are registered separately. The catalog cache can be rebuilt, and clearing it must not delete user source files, variants or review history. The public library never needs access to a user's database.

## P1 component identity and provenance

From the first database on, the logical component ID is separate from the record ID of a component in one asset version. Every version record links the owning asset version, content digest, locator within the source, structural description and analysis evidence. Structural dependencies refer to exact version records. File paths are looked up through the history of content and locations, so the same content may appear in several folders.

For example, two shoes can be two node instances sharing one mesh and material. The transform and parent of the left and right instance are kept separately, and the geometry measurements of the mesh are shared. Neither a node name, an array index nor a content hash alone proves identity across versions. If a correspondence cannot be determined, separate records are kept until a person confirms.

Exact constraints are in [P1 data model and acceptance](P1.md). P1 offers registration, queries and tracing of components. P3 then handles splitting, replacing, locking dependencies and rolling back variants.

## Asset model and reuse

This follows the principle that [finished assets are valid starting points](ARCHITECTURE_PRINCIPLES.md#finished-assets-are-valid-starting-points). Collectors provide structural evidence, the classification layer forms [assembly preset](DOMAIN_MODEL.md#assembly-presets) candidates, the catalog layer provides obtainable versions, and the reuse planner compares whole assets with combinations of components. Executors only modify new instances or copies. A search hit grants no right to download, execute or publish. See the [plan across stages](ASSEMBLY_PRESETS.md).

Assets include complete characters, mesh parts, material nodes, skeletons, weights, static poses, animation clips, motion styles, generators, production processes and acceptance rules. The asset graph records derivedFrom, dependsOn and mountsTo separately. Source content, exports, previews and generation scripts each have their own digest.

Every version records assetId, version number, source, rights holder, proof of license, permitted use, coordinate system, units, dependency lock, parameters, preview, quality report and human reviews. Measured values record their source and method. Semantic inferences carry a confidence and return unknown when uncertain. Equal names do not prove compatible skeletons: compare hierarchy, axes, rest pose, joint centers, proportions, skinning and test motions.

| Level | Evidence |
|---|---|
| L0 | Only the delivered file |
| L1 | Editable mesh, bones or materials |
| L2 | Components can be replaced independently, with clear mounts and dependencies |
| L3 | Structure changes through parameters with ranges and units |
| L4 | Generator, inputs, dependencies and acceptance can all be replayed |

Candidate scoring starts with semantics 20%, look 25%, geometric proportions 15%, skeleton and component compatibility 20%, topology and skinning 10%, and past reuse 10%. This ranking is an assumption still to be calibrated. Show how much evidence covers each item, and never give missing items full marks. Then weigh the cost of changes, and list separately what can be used directly, what needs other parameters, what needs a new rig and what has to be made. Lock old dependencies, and show the affected items before an upgrade.

## General attachment system

The plan is for clothes, hair, jewelry, backpacks, weapon mounts, claws, tails and bone wings to share one mechanism for assembly and tracing. Each kind chooses rigid mounting, shared skinning, independent bone chains, physics or mixed drivers as needed. The first complete test scenario is in [P5.5 clothing fit and acceptance](P5.5.md).

| Level | What has to be stored |
|---|---|
| Component source version | Own identity, geometry and materials, optional skeleton and weights, parameter ranges, detail levels, origin of rights |
| Mounts and capabilities | Semantic mounts required and provided, side, coordinate space, units, rest transform, required and optional capabilities |
| Assembly instance | Host version, component version, mount mapping, instance transform, parameter differences, dependency lock and human confirmation |
| Motion and constraints | Driver order, area of influence, collision relationships, reaction to motions, range of movement and handling of unreachable targets |
| Acceptance and history | Measurement method, input versions, faulty frames, visual review, reasons for revisions and rollback target |

Component relationships in P1-A are limited to one asset version. P3 adds separate assembly relationships across assets and keeps the version constraints of internal ones. A component can offer mounts for the next level, for example a character wears a belt and the belt carries ornaments. Before assembly, check for missing dependencies, circular mounting and space conversion. When a component is removed, list the affected child instances and let the user decide what happens to them.

**General acceptance:** One belt and two pendants sharing the same source version verify that instance transforms do not affect each other. After upgrading one instance the other stays locked to the old version, and a rollback restores the original mapping. Circular mounting and assemblies without a required mount are refused, and a failure leaves nothing half-finished. P4 verifies mounts across characters, P5 checks shared skinning, P5.5 verifies independent bone chains and cloth, and P8 extends to mutated organs.

## Bodies and motions

A component graph represents torso, limbs and extra organs. A part declares a unique ID, parent node, semantic mount, local transform, side, units, capabilities and constraints. Skeletons are adapted to the character, so two hands are never hard-coded. Long nails define finger pad, fingertip and claw tip together. Rigid claws bind to the last joint, retractable ones add joints. The game manages attack detection, and a changed look does not automatically widen the hit area.

Characters with equal topology propagate weights first. Different meshes use surface mapping constrained by anatomical region. Test finger weights bleeding into each other, elbow and shoulder volume, collapse when bent, and intersections with attachments. Fix weights, topology or shape keys by hand where needed. Template parameters are kept apart from the calibration of each character.

A motion consists of intent, style, body adaptation and contact with the environment. A wave can be expressed by arm ID, amplitude, period, repetitions, hand shape and easing. Several motions are coordinated through bone masks, layer priorities, timelines and IK. Unreachable contact targets report their residual error. Blender generates, retargets, corrects, bakes and compresses offline. The runtime handles blending, foot IK, aiming, gripping and inertial correction. First person keeps detailed fingers, third person simplifies to fit the budget, and both share motion semantics.

Acceptance records joint limits exceeded, contact error in mm, foot sliding distance, intersections, loop error between start and end, face count, bone influences and runtime cost. Visual style, sense of weight and emotion still need a person.

## Faces and full character performance

The [five facial asset libraries](P6.5.md#five-facial-asset-libraries) share one asset service. During production, the facial rig template library and base shape library are optional inputs, and calibration results go to the character face adaptation library. During playback, the expression animation library arranges target poses of the expression preset library, which reach the actual controllers through the character mapping. One preset can also be used on its own as a still. A character that already has a full rig can be calibrated directly.

Dependency locks record production sources and playback requirements separately. A character instance stores the mapping version it uses, and public presets need not refer to a private face. Before an upgrade, list the affected expressions and characters. If calibration fails, keep the working combination.

From [P1 measurement](P1.md#data-reserved-for-faces-and-performance) on, original control evidence is kept. P2 searches by channel coverage, missing capabilities and adaptation cost. P3 locks versions of expression, mapping and character. P4 calibrates local spaces such as eyeballs and jaw. P5 verifies facial weights and shape transfer. Deformation details specific to a character are kept.

[P6.5](P6.5.md) turns expression intent, gaze and blinking into shared semantic channels, which the character mapping uses to drive shape keys, bones, mixed rigs or materials. Controllers, actual deformation channels and exported curves are stored separately. Missing independent control is reported as a fallback.

[P7.5](P7.5.md) combines emotion, lip shapes, gaze, head, body and gestures on one timeline, assigns control by region, and computes secondary motion such as clothing once the body pose is fixed. Each track can be replaced, locked and rolled back alone. Audio and animation are linked by a sync manifest. P10 separately accepts real-time latency, blending, detail switching and performance.

## Human involvement

Machine measurements, machine inferences and human revisions are stored separately. Reviewers can reject classifications, mark errors, correct semantics, add license information and choose a reuse plan. A review is bound to exact content, and a changed file does not inherit its approval. Reviewer, time, reason and history are kept, and original evidence is never overwritten. P0 uses a local command line for people. Authentication, roles and a visual review queue come later. AI has no tool to approve a release by itself.
