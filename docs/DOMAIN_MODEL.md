# Domain model

This document defines the terms used across the layers of the project. The eight concepts describe and review requirements. They do not call for eight new tables. What SQLite can currently express is listed in the [P1-A.5 gap table](P1-A.5.md).

## Identity and boundaries

| Concept | Question it answers | Identity and lifecycle |
|---|---|---|
| Asset | Which result can be stored and reused? | The logical ID is stable across versions. Models, templates, motions, parameters, production processes and acceptance rules can all be assets |
| Version | Which content is used this time? | Fixes asset ID, version ID, content digest, source and dependencies. Changing published content creates a new version. The file path may change |
| Entity | Which object in this assembly or scene? | The instance ID is unique within the assembly, refers to an exact source version, and has local overrides and state. Copying an instance creates a new ID |
| Component | Which structure or data can be described independently? | The persistent component ID is separate from the record ID within a version. Components describe transforms, geometry, joints, deformation, materials and so on by type. They can be instantiated when they need separate assembly or control |
| Relationship | Who is connected to whom, and how? | Stores endpoints, type, direction, valid scope and basis. Containment, reference, motion drivers and interaction are expressed separately |
| Capability | What can be done under which conditions? | Defined by the version of the capability specification, the provider and the conditions. The implementing strategy can be replaced |
| Constraint | Which limits or preferences apply? | Names target, space, units, range, conditions, and whether it is hard or a preference. Exceeding it returns the difference |
| Evidence | What supports the conclusion? | Links the target version or instance configuration, method version, input, measured value, time and origin. Contradictory results and human decisions are kept |

For example, four tires can refer to the same tire asset version while having four entity IDs and independent local transforms. Replacing the left front wheel changes one reference in that assembly version. Copying the tire file only adds a location. That alone does not prove a new entity or asset.

## Asset semantics and evidence

[P1-E](P1-E.md) adds seven concepts that describe assets to the eight basic ones. Assembly presets follow the definition below, and capability profiles refer to capability contracts. They evolve separately from the requirements and plans of P2.

| Concept | Responsibility and boundary |
|---|---|
| Taxonomy | Organizes hierarchy, labels and aliases with a versioned vocabulary. Stable IDs are separate from display names |
| Semantic Assertion | States which role or property an asset or component of one version has within a scope. Parallel candidates and counterevidence are allowed |
| Evidence Reference | Leads from an assertion back to the original run, snapshot, component, field or human source, with method, conditions and whether it supports or opposes |
| Assembly Preset | Describes a reusable starting point by root asset, slots, components, relationships, defaults, exclusions and dependencies. A finished asset with a single root is allowed |
| Capability Profile | Gathers preconditions, related versions, verified scope, limits and missing evidence by operation |
| Quality Profile | Separates ten quality dimensions, measurement scope, and measured from estimated values, as input for production profiles |
| Human Decision | Appends a confirmation, rejection, correction or withdrawal, with object version, author, reason, time and history |

In an example, "sword" is a semantic assertion, "right hand mount" is structural evidence, and "the original sword follows in the given motion" belongs in the capability profile. Permission to use a character is not a license to distribute its sword separately.

## Creation planning concepts

[P2 asset search and creation planning](P2.md) organizes six kinds of planning information on top of the eight basic concepts. They describe tasks and decisions and do not require six new tables. Plans refer to fixed versions of assets, components, relationships, capabilities, constraints and evidence, and do not rewrite asset facts.

| Concept | Responsibility and boundary |
|---|---|
| Creation Intent | Stores the user's own words, the desired result, subjects and interactions, order and prohibitions. A user revision creates a new intent version |
| Creation Context | Fixes the authorized project, scene snapshot, target platform, available assets and preferences, with coverage and observation time |
| Production Profile | Versioned purpose, quality targets by dimension, budgets, default strategies and scoring weights. Measured asset values are separate from profile targets |
| Requirement | Turns intent and completed information into checkable conditions for a target, with required or preferred, source, unknowns, conflicts and the evidence for judgments |
| Candidate Plan | Combines selectable asset versions, assembly presets, motions and production strategies, with dependencies, adaptation cost, score range, risks and reasons for elimination |
| Creation Plan | Fixes the basis of the choice, dependencies, steps, acceptance and recovery points, and lists open items and authorization state. Every recalculation leads back to the previous one |

