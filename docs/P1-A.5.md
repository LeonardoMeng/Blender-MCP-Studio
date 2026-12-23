# P1-A.5: Domain model and architecture review

**The paper review of five cases is complete.** See the [results](P1-A.5-REVIEW.md). The baseline is P1-A, SQLite schema 2 and the three read-only tools of P0.5. All five cases are design samples. They do not stand for existing models or passed tests. R1 to R3 were accepted for data and rules in [P1-A.5-R](P1-A.5-R.md), which did not yet release P1-B.

The inputs are the [domain model](DOMAIN_MODEL.md), [architecture principles](ARCHITECTURE_PRINCIPLES.md), [extension mechanism](EXTENSIONS.md) and the [P1-A acceptance record](P1.md). The review answers two questions. Which business differences can be expressed by combination? Which gaps would affect the correctness of data in the next stage?

## Gaps in the baseline and suggested handling

| Concept | What the implementation shows | Focus and suggestion |
|---|---|---|
| Asset | assets, blobs, locations, version_sources | Keep logical asset, byte content, path history and confirmed source apart. A copied file does not automatically create an instance |
| Version | asset_versions has a digest and a reference to the previous version of the same asset | Keep the version chain. Review derivation from several inputs and dependency locks. Assembly across assets is planned for P3 |
| Entity | Node components in source files can be registered, but there is no separate model of assembly instances | Tell source node, template instance, instance override and momentary state apart. Never use an asset ID as an instance ID |
| Component | components and component_records separate persistent identity from the locator within a version | Keep type and locator unique within a version. Verify the basis of identity for equal names, reordered nodes and different topology |
| Relationship | Both ends of component_links are limited to one version, relationship names are text | Keep the foreign keys and define the terms. Model references across versions and temporary targets separately, without loosening existing limits |
| Capability | Classification and inference can record hints, but there is no versioned capability contract | Describe by input range, strategy and verification method. Later searches separate declared, inferred and verified |
| Constraint | structure can store structural descriptions, but constraints are not evaluated in one place | Define units, reference space, hard limits and preferences. Build solvers as needed |
| Evidence | observations, annotations and legacy_reviews keep measurements, inferences, human input and old reviews | A full verification scope and rules for invalid dependencies are missing. If it is unclear what a review belongs to, keep the original event |

This is a first comparison. During the review, mark each item as keep, add a convention, implement later or must refactor, with the basis and affected stages. Fitting into a free text field alone does not count as expressible.

## Review steps

1. Freeze the baseline, and record current constraints, foreign keys, tool permissions, compatibility with old reviews and what is not implemented. Keep the existing acceptance records.
2. For each case, use the same form to list requirement, source assets and versions, instances, components, direction of relationships, parameters and units, initial state, behavior, capability contracts, constraints and evidence. Give a reason where a field does not apply.
3. Play through a normal request, faulty input and one local change. List expected results, evidence that should become invalid, results that should stay and the way to recover. This only verifies whether the design leads to a clear judgment.
4. Compare shared concepts and strategies across cases, and classify every difference by the order of extension. Record what needs a dedicated algorithm and where storage falls short.
5. Give the conclusion, risks and refactoring decision. Prototypes, database migrations and code changes become separate tasks that wait for a go-ahead.

## Five acceptance cases

The counts, angles and seeds are fixed inputs for this review and must not become global defaults.

| Case | Model and normal request | Negative case, change and pass condition |
|---|---|---|
| A Humanoid character | The character refers to a skeleton and hand components, and the right arm waves twice. List shoulder, elbow, wrist and optional fingers, joint ranges, path and visual evidence separately | With only a node named Hand, fine grabbing stays unknown. After replacing the hand, review the contact verification that depends on it and keep unrelated leg records. The references for restoring the old version can be listed |
| B Gorgon | A group hangs on the head. 12 instances share a snake template, each with its own bone chain and phase. The first 3 look at a target, the other 9 idle, and all roots follow together | Changing the target of one snake changes neither the template nor other members. Without a lower jaw, biting is disabled for that member and gaze stays. Mounting the head back onto a descendant is refused, naming the circular path |
| C Car | Four wheels share one tire version, each with its own local axis and rotation. The front wheels can also steer, and rolling allows continuous rotation | After replacing only the left front wheel, only that reference changes. Review the affected fit with the axle and ground contact of the car, while the other three stay locked to the original version. Steering must not spread to the rear wheels |
| D Door in a building | Frame, door and hinge are assembled in space, with a local opening range of 0 to 90 degrees. After unlocking, a request for 60 degrees can be reached | When locked, report a failed precondition. After unlocking, a request for 110 degrees reports 20 degrees over the limit and must not silently succeed. Opening and closing only changes state and creates no new door asset |
| E Parametric tree | Generator version, branching rules, parameters, environment and seed 42 are the production input. The output is a tree asset, and several instances share a branch prototype | Equal input leads to the same production record. A changed seed gives a derived result without overwriting the original. Without the generator, showing an existing mesh is told apart from a process that cannot be replayed. If determinism is claimed, list measures of reproduction separately |

## Judging across cases and delivery

- A and B share bone chains, mounts and target relationships. B and C share instances and local overrides. C and D share the contract for rotating around an axis but have independent limits. E shares versions, dependencies and provenance with the others.
- Each case submits an object graph, lists of capabilities and constraints, evidence states, results of negative cases, impact of changes and rollback notes. Mark each item as "expressible in the design", "has a gap" or "to be verified", and state separately how far the implementation supports it. Reasoning about structure cannot replace measurements of motion, collision, performance or look.
- All five must be able to explain identity, scope, failure and impact of changes. No case may demand its own core tables. A new general concept needs a reason across cases or an unavoidable risk to integrity.
- Summarize what to keep, the smallest changes, what to postpone and open risks. For gaps that could damage provenance, version isolation, permissions or review history, list steps to reproduce, impact and conditions for a solution. If data migrates, add plans for backup, rollback and regression.
- The review only counts as passed once all five cases and the comparison are complete, key risks have a clear handling and nothing open blocks the next stage. Otherwise name the cases that need revision or more evidence. Passing does not start P1-B automatically.
