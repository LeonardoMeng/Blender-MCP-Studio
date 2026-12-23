# Architecture principles and boundaries

The goal is one set of concepts that supports people, machines, buildings and natural objects. The first product remains a local MCP that Codex and Claude Code can start. These principles are used to review designs and to decide when to refactor.

## Direction of dependencies

| Part | Responsible for | Boundary |
|---|---|---|
| MCP, CLI, future workbench | Collecting intent, showing candidates and results, passing on user decisions | Protocol fields do not enter domain rules, and an entry point cannot grant itself approval rights |
| Application orchestration | Requirement specification, library search, comparison, planning, confirmation, execution, acceptance, storage | Requests storage and 3D operations through explicit interfaces, keeps empty results and failure reasons |
| Domain core | [Eight concepts](DOMAIN_MODEL.md), identity rules, capability contracts, constraints and validity | Can be reasoned about without MCP, Blender, network or database |
| Specialist modules | Geometry, joints, skinning, animation, simulation and domain calibration | Provide strategies by contract, and must not write bone names or limb counts of one character into general processes |
| Adapters and infrastructure | SQLite, files, public catalog, GLB, Blender and runtimes | Convert units, coordinates and errors, mark lost information, read and write within the authorized scope |

The application depends on the domain and on the interfaces it needs, and external adapters implement those interfaces. The startup entry chooses the implementation. Gaps between the current implementation and the target boundary are assessed in [P1-A.5](P1-A.5.md), without adding abstraction for replacements that have not happened.

## Design choices

| Problem | Idea used | Concrete decision |
|---|---|---|
| One object has several uses | Separation of data and processing as in ECS, composite pattern | Entities carry optional components, and processors work on the data and capabilities they need. Trees express composition, graphs express sharing and interaction |
| Objects of the same origin change separately | Prototype pattern, layered overrides | Instances lock a template version, and local changes affect only the instance. Reusable changes are saved as a derived version |
| One intent has several implementations | Strategy pattern and design by contract | Check capabilities and hard limits first, then choose bones, shape deformation or simulation by fidelity, cost and platform |
| Search and acceptance use different standards | Specification pattern | One requirement runs through candidate filtering, planning, testing and reporting, separating hard conditions, preferences and unknowns |
| Software and formats differ | Adapter pattern, dependency inversion | The core keeps shared semantics and original identifiers. Exports list which capabilities were baked, reduced or lost |
| An operation fails or has to be redone | Command pattern, checkpoints | Record scope, input and output versions and side effects. Reversible operations are undone, others are restored from a copy or checkpoint |

## Finished assets are valid starting points

A whole asset may be instantiated directly, even if it is a single mesh, has no separable components or its earlier source is not available. When the user asks for a dressed character, a complete dressed look is a valid candidate. Internal capabilities are checked only when the task calls for changing clothes, changing the body shape or simulating separately. The same rule applies to a furnished room, an assembled vehicle and a saddled horse.

First filter by license, target style, delivery format and required capabilities. Then compare using the whole asset, tuning and recoloring, replacing components, combining assets, local remodeling, adding missing parts and creating from scratch. Prefer the solution that meets the requirements at a lower total cost. Record missing evidence, download size, adaptation and verification cost, and why candidates were dropped. When the user explicitly wants something original or names a starting point, respect that.

Create a new instance from an [assembly preset](DOMAIN_MODEL.md#assembly-presets) and keep changes as local overrides or a derived version. Even if only one material changes, the full inputs, dependencies and change record can be traced.

## Rules that run through production

1. Search complete assets first, then consider combining components, changing parameters, existing production processes and new processes. Record why something was used or dropped. Choose by actual cost and quality instead of mechanically reusing what exists.
2. Keep measurements, inferences and human confirmations apart. A dependency upgrade only puts the related verification back up for review. Show affected instances before changing a shared asset, and protect originals and published versions.
3. Local by default, with the least permission. External files and metadata are read as data. Production processes go through trusted executors. Changing a scene, uploading and publishing each keep their own authorization.
4. The first version stays with Python, SQLite and the file system. It borrows references, layers and variants from OpenUSD. A full ECS scheduler, a graph database, a hard dependency on OpenUSD and a general node editor are postponed.
5. A refactoring proposal states the concrete failure, the smallest change, the compatibility cost, migration and rollback, and how it will be retested. Protect the verified P0.5 tools and P1-A data first. The number of new abstractions is no measure of progress.
