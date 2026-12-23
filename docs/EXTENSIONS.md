# Extension mechanism

This page defines how new capabilities are proposed, assessed and verified. The [character plugins](PLUGINS.md) are the first extension point built by these rules, and their manifest can only refer to registered code. Other domains have no loader or executor yet.

## Where a new requirement goes

Start with the smallest change and stop as soon as one level is enough. Several existing extensions can be combined to meet one requirement.

| Order | What differs | Preferred approach |
|---|---|---|
| 1 | Only name, purpose, look or search dimension | Add a category, label or specialist library view |
| 2 | Repeated structure, count or size | Create a template, parameters, instance overrides or a variant |
| 3 | A new connection between existing components | Reuse an existing relationship first. If a new one is really needed, define endpoints, direction, cardinality, validity, cycles and deletion rules |
| 4 | Same goal, different implementation | Add a strategy or external adapter to the existing capability and reuse the same acceptance specification |
| 5 | Several steps have to be reused together | Save a versioned production process that declares inputs, outputs, dependencies, checkpoints and permissions |
| 6 | Existing capability contracts cannot describe a new observable result | Define a specialist capability, constraints and a verification method, with samples for success, failure and missing evidence |
| 7 | Several domains cannot safely express the same semantics | Submit a core change for review. Prove the limits of existing combinations and state the cost of migration and compatibility |

## Extension description and compatibility

Every extension description contains a namespace and stable identifier, definition version, applicable objects, required and optional dependencies, parameter types and units, defaults, reference space, inputs and outputs, evidence sources, constraints, failure reasons, license and maintainer. When state is involved, add initialization, reset, time base and conditions for reproduction.

- A new optional field states what its absence means. Changing units, direction, required inputs or the meaning of success uses a new contract version, with an explicit conversion or a reported incompatibility.
- Unrecognized optional data is kept as it is, with a notice. If it cannot be kept, overwriting the original is blocked. Unknown required capabilities, missing dependencies, version conflicts and unsolvable cycles are reported with their exact path before execution.
- Different strategies for one capability are compared with the same inputs, budgets and tolerances. A fallback lists the capabilities lost and is accepted again. On failure, the old combination and evidence are kept.
- The public catalog may distribute declarations and data. A manifest must not name arbitrary commands, Python scripts or access paths. Execution steps may only refer to operations approved on this machine, and read and write scope, resource limits and authorization are checked step by step. For repeated execution, state which steps can be retried safely.

## Worked examples

**Snake hair** can be searched by hair look, acts as a head attachment during assembly, and consists of several instances of a snake template. Following the root, active gaze and inertia are controlled by different strategies that declare their mixing order by time and region. The group passes on targets, and members keep their phase, limits and local overrides. A missing mouth structure only affects the ability to bite. No core object made just for snake hair is needed.

**Doors and wheels** share the ability to rotate around an axis. The angle limit of the hinge and the locked condition come from the constraints and state of the door, while the axle can turn continuously. Whether a person can pass needs a separate specification that measures clear width. It cannot be inferred from the door being able to turn.

**Parametric trees** reuse the generation method as a versioned process. An existing tree mesh can be shown directly, and the generator is only needed during production. Without the generator, existing geometry can still be used, and a request to generate again clearly reports the missing dependency.

## What a review needs

Every proposal comes with the requirement, how it is expressed today, the smallest difference, a dependency graph, trust boundaries, acceptance samples and a rollback plan. Mark which of the five cases in [P1-A.5](P1-A.5.md) are affected. A requirement from a single domain first stays in its specialist module. Consider moving it up only when it repeats across domains or puts data integrity at risk.
