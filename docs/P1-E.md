# P1-E: Understanding assets, assembly descriptions and evidence of capabilities

**[P1-E.1](P1-E.1.md), [P1-E.2](P1-E.2.md) and [P1-E.3](P1-E.3.md) passed local acceptance of E01 to E14. E.4 has not started.** 14 of 32 dedicated cases are done, and 0 of 5 rechecks with real finished assets. SQLite is at schema 7, whose new table only serves [P1-F.1](P1-F.1.md). Structure and measurements were checked upstream in [P1-D.9](P1-D.9.md). This stage answers what a version of an asset is, what it consists of, what it can do under which conditions, and why a conclusion holds.

## Seven domain concepts

It uses the identities of asset, version, component and relationship of the [domain model](DOMAIN_MODEL.md#asset-semantics-and-evidence). Seven concepts are responsible for classification, judgment, evidence, combination, capability, quality and human decisions. A complete asset may have no separate parts. Inferring a relationship between parts does not automatically create an asset that can be distributed.

## Three architecture decisions

1. **The core runs offline.** The first version handles names, structure, attachment, materials and motion targets with explainable rules, without a model service, keys or a vector database. LLMs and visual recognition may later offer candidates with their source through adapters, and can neither verify a capability nor approve distribution directly.
2. **Classification is open to extension.** Built-in terms and those of users and the community use stable namespaces, IDs and versions. Display names and aliases may change. Declarative extensions are first checked for references, cycles and conflicts, and a vocabulary file cannot be used to run code. New categories should reuse existing components, relationships and rules first.
3. **Capabilities carry conditions.** Verification results are recorded by operation, object version, assembly, dependencies, method and tolerance. A record of a knight holding its original sword in a given motion only covers that combination. When sword, armature or motion are replaced, the conditions concerned are checked again.

## Eight sub-stages

Each stage first stores input, expected and measured results and reasons of failure so that they can be checked. E.1 to E.6 verify domain behavior first, E.7 adds persistence, and E.8 reruns everything.

### P1-E.1 Classification and vocabulary

Build hierarchical categories, multi-dimensional labels, relationship roles and an alias index. The basic vocabulary covers organisms, artifacts, environments and reusable resources. A character can be a humanoid, a knight, cartoon in style and equipped at the same time. Several answers and unknown are allowed, and extending the vocabulary does not depend on Python enums. Delivered are the vocabulary format, examples and diagnostics of conflicts.

### P1-E.2 Semantic inference and evidence

Read completed GLB analysis runs or Blender snapshots. Collect names, armature topology, parents, mounts, meshes, materials, animation targets and statements of the author by object. Rules output candidates, references to evidence, method version, confidence, reasons for uncertainty and counter-evidence. Equal input and rule version should give the same set of candidates. Without a binding, the location within the source is kept, and merging across versions by equal names is not allowed.

Sources of evidence and results follow the [capability contract](DOMAIN_MODEL.md#capability-contracts-and-evidence). Statement or inference, human confirmation or rejection, measured conclusion and current applicability are recorded apart. A query filters version, scope and dependencies first and then checks hard limits. Applicable human semantics are shown first, contradictions at the same level are listed as conflicts, and old evidence can still be explained. Human confirmation cannot turn a candidate into a measured result. Unknown has to list the evidence missing, and clearly unsupported the condition violated.

### P1-E.3 Assembly presets and component roles

Describe root asset, components, slots, connections, default combination, variants, required dependencies and exclusive groups. One-piece, preworn modules, separate clothes, mixed and unknown are supported. Completeness, worn appearance, way of assembly, use as a whole, recoloring and replacement are judged separately. A root asset alone may be a preset. Attached components can be nested, with checks for cycles, missing parts and conflicts in a slot. Only candidate definitions are generated. Choices by the user and changing instances are left to P2 and P3.

### P1-E.4 Capability profile and compatibility

Cover transform, appearance, joints, animation, attachment, replacement, deformation, face, physics and parametric operations. Record object, preconditions, required dependencies, scope, limits and verification method. Face candidates keep region, side, way of control and many-to-many mappings, and tell static presets, time curves and private character calibration apart. Refer to existing verification, and leave specialist test drives, retargeting and solving to later stages.

### P1-E.5 Quality profile and production cost

Describe geometry, appearance, materials, skeleton, skinning, face, animation, physics, editability and runtime cost separately. Each keeps scope, unit, method, version, measuring state and source. Source mesh, viewport evaluation, export and render are clearly told apart, and shared resources and instances counted separately. Estimates state assumptions and gaps, and style allows several labels. It gives [P2](P2.md) explainable figures, while budgets and scores are decided by the production profile.

### P1-E.6 Human revisions and versions

Support confirming, rejecting, correcting, adding, withdrawing, comparing history and reviewing conflicts. Records are appended with operator, time, reason, version, scope and reference to the previous decision. When a file moved and content and source still match, the judgment is kept. A rescan or upgraded rules yield new candidates and keep original measurements, old inferences and human records. A new material version leads to a review of the related appearance, a new armature version to one of binding and motions. When continuity of identity cannot be proven, inheritance stops. License, review, semantics and capability are handled separately.

### P1-E.7 Persistence and local queries

Review schema 8 by the next section and isolate SQLite behind a storage interface. Offer a local CLI to analyze, query, explain, revise, withdraw, show history and list what is to be reviewed. An explanation has to lead back to the original run or snapshot and the concrete object. Proper MCP tools are left to P1-F.

### P1-E.8 Final acceptance

Rerun E01 to E32, five kinds of real finished assets, P1-B to P1-D and the existing MCP regression. Record passed, failed, blocked and skipped separately. The stage only closes when both groups pass in full and the existing regression has no new failures. Keep environment, rule version, digests of input, location of evidence, and differences between expected and measured results.

## Minimal design for SQLite schema 8

Schema 7 is used by the [part marks of P1-F.1](P1-F.1.md). The suggestion is to add four tables and one view on top, with fields and indexes verified by real queries in E.7. Existing versions, component records, analysis bindings, snapshots, dependencies and derivations are reused. Existing categories, tags, licenses, reviews and identity records in annotations stay, without changing their constraints or original text.

| Candidate | Key fields and constraints |
|---|---|
| semantic_runs | Run ID, foreign key to analysis run or snapshot (exactly one), versions of vocabulary and rules, digest of settings, time, state and diagnostics. Only fully published results take part in current queries |
| semantic_assertions | Run, subject, predicate, value, scope, method, confidence and reasons for uncertainty. A bound subject is checked by a composite foreign key to version and component, and an unbound one is only valid within the input |
| assertion_evidence | Foreign key to the assertion, type of evidence, location in the original report or dependency, field path, supporting or opposing, method version and conditions. Several items are allowed, and dangling references are not |
| semantic_decisions | Subject, predicate, scope, optional target assertion or existing annotation, type and value of the decision, author, time, reason and reference to the previous one. Independent additions are allowed, and withdrawing appends a new record |
| effective_semantics | A read-only view that brings together published candidates, applicable human opinions and references to history by subject, scope and version, and exposes conflicts and review marks. The application layer judges conditions and dependencies of a concrete request |

Subject, version, predicate, typed filter values and run state stay as columns that can be indexed. Complex conditions and rarely used parameters may use versioned JSON. First verify four kinds of queries: a profile by asset, combinations by capability, evidence in reverse, and what is to be reviewed. Presets reuse existing assets and relationships, and capabilities and quality are organized by assertion and evidence, without their own tables for now.

Before migrating, back up the schema 7 library and review data, upgrade in a transaction, and check foreign keys and integrity. Identity and source of old annotations are kept, queries remove duplicates, and human records must not be bound to unrelated new versions. If publication of a run is interrupted, the last complete result is still shown. To go back, open a separate restored copy with the old program. Simply lowering the version number is not allowed.

## Dedicated acceptance matrix

| ID | Main stage | Input and steps | Pass condition |
|---|---|---|---|
| E01 | E.1 | Register subject, identity and style for a knight | Hierarchy and several labels exist together, and any dimension leads to the same version |
| E02 | E.1 | Look up aliases in Chinese and English and words with several meanings | Synonyms are normalized, and ambiguity returns several candidates with their origin |
| E03 | E.1 | Import an asset without recognizable labels | It stays unknown and its structure can be queried, without forcing a category |
| E04 | E.1 | Load the vehicle extension, then inject a repeated ID and a parent cycle | A normal extension needs no change to the core, and a faulty pack is refused with the original vocabulary still usable |
| E05 | E.2 | Name a decorative mesh without a mount Sword | Only a name hint results, without confirming that a sword can be held |
| E06 | E.2 | The author says it can be detached, while the structure only shows a merged mesh | Evidence and reason of the conflict are listed together, and it is not confirmed automatically |
| E07 | E.2 | Go from only a name to a mount and motion, and repeat the inference | The basis of confidence can be explained, results repeat for the same version, and inference and measurement stay apart |
| E08 | E.2 | Compare five visible fingers with three deforming finger bones | Both conclusions exist together, each with object, source and method |
| E09 | E.3 | A complete, dressed one-piece character without a body under the clothes | It can be a preset with a single root, reports no false missing part and promises no separate change of clothes |
| E10 | E.3 | Remove the dressed torso the preset requires | The missing part is named and the combination blocked, and the original preset is kept |
| E11 | E.3 | Put a tested replacement and one with the same name and another armature into a slot | Only the tested combination is confirmed, and the incompatible part is refused or to be reviewed |
| E12 | E.3 | Enable two exclusive heads, then restore the default | Conflict and slot are reported, and the default combination is unique and repeatable |
| E13 | E.3 | Remove an optional sword from a copy of the knight | The whole stays available, holding a sword misses a dependency, and the helmet is unaffected |
| E14 | E.3 | Nest several snake hair chains below a head, then inject a cycle | Every chain and mount can be told apart, and a cycle is refused with its path |
| E15 | E.4 | Request use as a whole, recoloring and changing clothes for one character | Three conclusions with their basis are returned separately, and none authorizes another |
| E16 | E.4 | A static sculpture and a low-poly character with a walking record | Only the latter can be marked verified within the tested range of motion |
| E17 | E.4 | Face and cloth were not captured, plus a request that clearly lacks a required condition | The former is unknown and the latter explains the hard limit. A single fault is not the same as unsupported |
| E18 | E.4 | Replace sword or motion after both were verified | The original evidence can be queried, and conditions are checked again for the new combination |
| E19 | E.4 | Request distributing a component on its own after the whole was approved | Capability, review and license are separate, and without its own permission it is not released |
| E20 | E.5 | Compare source, viewport, export and render data of one character | Scope, unit and method are recorded apart, and source counts are not used when an export is missing |
| E21 | E.5 | Two instances share mesh and textures | Unique resource cost and number of instances are listed separately, and the total does not charge twice |
| E22 | E.5 | Only triangles and texture sizes are known, without measured time | The basis of the estimate is kept, other dimensions are unknown, and no single quality score is given |
| E23 | E.5 | Change several style labels and the level of editability | Every dimension of quality can be queried on its own, and original geometry and skinning measurements do not change |
| E24 | E.6 | Correct a hair candidate to tentacles and rescan | Effective semantics use the applicable human judgment, and original inference and measurement can be queried |
| E25 | E.6 | Confirm, reject and withdraw, and inject contradicting opinions in parallel | History can be traced, withdrawing restores the previous state, and an open conflict does not pass automatically |
| E26 | E.6 | Move the same file and upgrade the inference rules | Human opinions are kept while the source still applies, and old and new runs are told apart |
| E27 | E.6 | Replace material, armature and a component that cannot be matched in turn | Only affected conclusions are reviewed, and unclear identity is not inherited automatically |
| E28 | E.7 | Upgrade a schema 7 library with GLB, snapshots, annotations, reviews and derivations and open it twice | It migrates only once, history is the same, and integrity and foreign key checks pass |
| E29 | E.7 | Interrupt the migration and the publication of a new semantic run in turn | A failed migration keeps schema 7, and a failed publication leaves nothing half-finished with old results still available |
| E30 | E.7 | Query after a restart, then open a backup copy as schema 7 | Decisions and evidence of the new library can be traced, and the old copy has the same history and passes integrity and foreign key checks |
| E31 | E.4 | A linked blink and independent channels for both sides, and static preset, curve and private calibration of the same smile | Independent control is not falsely reported, and side, many-to-many mapping and the versions the three assets apply to are kept |
| E32 | E.4 | A shared hip and an independent skirt chain, recomputed after a person corrects ownership | Subject and ownership of tips can be queried, the revision is kept, and changing clothes or simulation is not inferred from bone names |

## Recheck with five real assets

This is separate from E01 to E32. It reuses the [six files and license records of D.9](P1-D.9.md) and their [digests](../tests/test_finished.py). Blender version, scene and motion frames are fixed. A human reference is recorded first, then compared with candidates that were not corrected, diagnostics of counterexamples and results after revision. Changes only happen in copies, and the digest of the originals is checked. For each, the scope of conclusions is checked after a rescan and a new version. A missing sample or missing key evidence counts as blocked.

| ID | Real sample and comparison | Pass condition |
|---|---|---|
| R01 | The default outfit of Worker, with requests for use as a whole, recoloring and changing clothes | It is recognized as a complete preworn character without adding a body. Recoloring and replacing are judged by their own evidence |
| R02 | Medieval in the default pose and Walk at frame 12, then with Medieval_Body removed | The dressed torso is recognized, omitted hidden areas and really missing parts are told apart, and only the damaged combination is blocked |
| R03 | The heads of Suit and Adventurer compared at frame 12 of Walk, then a wrong binding with the same name | Only the direction measured in D.9, putting the Adventurer head on Suit, is confirmed, and the wrong binding does not pass |
| R04 | Knight with its original helmet and sword in the right hand, and a copy without the sword | Mounts of head and hand are told apart. Without the sword, character and helmet stay, and the condition for holding a sword is not met |
| R05 | Frames 0 and 12 of Survey of Fox, checking hip, three tail segments and positive weights | Body and attached chain are recognized, independent tip and range of motion are kept, neither cloth nor fitting a real skirt hem is inferred, and the mixed license is kept |