The same intent can produce different plans in different contexts. User requirements, inferences from context and system defaults are stored separately. A capability required by a plan is no proof of that capability, and choosing a plan does not grant permission to execute it.

### Decision requests and responses

[P2-F](P2-F.md#decision-requests-and-responses) connects requirements, candidate plans and creation plans with a pair of linked records. A Decision Request fixes the task, target field, open question, options, impact and who may decide. A Decision Response links to the same request and plan revision and records an answer, refusal or cancellation and its source. A transport timeout does not create a user answer.

A plan can have several open items, and every valid request accepts at most one decision. Automatic completion also records its source. When the user changes a choice, a new revision is created and the old decision stays traceable. The interaction channel and the decision maker are recorded separately, and a client relaying something does not automatically count as confirmation by the user. A request ID grants no access to the task. This section only defines semantics, without presuming database tables or an MCP message format.

## Assembly presets

An assembly preset is a versionable asset that describes a starting configuration with parts, relationships and parameters already chosen. It uses the eight concepts above. The preset stores the definition of the assembly, the instance stores the state of this use. A single complete root asset with an empty part list is allowed. There is no need to split meshes in advance, fill in a body hidden by clothes or add new database tables.

| Content | Convention |
|---|---|
| Root and source | Fixes the preset version, root asset version, content digest and source. A finished asset can refer to the original file directly, without a copy |
| Components and relationships | Refer to exact versions, or components within a version, by instance identifiers unique in the preset. Record containment, mounts, local transforms and required or optional dependencies |
| Binding | Names the target skeleton, joints, skinning, constraints and evidence. Supports shared skeletons, independent chains and mixed binding. Unresolved references stay unknown |
| Variants and parameters | Store the default combination, candidate replacements, suitable slots, exclusions, adjustable ranges and material overrides. Parts without a declared slot are not automatically replaceable |
| Capabilities and evidence | Record use as a whole, recoloring, module replacement, changing clothes and simulation separately. Each has its verified scope, dependency versions, basis and review state |

For example, a dressed mage can consist of a clothed torso, a skirt and a staff. The torso is replaced together with its clothes, the skirt shares the hip bone and has its own bone chain, and the staff is mounted on the hand. If there is only one merged mesh, the whole mage can still be registered, and its ability to change clothes is left open. How clothes look, whether their geometry is separate and whether they can be replaced are three separate judgments.

On instantiation, lock dependencies and assign instance IDs. Before a replacement, check interface, mounts, conditions, license and circular references. Only the chosen instance changes, and a failure restores the original combination. Publishing a variant keeps the parent version, differences and evidence. Upgrading a preset does not automatically change existing projects, and affected capabilities have to be reviewed. For the boundaries between stages see the [implementation and acceptance plan](ASSEMBLY_PRESETS.md).

## Four-layer asset description

The same asset, component or instance is described in four layers, by question. Each layer refers to its sources as evidence, and updating one keeps the history and human conclusions of the others.

| Layer | Question it answers | Limits of the evidence |
|---|---|---|
| Structure | Which objects exist and how are they connected? | Source version, locator, type, hierarchy and references |
| Measurement | What are the counts, sizes, positions, weights or times? | Target, method version, units, frame of reference, pose and measurement state |
| Semantics | Which role does the object play in this scene? | Separates source name, basis of inference, confidence and human decision |
| Capability | Which task can it perform under which conditions? | Links capability contract, configuration, constraints and verification results |

For example, several joint chains may hang below a head mount, and their number and length can be measured. Reading them as snake hair needs semantic evidence, and confirming that each branch can track its own target also needs verification of the control method. [P1-C](P1-C.md) captures the first two layers, and later stages add semantics and capabilities as needed.

## Generation process and evaluation state

[P1-D](P1-D.md) adds shared provenance to the four layers. Structure records inputs and processing order, measurement states the observation conditions, and conclusions on semantics and capability are limited to the states covered by evidence. This dimension needs no fifth layer, nor a table for every process.

**Generation process** links components in one or more exact versions or snapshots to an output through ordered operations. It records dependency versions and availability, operation strategy and version, parameters, modifier order, execution environment and evidence. Missing steps stay unknown. Changed file content creates a new version, and unsaved edits use a snapshot identity. Derivation across files must have a verifiable basis.

**Evaluation state** says whether the source definition (Source), the result of the dependency graph (Evaluated) or the export (Exported) was observed. It also records scene, view layer, frame and subframe, pose, units, coordinate space and evaluation settings. Compare these conditions before comparing two measurements.

| State of a skirt | Traceable evidence |
|---|---|
| Original | Base mesh, local coordinates and vertex groups |
| Parametric | Modifier stack, node inputs and parameters |
| Bound | Skeleton reference, weights and pinned areas |
| Evaluated | Deformed mesh at a given frame and pose, collision dependencies |
| Baked | Cache source, covered frames and validity |
| Exported | GLB version, export settings and the basis for matching components |

These states can coexist, branch or be skipped. A bound skirt can keep both parametric nodes and a baked cache. An exported mesh only proves what was kept at export. It does not show that controllers exist, that the source project is editable or that the garment can be reused directly. Editability levels still need their own evidence.

## Three scopes of relationships

| Scope | Typical relationships and direction | Constraints |
|---|---|---|
| Structure within a version | Child partOf parent, mesh boundTo skeleton | Both ends belong to the same version. Containment has no cycles, and reverse containment is found by query. Shared resources are expressed as references |
| Assets and assemblies | Instance instanceOf source version, new version derivedFrom old version, user dependsOn dependency version | References lock versions, derivation has no cycles. Assembly dependencies must allow a loading order. List the impact before unloading |
| Instances and time | Attached object attachedTo mount, controlled object drivenBy controller, observer targets target, member memberOf group | The spatial parent chain has no cycles. Gaze can be mutual. Feedback drivers must declare a solving order or solver. Collision pairs are unordered |

The parent in composition, the parent in transforms and the behavioral target of one object can differ. When a reference breaks, keep its source and mark it unresolved. Never silently substitute an object of the same name. Component relationships within a version cannot cross the version boundary.

## Capability contracts and evidence

A capability definition lists semantic ID, specification version, inputs and outputs, units and frame of reference, required and optional structure, preconditions, success conditions, allowed fallbacks, failure reasons and verification method. The provider declares its strategy and scope. One verification is bound to the provider version, assembly overrides, related dependencies, test samples and method version.

For example, "rotate around a given axis" can serve both a wheel and a door. The input is a local axis, a target angle with units and a duration, the output is a transform track and the angular error. The travel and lock state of the door limit the request, while the wheel can turn continuously. Both can share the evaluation method, but their verification results remain independent.

| Evidence or result | Meaning |
|---|---|
| Unknown | No applicable evidence, lists what still has to be tested |
| Declared | Comes from the author or a manifest, keeps the source |
| Inferred | Comes from structure or rules, keeps the basis, confidence and reasons for uncertainty |
| Verified | Passed within a stated input range and tolerance, not to be extrapolated to other conditions |
| Unsupported | Evidence confirms that a necessary condition is missing, or the request exceeds a known hard limit. A single failed execution is not enough for this conclusion |
| Invalidated | A related dependency changed. The old verification can still be looked up, the new configuration awaits review |

These records can coexist. A query filters by version and conditions first, then checks hard constraints and the validity of evidence. An unresolved conflict is reported as a conflict and never passes automatically. Human revisions of semantics are stored apart from original measurements. Capability verification, aesthetic acceptance by the user and permission to publish are judged separately.

## State, behavior and production process

Object structure describes a fairly stable composition. State belongs to one instance and moment, for example a door that is closed and locked. Behavior describes how state changes for given input, state and constraints. The ability to open can exist even if the current lock blocks this request. Initial state, events and time base are stored only when a replay is needed.

A production process separately records input versions, steps, parameters, executor, outputs, reviews and recovery points. For example, a tree generation process consumes a template and seed, outputs a tree asset version, and the scene then refers to that version. Production and playback dependencies are listed separately. State machines, process execution and real-time solving are left to the stages that need them.

Clothing libraries, motion libraries and the [five facial asset libraries](P6.5.md) can all be specialist views filtered by type, label, capability and license scope. They share the rules for identity, versions and evidence, and keep their own calibration and acceptance requirements.
