# P1-A.5: Results of the architecture review and decisions

**Keep the unified domain model and SQLite, and add [P1-A.5-R](P1-A.5-R.md).** All five cases can be described with the same concepts, without separate core tables for people, cars and so on. The existing implementation suits structural registration and provenance queries within a version. R1 to R3 passed local rule acceptance in schema 3, and behavior on real folders is still to be retested. This document authorizes no development, migration or asset scan.

## Scope and evidence

- The design baseline is the [review plan](P1-A.5.md), [domain model](DOMAIN_MODEL.md), [architecture principles](ARCHITECTURE_PRINCIPLES.md) and [extension mechanism](EXTENSIONS.md). The implementation baseline is P1-A with SQLite schema 2. MCP still has only three read-only tools, and reviews are imported through a separate CLI.
- The existing Python tests were rerun, and all 3 core and 6 database tests passed. They cover shared meshes, identity across versions, invalid links, review isolation, migration rollback and more. Tests use temporary data and touched no user library.
- The cases below are reasoning on models and a review of source code. Example identifiers only tell versions and instances apart. No scenes were generated, no motion was solved and no tests were added. "Expressible" means that the data and rules needed for a judgment can be stated clearly. Whether a feature works still has to be tested.

## The five cases in turn

### A: Humanoid character

- **Object graph:** Character A → body v1 → right shoulder, elbow, wrist → hand v1. The waving motion v1 points to the right arm. It starts in a neutral pose with the arm available.
- **Expressible:** Waving twice. Shoulder, elbow and wrist are required, and spreading the fingers also needs finger control. Inputs are repetitions, duration (seconds) and angle (degrees). Outputs are the path, actual repetitions and angular error. Joint limits come from the character's calibration record. Path and visual evidence were not provided, so the effect is to be verified.
- **Negative case and rollback:** With only a Hand node, the ability to grab stays unknown. After changing to hand v2, review wrist mapping and hand contact and keep unrelated leg records. Restore hand v1 and its mapping, then check the old verification scope.
- **Gap:** Skeleton, hand and links within a version can be registered. The observation table only separates measurement and inference, and lacks verification records bound to a given assembly, motion and tolerance. Suggestion: define the semantics of capability queries in P2, record dependencies in P3, and retest in P6 and P7.

### B: Gorgon

- **Object graph:** Head H ← mount G ← 12 snake instances, each referring to snake template v1 and its own bone chain state. Membership is separate from the spatial parent. All idle at first and keep their local phase (degrees).
- **Expressible:** Roots follow H, members 1 to 3 look at one target, and 4 to 12 stay idle. Tracking is rated by local rotation and error of the target direction (degrees), and root drift in millimetres. Without calibration data, tracking and avoidance are to be verified.
- **Negative case and rollback:** Changing only target 1 leaves the other 11 instances and the source template unchanged. A missing jaw only blocks biting, which depends on it. Mounting H on number 1 would form H → 1 → G → H, which must be refused, keeping the old assembly. Removing the target override restores the group command.
- **Gap:** Bone chains in source files can be registered, but relationship text does not check cycles by type. Template version, group and instance state have no scopes of their own. Suggestion: validate the mounting graph in P3, test behavior conflicts in P8 and concurrent load in P10.

### C: Car

- **Object graph:** Car A → four wheel positions → the same wheel version v1. Each position has a local axis and its own rotation, all 0 degrees at first. The front steering drives two front wheels.
- **Expressible:** Four wheels can roll continuously. The ability to steer comes from wheel position and steering mechanism together. Verify with the rotation path, steering angle (degrees) and ground clearance (millimetres). Rear wheels must not gain steering through a shared mesh.
- **Negative case and rollback:** The left front wheel becomes v2, and the other three still point to v1. Review the fit of this wheel with its axle and the ground contact of the car, and keep the material evidence of the other wheels. Restoring the reference and local overrides of the left front wheel rolls back.
- **Gap:** The existing test of two nodes sharing a mesh only verifies sharing within a version. The combination of component and version in component_records is unique, so one template record cannot carry the state of four instances. Keep that constraint, and define assembly instances and version locks separately in P3.

### D: Door in a building

- **Object graph:** Room → frame → hinge → door, referring to door component v1. It starts closed and unlocked, with a local opening range of 0 to 90 degrees.
- **Expressible:** By the given limits alone, a target of 60 degrees is in range. When locked, the same request is blocked by state. After unlocking, a request for 110 degrees exceeds the limit by 20. Actual collision clearance is unknown, so whether someone can pass cannot be concluded.
- **Negative case and rollback:** Opening and returning only change the state of the instance. Changing the limit to 45 degrees is a configuration change, and the old verification at 60 degrees no longer applies. Restore the old limit and return to 0 degrees, and the identity of the door asset stays the same.
- **Gap:** Hinge structure can be recorded. There is no shared way yet to tell a missing capability, a blocking state, a parameter out of range and insufficient evidence apart. Suggestion: define the meaning of results in P2 first, and provide solvers later as needed.

### E: Parametric tree

