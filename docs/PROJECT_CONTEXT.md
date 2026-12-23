# Project background and handover

## Start here

A recently added design principle: [finished assets are valid starting points](ARCHITECTURE_PRINCIPLES.md#finished-assets-are-valid-starting-points). P1-D.9 additionally tested [five kinds of real finished assets](ASSEMBLY_PRESETS.md), P1-E identifies assembly presets and what can be replaced, and P1.5 will accept motions and the [CC0 starter catalog](REGISTRY.md#cc0-starter-catalog) side by side. The five samples passed local acceptance. The public catalog is not online yet. After P1-E.3, the asset search, component view and special part marks of [P1-F.1](P1-F.1.md) were built ahead of schedule. E.4 has not started.

The [P1-E plan](P1-E.md) is confirmed. [E.1](P1-E.1.md), [E.2](P1-E.2.md) and [E.3](P1-E.3.md) passed local acceptance, E.4 has not started. The work has eight sub-stages, with 14/32 dedicated cases and 0/5 rechecks on real finished assets done. The core runs offline, categories are open to extension, and capabilities carry the conditions they hold under. The database is at SQLite schema 7, which only added the table of part marks. The semantic tables designed for E.7 therefore move to schema 8.

Special parts such as animal ears and tails are mainly regenerated from a reference. They are not swapped directly between characters, and there is no shared ear-root interface.

Human bodies follow one paradigm instead of being modeled from zero each time. Chibi came first, and the [standard chibi body](CHIBI_BASE.md) is done: fixed skeleton, mesh and weights, parameters for body shape, outer parts attached to mounts, and automatic acceptance. The male and female bodies come from CC0 packs instead. MCP tools exist for [bodies and motions](STARTER.md) and for [parts, checks and library requests](OUTER_PARTS.md).

Work in the root of the Blender-MCP-Studio repository. This is an independent, general platform for AI-assisted 3D creation, scheduled separately from any project that uses it. While a design is being discussed, settle the design first and change code only once development has been agreed.

When you take over for the first time, read this page, then the [roadmap](ROADMAP.md), the [technical design](ARCHITECTURE.md), the [prototype acceptance and licensing](P0.md) and the [README](../README.md). Check the Git state and the tools that are really registered. What follows summarizes decisions and discussions. Examples that are not built yet do not stand for available interfaces.

## Why this platform exists

The core observation: when an existing Blender MCP creates a character from natural language, it tends to start modeling right away. Characters, local components and production experience from earlier work hardly accumulate. The ideal resembles a 3D team that has worked together for years, where every delivery leaves behind source assets that the next piece of work can search, modify and verify.

These decisions have been made.

- First deliver a lightweight MCP that Codex and Claude Code can start directly. P0.5 already separates the Python core from the MCP interface. A later standalone workbench and Blender add-on reuse the core and are both optional. Verify the real workflow in the two clients before adding other ways to interact.
- The platform serves general Blender work. Humanoid characters are the first domain to be verified. Scenes, buildings and props can follow.
- Keep the existing MCP. The new platform has its own Git repository, its own process and original code under MIT. Copying old GPL implementations is forbidden. Existing add-ons can be connected as an option. Watch for the separate licenses of third-party assets and model data.
- People take part in classifying assets, correcting semantics, choosing candidates and accepting quality. Original evidence, the reasons for human changes and the history are kept. New inferences must not overwrite confirmed judgments.
- Offline production is mixed with generation at runtime. The final goal is full character production driven by natural language, with candidates to inspect, parameters to change, rollback and saved versions along the way.

## Design notes

### Measure assets first, then decide what to make

The core order is: structure the request, search, compare, plan reuse and changes, human confirmation, production, automatic acceptance, visual review, versioned storage. The orchestrator must enforce the search. A prompt that reminds the model to search is not enough. When choosing candidates, weigh how easy they are to modify, whether the license fits the use, and the cost of adaptation. Match scores need evidence, and unknown fields stay unknown.

Assets range from complete characters down to hands, clothes, claws, materials, weights, poses, motion clips, styles, generators, production processes and acceptance rules. Keep the source .blend, parameters, dependency versions, differences between variants, previews and exports. A baked mesh may not lead back to its original parameters. Editability levels L0 to L4 are defined in the technical design.

### Attachments and clothing

The [general attachment system](ARCHITECTURE.md#general-attachment-system) and [P5.5 clothing fit, independent bones and cloth](P5.5.md) are confirmed. P1-C to P1-E collect structural evidence, and P3 onwards supports assembly across assets. The source asset of a garment is separate from the worn instance, and a garment can restrict the motion of the body. P5.5 verifies this by reusing one pleated skirt on three body shapes. So far this clothing system only exists as a plan.

### Faces and spoken performance

The [five facial asset libraries](P6.5.md#five-facial-asset-libraries) are confirmed. The facial rig template library and the base shape library support character production. The expression preset library stores target poses and the expression animation library stores change over time. The character face adaptation library stores versioned calibrations. The reuse principle: calibrate each compatible character version once, then use many expressions in a row. When topology, rig or controllers change, check the affected mappings. Private adaptations stay local by default.

[P6.5 facial rig, expressions and gaze](P6.5.md) and [P7.5 lip sync and full character performance](P7.5.md) are confirmed. [P1-C to P1-E](P1.md#data-reserved-for-faces-and-performance) first collect evidence of control channels and dependencies. Expression intent, character mapping and performance timeline are stored separately, and actual capabilities are verified on reuse. The public manifest of P1.5 reserves performance types and per-item licenses. All of this is still planned.

### Bodies, hands and mutations

- One semantic skeleton reuses one motion library. Animation controllers, deform bones and game export bones are kept apart. Different characters first calibrate joint centers, bone axes, rotation spaces, proportions and rest pose. Skinning is propagated by correspondence for equal topology and transferred by anatomical region for different meshes. The main things to check are finger weights that bleed into each other, collapsing shoulders and elbows, and clothing intersections.
- The complete Rigify Human template can serve detailed hands. Points to watch: coupled fingers and single-joint FK, optional fingertip IK, thumb opposition, palm bending, pose blending and corrective shape keys. First person and third person share motion semantics and choose detail by camera distance and performance.
- Long nails show why components matter. Rigid claws are bound to the last joint, movable claws add a chain. Finger pad, fingertip and claw tip are different contact points. A fist may be out of reach with claws, so residual error and intersections have to be reported. A zombie grab consists of wind-up, open claws, lunge, grab and withdrawal, and its style can adjust forward lean, stiffness and time offsets. Visible claw length is separate from attack range in a game.
- Added tails, bone wings, extra arms, six fingers, reversed joints and crawling on all fours are supported. Limbs are chosen through the component graph, mounts and capabilities. Entirely different creatures such as spiders, wyverns and octopuses belong to their own archetypes and are not being developed now.
- A wave is described by side, repetitions, duration, amplitude, palm direction, finger spread and easing. Motion intent, motion style, character adaptation and contact with the environment are separate layers. Whether a motion can be reused is measurable, while beauty and expressiveness still need a person. A future hand acceptance example: the right hand holds a cylinder 35 mm in diameter and stretches out the index finger, then the test repeats with long claws to check for intersections.

### A real case from a game project

Three exported character models from a separate game project were examined earlier. Each has 33 bones with the same names and hierarchy but different joint positions. The three finger bones of each hand hang directly below the hand bone, without full finger chains. The third-person zombie uses procedural motion. The case is suitable for testing skeleton matching and hand capability inference: equal bone names do not prove full compatibility. These are historical observations, and later analysis has to check the input versions.

For tests across projects, use sample folders that the user has named and has the right to use. Keep the originals and store outputs and reviews separately. Do not commit game repositories, downloaded mods or textures as source dependencies of the platform. Importing assets into a game, adapting them to an engine and testing them in play belong to the project that uses them.

## Record of the early prototype

- The TypeScript prototype is P0. It uses Node.js 22.12+, TypeScript and the MCP SDK over stdio. The tools are studio_status, inspect_glb and scene_summary. Human review runs through npm run review and is bound to file name and SHA-256. P0 only reads the structure of a GLB. There was no asset database or automatic search yet.
- Four groups of automated tests passed, as did reading back a GLB exported by real Blender 5.3.1 in the background. A simulated upstream succeeded. The real upstream was not connected on port 9876 at the time, so only offline behavior was verified. For the later online acceptance in Python see P0.5. The old MCP configuration was not changed, and Studio did not register itself with any host.

## Confirmed next steps

The core moves to Python, SQLite stays the local database, and a separate [public asset library](REGISTRY.md) with downloads on demand will be built. [P0.5](P0.5.md) passed installation on three platforms, plus acceptance on macOS with two clients and a real Blender upstream. Claude Code used a local mock model. The upstream runs a built-in summary script, so only connect trusted processes. P1-A passed local acceptance.

1. [P1-A](P1.md): SQLite schema 2 supports independent component identity, structural descriptions and provenance. Keep the existing implementation and user data.
2. The [P1-A.5 five-case review](P1-A.5-REVIEW.md) finished its paper exercise and keeps the [domain model](DOMAIN_MODEL.md), [architecture principles](ARCHITECTURE_PRINCIPLES.md) and [extension mechanism](EXTENSIONS.md). [P1-A.5-R](P1-A.5-R.md) completed the minimal refactoring for schema 3 and its isolated local acceptance. An old library is backed up before it is first opened, and old roots are not authorized automatically. Joint scanning tests with two clients are left to a later stage.
3. [P1-B](P1-B.md) passed isolated local acceptance on macOS. Schema 4 adds the parse cache and concurrency control. [P1-C](P1-C.md) completed seven sub-stages and 20 local acceptance cases, collecting structure and measurements first, following the four-layer model. [P1-C.1](P1-C.1.md) and [P1-C.2](P1-C.2.md) passed: validate --structure prints components and the reference graph within the source. [P1-C.3](P1-C.3.md): validate --geometry adds static sizes and statistics of resources and instances. [P1-C.4](P1-C.4.md): validate --rig shows joints, skinning and deformation evidence. [P1-C.5](P1-C.5.md): validate --materials shows material parameters, texture references and digests of embedded images. [P1-C.6](P1-C.6.md): validate --animations shows clips, targets and keyframes. [P1-C.7](P1-C.7.md) completed migration to schema 5, recovery and overall acceptance: analyze stores results, history and report query them, bind confirms a source, and trace follows a component. [P1-D](P1-D.md) planned nine sub-stages and 24 cases, where the live scene and offline projects share one model of generation process and evaluation state. It uses SQLite schema 6. All sub-stages passed local acceptance: [D.1](P1-D.1.md) with D01, D02, D04 and D23, where the offline entry is limited to trusted self-contained projects, [D.2](P1-D.2.md) with D03, D05, D06 and D07, [D.3](P1-D.3.md) with D08 and D09, [D.4](P1-D.4.md) with D10, D11 and D13, [D.5](P1-D.5.md) with D12 and D14, [D.6](P1-D.6.md) with D15 and D16, [D.7](P1-D.7.md) with D17 and D18, [D.8](P1-D.8.md) with D19 to D22, and [D.9](P1-D.9.md) with D24, all rechecks and five kinds of real finished assets. Mapping across versions needs evidence, and a rescan must not overwrite human revisions.
4. P1-E provides evidence for style, quality dimensions and capabilities. P1.5 uses motions and CC0 starter characters to verify planning metadata, catalog sync, downloads on demand and offline reuse.
5. [P2 asset search and creation planning](P2.md) has seven planned sub-stages. Its 21 main cases and 10 dedicated cases are all still to be run. [P2-F uncertainty, decision requests and interaction](P2-F.md) unifies automatic decisions, native MCP elicitation, a structured fallback and task recovery. None of it is implemented or tested yet. P3 and later stages carry out the plans.

## Research index

These are design references only. Check license and compatible version of each before use.

| Topic | References |
|---|---|
| Rigging and part extensions | [Rigify](https://docs.blender.org/manual/en/latest/addons/rigify/basics.html), [Feature Sets](https://docs.blender.org/manual/en/latest/addons/rigify/feature_sets.html), [Unreal Modular Control Rig](https://dev.epicgames.com/documentation/en-us/unreal-engine/modular-control-rigs-in-unreal-engine) |
| Parametric bodies and weights | [MPFB2](https://github.com/makehumancommunity/mpfb2), [SMPL](https://smpl.is.tue.mpg.de/), [MANO](https://mano.is.tue.mpg.de/), [Data Transfer](https://docs.blender.org/manual/en/latest/modeling/modifiers/modify/data_transfer.html) |
| Gestures and contact | [Hand Posing](https://github.com/SanjoSolutions/hand-posing), [GRAB](https://grab.is.tue.mpg.de/), [SignON BML](https://github.com/upf-gti/SignON-realizer/blob/main/docs/InstructionsBML.md) |
| Motions and runtime | [Mixamo](https://www.mixamo.com/), [Quaternius](https://quaternius.com/packs/universalanimationlibrary.html), [FreeMoCap](https://docs.freemocap.org/tutorials/blender/), [Three.js SkeletonUtils](https://threejs.org/docs/pages/module-SkeletonUtils.html) |
