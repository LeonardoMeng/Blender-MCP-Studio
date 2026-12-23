# Roadmap

**Focus (set on 2026-12-23):** Studio is mainly for 3D production and game development. Animated shorts, storyboards, camera work and related features are possible later extensions. They are not being built now, because existing video generation models are already strong.

The [TypeScript P0](P0.md) is kept for comparison. The [Python P0.5 passed acceptance](P0.5.md), covering installation on three platforms, two clients on macOS and reading a real Blender scene. P1-A passed local acceptance, and [P1-B](P1-B.md) passed on macOS. The [P1-A.5 five-case review](P1-A.5-REVIEW.md) finished its paper exercise and settled how to handle R1 to R3. [P1-A.5-R](P1-A.5-R.md) passed local acceptance. The database is at SQLite schema 7.

| Stage | Scope | Acceptance |
|---|---|---|
| P0 | Independent MIT project, analysis of the existing MCP, read-only connection and human review prototype | A stdio client discovers the tools, offline use works, the real Blender CLI is tested separately, online bridge state and license boundaries are recorded |
| P0.5 | Python core separated from the MCP interface, with Codex and Claude Code first | The core can be tested without MCP. The two-client flow below and installation on Windows, macOS and Linux are verified. The three tools and the review CLI pass tests equivalent to P0, and old review records stay readable. Results with the real upstream are recorded separately |
| [P1](P1.md) | Local SQLite asset library and component registration | The first version supports independent component identity, structural descriptions and provenance. P1-A to P1-G below are accepted |
| P1.5 | Separate [public asset library](REGISTRY.md) with a [CC0 starter catalog](REGISTRY.md#cc0-starter-catalog) | Two versions of a motion, performance manifest, installation into an empty library and offline rollback. Adds [planning metadata](REGISTRY.md#catalog-metadata-for-planning) and verifies search from the catalog alone, deduplicated dependency download size and conflicting evidence |
| [P2](P2.md) | Asset search and creation planning | Explainable plans from incomplete intent. Local and enabled catalogs are searched together, whole solutions are compared by hard constraints, compatibility and cost, unknowns are managed, and execution is handed over |
| P3 | Components, dependencies and variants | [General attachments](ARCHITECTURE.md#general-attachment-system) with nested mounting, isolated instances, rejected cycles, locked dependencies, protected sources and rollback. Expression variants and character mappings are traceable |
| P4 | Human skeleton and joints | Semantic mapping, rest pose, bone axis calibration and joint limits. Poses and semantic mounts map between characters, eyeball and jaw spaces are calibrated |
| [Standard chibi body](CHIBI_BASE.md) (passed locally) | The parts of P4 and P5 that chibi needs, built early | Fixed VRM humanoid skeleton, topology, weights and mounts. Extreme combinations of body parameters and damaged samples are tested. A realistic body is scheduled separately |
| [Animals on four paws](ANIMALS.md) (passed locally) | Cats, dogs and similar animals, built early | One skeleton in any proportions, ten calculated motions, free shapes, checks, preview and GLB. A cat from a picture and a dog from a sentence. A moving face, hooves and more motions are open |
| P5 | Skin weight transfer | Copying weights for equal topology and surface mapping for different meshes, for bodies and clothes. Facial weights and shape transfer, automatic checks in extreme poses, retest after manual fixes |
| [P5.5](P5.5.md) | Clothing fit, independent bones and cloth | A pleated skirt reused on three body shapes, two detail levels and six kinds of motion, 36 combinations in total. Mixed drivers, intersections and stretching, motion limits, manual fixes and variant reuse |
| P6 | Detailed hand interaction | The right hand holds a cylinder 35 mm in diameter with the index finger stretched out. Contact and intersections are measured, then a long-claw variant is tested |
| [P6.5](P6.5.md) | Facial rig, expressions and gaze | Seven expressions reused on three rigs. Left and right blinks, gaze following, channel fallback and manual revisions |
| P7 | Motion library and style | Body motion working together with clothing response and motion limits, plus parametric waving, grabbing, pose blending and style adaptation, with animation output and an acceptance report |
| [P7.5](P7.5.md) | Lip sync and full character performance | Audio and picture in sync for Chinese and English, closed lips while smiling, gaze and waving on the beat, reuse across characters and playback after export |
| P8 | Mutated humanoid components | Claws, bone wings, tails, extra arms, six fingers, crawling on all fours and non-standard face mappings. Snake hair verifies nested assembly, individual control, group coordination and avoidance |
| P9 | Standalone visual workbench | Find, compare, annotate, approve and trace assets with React and Three.js, without an AI client. MCP can read the asset version a user confirmed through a task ID |
| P9.5 | Optional Blender add-on and several entry points | Choose the target scene in Blender, run a confirmed task and return the result. Workbench and MCP read the same task state. Without the add-on, the lightweight MCP still analyzes local assets |
| P10 | Hybrid runtime and export | Three.js as the first consumer: GLB, shared animation, IK, baked and real-time clothing, real-time lip sync latency and expression blending, LOD switching and performance budgets |
| P11 | Full production from natural language | From request to candidates, variants, acceptance and storage. A second similar task can explain which assets it reused |

## Architecture review milestones

The [domain model](DOMAIN_MODEL.md) is reviewed against the [architecture principles](ARCHITECTURE_PRINCIPLES.md). The [extension mechanism](EXTENSIONS.md) separates templates, specialist strategies and core changes. The table only covers modeling on paper. Features are still scheduled by stage.

| P1-A.5 case | Main question | Later verification |
|---|---|---|
| Humanoid character | How are joint structure, motion capability and evidence told apart? | P4, P6, P7 |
| Gorgon | How do several levels of mounting, individual targets and group behavior coexist? | P3, P8, P10 |
| Car | How can four wheels share a template yet be replaced and moved separately? | P3 instances and overrides |
| Door in a building | How are the ability to open, the locked state and the angle limit told apart? | P2 conditional matching and constraint explanation |
| Parametric tree | How are the production process and its results reused separately? | P3 provenance and dependencies, P11 process reuse |

The full positive and negative cases and exit conditions are in the [P1-A.5 review plan](P1-A.5.md). Car, door and tree test generality and do not add product stages.

## Facial asset reuse milestones

This work belongs to existing stages. Detailed cases are in [P6.5](P6.5.md#reuse-acceptance-for-five-libraries). Each library can be versioned on its own, using the public catalog and the local index.

| Stage | Delivery and acceptance |
|---|---|
| P1-C to P1-E | Reserve [evidence for identifying the five asset types](P1.md#evidence-for-identifying-the-five-facial-asset-types), and separate source structure, general expressions and character-specific calibration |
| P1.5 to P3 | The public manifest separates production and playback dependencies. Search shows where an asset applies. Downloads on demand, version locks, impact analysis and rollback are verified |
| P4 | The facial rig template library supports landmark fitting and bone axis calibration. Existing rigs are not generated again |
| P5 | The base shape library verifies transfer for equal topology, reordered vertices and different meshes, and checks that eyelid and lip regions correspond |
| P6.5 | Joint acceptance of character face adaptation, expression presets and expression animations. Three characters reuse seven presets and the same clip. Local fixes stay isolated, and speed changes and invalid calibrations are tested |
| P7.5 | Joint playback with voice, gaze and gestures. Changing the rhythm of an expression alone does not change lip timing or body beats |

## P1 order of work and acceptance

P1-A to P1-B, P1-C.1 to P1-C.7 and [P1-D.1](P1-D.1.md) to [P1-D.9](P1-D.9.md) passed local acceptance, as did [P1-E.1](P1-E.1.md), [P1-E.2](P1-E.2.md) and [P1-E.3](P1-E.3.md). E.4 has not started. Samples, failure scenarios and pass conditions of every stage are in the [P1 plan](P1.md). P1.5 is separately responsible for the public asset library.

| Stage | Delivery | Focus of acceptance |
|---|---|---|
| P1-A (accepted) | SQLite and the component data model | Creation and migration can be rolled back, importing old reviews is idempotent, components trace to an exact source version |
| [P1-A.5](P1-A.5.md) (reviewed) | Unified domain model and architecture calibration | Five cases played through and compared, risks handed to P1-A.5-R |
| [P1-A.5-R](P1-A.5-R.md) (accepted locally) | Minimal refactoring from SQLite schema 2 to 3 | Folder authorization, separation of file observations and identity, old review candidates, task scopes and leases. Passed 5 migration checks, 16 rule cases, positive controls and regression tests |
| P1-B | Authorized folders and incremental scanning | Deduplication across paths, change history, idempotent rescans, isolated broken files, offline folders not reported as deleted |
| [P1-C](P1-C.md) (accepted locally) | Deep GLB measurement | Seven sub-stages done, C01 to C20 all passed |
| [P1-D](P1-D.md) | Blender scene measurement (D.1 to D.9 accepted) | Read-only capture of the live scene, isolated analysis of project copies, tracing of generation process, evaluation state and origin across formats |
| [P1-E](P1-E.md) | Classification, assembly presets and human revisions (E.1 to E.3 passed locally) | Completeness, worn state, recoloring and replacement are judged separately. Provides [evidence for style, quality dimensions and capabilities](P1.md#p1-e-evidence-for-creation-planning), separates facial candidates from verified capabilities, and keeps human conclusions on recalculation |
| P1-F | MCP management and queries ([F.1](P1-F.1.md) passed locally) | Both clients scan within the authorized scope, page through components and trace sources |
| P1-G | Overall acceptance | Regression on three platforms, recovery from failures, permission checks and performance records |

### P1-C order of work

The [four-layer asset description](DOMAIN_MODEL.md#four-layer-asset-description) separates structure, measurement, semantics and capability. P1-C delivers the first two, P1-E handles semantic candidates and human confirmation, and the specialist stages verify capabilities. [Schema 5](P1-C.7.md) passed migration, rollback and atomic publishing.

| Sub-stage | Delivery | [Cases](P1-C.md#acceptance-matrix) |
|---|---|---|
| [P1-C.1](P1-C.1.md) (accepted locally) | General analysis interface, safe reading, resource budgets, assessment of the smallest change for schema 5 | C14–C16 |
| [P1-C.2](P1-C.2.md) (accepted locally) | Scenes, node hierarchy, shared references and identity boundaries | C03, C04, C13 |
| [P1-C.3](P1-C.3.md) (accepted locally) | Geometry, local and world space, statistics of resources and instances | C01–C03 |
| [P1-C.4](P1-C.4.md) (accepted locally) | Skeletons, skin weights, extra chains and morph targets | C05–C09 |
| [P1-C.5](P1-C.5.md) (accepted locally) | Material slots, texture deduplication and external dependencies | C10, C14 |
| [P1-C.6](P1-C.6.md) (accepted locally) | Animation clips, sampling and channel targets | C11, C12 |
| [P1-C.7](P1-C.7.md) (accepted locally) | Versioned analysis, separation of content and identity, atomic publishing and recovery | C13, C17–C20, recheck of all 20 cases and regression |

### P1-D order of work

The [two scene capture paths](P1-D.md#two-scene-capture-paths) share the model of [generation process and evaluation state](DOMAIN_MODEL.md#generation-process-and-evaluation-state). [SQLite schema 6](P1-D.8.md) is in place. D.9 passed locally. Samples and pass conditions are in the [acceptance matrix](P1-D.md#acceptance-matrix).

| Sub-stage | Delivery | Main cases |
|---|---|---|
| [P1-D.1](P1-D.1.md) | Capture interface and execution environment (passed locally) | D01, D02, D04, D23 |
| [P1-D.2](P1-D.2.md) | Scenes, collections, objects and data-blocks (passed locally) | D03, D05, D06, D07 |
| [P1-D.3](P1-D.3.md) | Source geometry and evaluated result (passed locally) | D08, D09 |
| [P1-D.4](P1-D.4.md) | Skeletons, skinning, constraints and drivers (passed locally) | D10, D11, D13 |
| [P1-D.5](P1-D.5.md) | Modifiers, geometry nodes and physics (passed locally) | D12, D14 |
| [P1-D.6](P1-D.6.md) | Materials, shader nodes and external resources (passed locally) | D15, D16 |
| [P1-D.7](P1-D.7.md) | Animation, shape keys and performance controls (passed locally) | D17, D18 |
| [P1-D.8](P1-D.8.md) | Snapshots, storage and links across formats (passed locally) | D19, D20, D21, D22 |
| [P1-D.9](P1-D.9.md) | Overall acceptance in real Blender (passed locally) | D24, recheck of D01 to D24, plus [real assets R01 to R05](ASSEMBLY_PRESETS.md#acceptance-with-five-kinds-of-real-assets) |

### P1-E order of work

[Asset semantics, assembly descriptions and capability evidence](P1-E.md) has finished E.1 to E.3. E.4 to E.8 are not developed yet. It uses [seven domain concepts](DOMAIN_MODEL.md#asset-semantics-and-evidence) and [three architecture decisions](P1-E.md#three-architecture-decisions). [Dedicated acceptance](P1-E.md#dedicated-acceptance-matrix) stands at 14/32 and the [recheck with real assets](P1-E.md#recheck-with-five-real-assets) at 0/5, counted separately from D.9.

| Stage | Delivery | Main cases |
|---|---|---|
| [P1-E.1](P1-E.1.md) (passed locally) | Open categories, hierarchy, multi-dimensional labels and bilingual aliases | E01–E04 |
| [P1-E.2](P1-E.2.md) (passed locally) | Explainable inference, located evidence and conflict diagnosis | E05–E08 |
| [P1-E.3](P1-E.3.md) (passed locally) | Assembly presets, component roles and dependency constraints | E09–E14 |
| P1-E.4 | Conditional capability profiles, compatibility, faces and extra chains | E15–E19, E31–E32 |
| P1-E.5 | Quality profile in ten dimensions and cost evidence | E20–E23 |
| P1-E.6 | Human revisions, withdrawal, review after version changes | E24–E27 |
| P1-E.7 | Local CLI, unified queries, and review and migration of the [schema 8 design](P1-E.md#minimal-design-for-sqlite-schema-8) | E28–E30 |
| P1-E.8 | Overall acceptance and existing regression | Rerun E01–E32, plus R01–R05 |

The core runs offline, categories are open to extension, and capabilities hold only within their conditions. The runtime database is at schema 7, which only added the [part marks of F.1](P1-F.1.md). Remaining MCP interfaces such as scan progress stay in P1-F.

### Milestones for reusing finished assets

These follow the principle that [finished assets are valid starting points](ARCHITECTURE_PRINCIPLES.md#finished-assets-are-valid-starting-points). [D.9](P1-D.9.md) passed 24/24 cases and 5/5 kinds of real finished assets locally. The real-asset recheck of P1-E and P1.5 have not been run.

| Stage | Delivery and acceptance |
|---|---|
| P1-D.9 | A fully dressed man, a fully dressed woman, a modular character, an equipped knight, and a character with a separate skirt or extra bone chain are each verified. A person obtains the samples. Structure, measurements and sources are recorded. The five kinds are listed separately, and missing ones must not be covered by self-made fixtures |
| P1-E | Forms [assembly preset](DOMAIN_MODEL.md#assembly-presets) candidates from the same evidence. Usable as a whole and able to change clothes are judged independently. Negative cases, human revisions and version changes are checked |
| P1.5 | Runs the two groups of the [first acceptance](REGISTRY.md#first-acceptance), motions and the CC0 starter catalog. Only the index is synced, files are fetched when chosen, versions and dependencies are locked |
| P2, P3 | P2 compares the cost of using a whole asset, tuning it, replacing components and making a new one. P3 verifies isolated instances, rollback of failed replacements and traceable derivatives |

## P2 order of work

[P2 asset search and creation planning](P2.md) is not developed yet. Its input is local evidence from P1-E and the optional catalog cache of P1.5. Seven stages follow the table. All [21 acceptance cases](P2.md#acceptance-matrix) are still to be run, independent of P1-D and the real asset group.

| Stage | Delivery and pass condition | Main cases |
|---|---|---|
| P2-A Creation intent and structured requirements | Keeps subject, order, negation, references and local revisions, and invents no unspecified requirement | Q01, Q02, Q03 |
| P2-B Analysis of the current project | Checks scope, freshness, comparable samples and units, and recognizes truncated or incomparable data | Q04, Q05, Q06 |
| P2-C Production profiles and default parameters | Six purposes with Balanced as the fallback. Every source, override and conflict is traceable | Q07, Q08, Q09 |
| P2-D Semantic search and structured filters | Multilingual recall, deduplication, authorized sources, offline use and explained empty results | Q10, Q11, Q12 |
| P2-E Compatibility and scoring of combined assets | Character, clothes, motion and scene are checked together. Partial scores, ranges and order can be recalculated | Q13, Q14, Q15 |
| [P2-F Uncertainty, decision requests and interaction](P2-F.md) | One form of decision request and response. Automatic completion, capability negotiation, MCP elicitation, structured fallback, decision history and task recovery | Q16, Q17, Q18, plus F01 to F10 |
| P2-G Plan generation, explanation and overall acceptance | Fixed versions, dependencies, costs, acceptance and recovery points. Checks expiry and equal results in both clients | Q19, Q20, Q21, recheck of 21 main and 10 dedicated cases |

### P2-F order of work

1. The core first defines Decision Request and Decision Response, and separates what can be solved automatically, what only the user can choose, what lacks technical evidence and what lacks authorization. Open items can be produced without any interface.
2. Native forms and the structured fallback are connected. The channel is chosen by what the connection can do, and both paths use the same validation rules.
3. Checkpoints across calls, recovery after a restart, refusal, cancellation, timeout, concurrency and expiry are verified. [Dedicated acceptance](P2-F.md#dedicated-acceptance) stands at 0/10, independent of Q01 to Q21. In P2-G both clients are tested and the interaction path actually used is recorded.

## P0.5 acceptance with two clients

Provide installation, configuration and troubleshooting notes for Codex and Claude Code, and verify this flow once in each real client.

1. The client starts the stdio service and discovers the three P0 tools, without a workbench, a new add-on or an extra background service.
2. With the same GLB, compare the structural summary, file hash and review result of both clients with a direct call to the core. Verify that paths outside the allowed folder are refused.
3. Disconnect the Blender bridge. Scene queries report unavailable and local checks still succeed. After a client restart, existing review records are still readable.

## End-to-end sample

The first end-to-end scene uses a self-made or licensed character. Three characters with similar skeletons test reuse across models, separating equal bone names from compatible rigs. External models without the right to publish do not enter the public repository.