- **Object graph:** Generator v1, branch template v1, branching rules, environment version, seed 42 → production record R1 → tree v1 → scene instances. Branch angles are in degrees, lengths in metres. The initial state is the existing output mesh.
- **Expressible:** Equal input leads to R1. After changing the seed, a new production record is kept and the original is still accessible. Bytes that happen to be equal can share content, while production records stay separate. If determinism is claimed, first agree whether file digests or geometric tolerance are compared, then test.
- **Negative case and rollback:** Without the generator, an existing self-contained mesh can still be shown, and replaying the process is blocked. With seed 42 and the locked dependencies restored, a replay can be requested, or tree v1 can be referred to again directly. Quality of reproduction is to be verified.
- **Gap:** previous_id can only record one predecessor within the same asset, and the source text cannot guarantee that several input versions exist. P3 designs dependencies on several inputs, and P11 adds trusted replay of processes.

## Conclusions across cases

| Comparison | Mechanisms that can be shared | Information that must stay separate |
|---|---|---|
| A and B | Bone chains, mounts, targets and local space | Structure needed by the motion, joint limits and individual state |
| B and C | Templates, instances, local overrides, dependency locks | Group commands, duty of each wheel position and ownership of resources |
| C and D | Input and error of rotating around a local axis | Continuous angle versus limited range, current lock state |
| E and the other four | Provenance, dependencies, versions and evidence | Production environment, delivery dependencies and runtime state |

Asset definition, assembly instance, current state and production record should be treated as different scopes of change. Changed file content only gives new observations, and a path alone must not declare a business version relationship. State, behavior and processes can stay extensions, and the eight core concepts need not grow now.

## Three rules to verify before P1-B

These are paths found by static analysis that could be triggered. No real data was damaged.

| Risk and basis | Trigger and effect | Smallest handling and retest |
|---|---|---|
| R1 Sources change with the folder. [Folders and locations](../src/blender_mcp_studio/schema.py#L6), [provenance query](../src/blender_mcp_studio/library.py#L139) | If the path of root R changes in place from A to B, past locations still link to the current folder through R, and old sources show B. An authorized path could also be mistaken for permission to access the new one | The root ID fixes the original path. A move creates a new root with its own authorization, and the old root is kept without access. Retest moving, withdrawal and offline: old sources still show A and cannot be read after withdrawal |
| R2 File observation is confused with confirmed identity. [Versions and sources](../src/blender_mcp_studio/schema.py#L20), [old review candidates](../src/blender_mcp_studio/schema.py#L59) | When content X at a path becomes Y, the candidate view may still return the past path of X, without location ID and validity. Opening the current path directly would read Y. The existing import does not approve anything automatically | First register content and location history, and confirm asset ownership separately. Candidates keep location ID, digest and validity, and content and authorization are checked before reading. Retest X → Y → X, equal names in several roots and rescans: candidates can be told apart, and Y cannot inherit the approval of X |
| R3 Missing files are judged without proof of coverage. [Scan tasks](../src/blender_mcp_studio/schema.py#L77), [scan acceptance](P1.md) | Tasks on one root may finish in reverse order, or exclusion rules may change midway. With only the root folder and overall state, existing records cannot prove that a location should have been seen in this run. Valid locations could be closed by mistake | The first version runs tasks on one root one after another, freezes scope, exclusion rules and authorization, and records the locations seen. Only a scope that was fully covered and finished successfully may confirm missing files. Retest cancellation, offline, permission errors, changed rules and completion out of order: unverified locations stay as they were |

## Refactoring suggestions and decisions

1. **Keep:** Python core, SQLite, transactional migration, content deduplication, component identity, foreign keys within a version and isolation of old reviews. Keep the read-only permissions of existing tools.
2. **Smallest adjustment:** First agree on write and query rules for R1–R3. Separate file observation, business ownership and review decisions first. Assess whether authorization history of roots and coverage records of tasks really need new storage. Append a migration only when clearly necessary.
3. **Next:** When [component registration](../src/blender_mcp_studio/library.py#L85) finds an old locator, it returns the original record, so new structure from an upgraded analyzer is not stored. Before P1-C, agree to separate stable records from analysis runs, and verify that old and new evidence can both be queried after analyzing again. Before P3, define endpoints, direction and cycle rules of relationships, and enforce checks only where cycles are not allowed.
4. **Postpone:** A full ECS, a general behavior engine, a graph database, five sets of domain tables and a large rewrite. The five cases do not prove that these are needed.

If a migration is needed, first back up the database and old review folder, upgrade a copy, compare the numbers of versions, sources, components and reviews, check foreign keys and integrity, and rerun the nine existing tests and new cases for R1–R3. Simulate a failure, restore the backup and verify that the old version still reads it. Never change a published migration or fill in past authorizations by inference.

**Decision:** The paper exercise on five cases is complete. Folder identity and authorization, location observations and review candidates, and task scope and concurrency are handled by the [plan for schema 3](P1-A.5-R.md). P1-B stays paused until the refactoring is accepted and a go-ahead is given.
