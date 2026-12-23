# P1-C: Deep measurement of GLB files, plan and acceptance

**[P1-C.1](P1-C.1.md), [P1-C.2](P1-C.2.md), [P1-C.3](P1-C.3.md), [P1-C.4](P1-C.4.md), [P1-C.5](P1-C.5.md) and [P1-C.6](P1-C.6.md) passed local acceptance on macOS, and [P1-C.7](P1-C.7.md) passed the final local acceptance.** The stage ended at SQLite schema 5. The order of stages is in the [roadmap](ROADMAP.md#p1-c-order-of-work).

The goal is to find out the components, references and basis of measurements of an authorized GLB. From the node of the right shoe, for example, the shared mesh, primitive, material and original file can be traced, and also which nodes a change to the shared mesh would affect.

## Four-layer asset description

It uses the [domain model](DOMAIN_MODEL.md#four-layer-asset-description). For a skirt with its own joints, the four layers answer these questions.

| Layer | Example | Boundary of delivery |
|---|---|---|
| Structure | Two skins refer to the same hip node, and one of them also refers to an extra joint chain | P1-C keeps the location within the source, direction of references and hierarchy |
| Measurement | How many joints each chain has, and how many vertices each joint affects | P1-C records value, unit, space, method and state |
| Semantics | The extra joint chain may control the hem of the skirt | P1-E tells candidate interpretations and human confirmation apart |
| Capability | Can it be worn after changing the body shape, and deform with the motion | P5.5 verifies by character, assembly and motion samples |

Names, node indices and similar shapes cannot confirm identity across versions on their own. Blender drivers, constraints and edit bones that a GLB does not record are left to P1-D. Expression mapping and lip-sync are left to P6.5 and P7.5. P1-F connects MCP queries later.

## Seven sub-stages

### P1-C.1 General analyzer and safe reading

- An internal registry chooses the analysis strategy by format. An adapter turns the source structure into uniform components, relationships, measurements and diagnostics, and the storage layer writes them. The first version only implements GLB. Other formats only register type and support state, and no external plugins are run.
- Reuse authorized folders, stable reading and checks of the right to run, with the limits of 256 MiB per file and 8 MiB of JSON. First check container, chunk lengths, references, cycles in the hierarchy, buffer views, accessor types, offsets, strides, sparse indices and ranges, and only then allocate memory or read arrays. Set testable limits for the amount of decoded data, depth of hierarchy and time.
- External URIs are only recorded as dependencies, without network access or opening external files. Missing data, unsupported extensions and damaged data are told apart. When one module fails, other trusted results are kept.
- Assess schema 5 by the queries and recovery paths really needed. Compare NumPy as an optional installation with the basic dependencies, and record installed size, peak memory and time. GLB analysis does not depend on Blender.

### P1-C.2 Scenes, nodes and component relationships

Register scenes, nodes, meshes, primitives, skins, materials, animations and other objects of the source separately. The node hierarchy expresses parent transforms. The reference graph expresses that a node uses a mesh, a primitive a material, a material a texture, a skin contains joints, a mesh contains morph targets and a channel drives a target. Keep the types of both ends, direction and original locator. Instances of nodes within a file and assembly entities are told apart.

Within the same content, deduplicate by resource type and locator. Names may be empty or repeat. When nodes are reordered across versions, old components are only linked by trusted stable identifiers or confirmation by a person. Keep where a reference failed and why.

### P1-C.3 Geometry and space

Per primitive, record topology, numbers of vertices, indices and triangles, and whether normals, tangents, UV and vertex colors are available. Count unique resources and scene instances separately, calculate by primitive type, and do not treat points or lines as triangles.

Keep the original transform, local and world matrices, coordinate system and units. Record bounding box, size and center, stating mesh local space, the transform of a node relative to its parent, and scene world space. The first version states that it is the static base pose. The range after deformation is measured separately.

### P1-C.4 Skeletons, skinning and morph targets

- Tell ordinary nodes and skin joints apart. Keep joint order, roots and branches, depth, chain length, local and world transforms and inverse bind matrices where available. Joints shared by several skins are recognized by node reference.
- Pair each set of joint indices and weights item by item and check index ranges. Count effective influences per vertex, vertices covered per joint, distribution of weights, and vertices whose weights are not normalized or have no effect.
- Record index of the morph target, name if available, default weights of the mesh, node overrides, number of affected vertices, displacement, affected range and animation channels. Keep the threshold used. Names are only evidence of the source.

### P1-C.5 Materials, textures and dependencies

Record base color, metallic, roughness, emission, transparency mode, double-sided setting, normal and occlusion parameters and extensions. Describe material slots, UV channels, textures and image sources separately. For embedded images that can be read safely, record format, size and content digest. Shared images keep each of their uses. An external reference that was not resolved is not claimed to be a lost file.

### P1-C.6 Animation clips and channels

Each clip has its own locator and identity. Record start and end, duration, number of keyframes, sample times and intervals, interpolation, target nodes, and channels for translation, rotation, scale or morph weights. Check coverage by joint set. Tell sampled values and interpolation tangents apart. Uneven sampling keeps its time series without forcing an FPS. Looping, meaning of the motion, retargeting and additive use are left to later stages.

### P1-C.7 Persistence and final acceptance

Implement storage by the conclusions of the design review below. Verify tracing from a component to source version, content digest, current and past locations. Run C01 to C20 one by one and rerun P1-B scans, isolation of reviews and the existing MCP regression. Record sample, platform, analyzer version, expected and measured values, error and reason of failure.

## Design suggestion for SQLite schema 5

This keeps the original basis of the design. Schema 5 has been implemented, and its real structure, publication rules and recovery record are in [P1-C.7](P1-C.7.md).

1. **Versioned analysis.** Add analysis runs, `analysis_runs`, linked to SHA-256 of the content, analyzer and version, digest of the settings that affect results, time, state and completeness. Equal input reuses published results, and failed attempts can be retried. An upgrade keeps old runs and evidence of the method. The same component of the same source version keeps its identity.
2. **Separate content and identity.** Reuse blobs, locations and inspections. Results at the level of content express candidate components and relationships by location within the source, and may belong to no logical asset for now. After ownership is confirmed, a version mapping links component_records, component_links and observations. Two logical assets can refer to the same measurement and keep their own component IDs, sources and annotations. Direct links across versions and spreading approvals are not allowed.
3. **Tell completeness and outcome apart.** Each module or field keeps state, reason, locator and method. A value of zero has to be measured. Analysis runs and scan coverage are judged independently, and a failed parse does not make a file missing.
4. **Atomic publication and recovery.** Parse outside write transactions, and recheck content, authorization and right to run before publishing. Commit the run and its references in one transaction. An interruption must not overwrite the last valid result, and partial results state clearly what is usable. When upgrading, first back up schema 4 and verify migration, rollback after failure, foreign keys, past reviews, reopening and recovery with the old program on a copy.

| Field state | Basis |
|---|---|
| measured | A valid value supported by method and evidence |
| absent | Checked, and confirmed not to exist in the source |
| unknown | Not enough evidence, for example external data that was not read |
| unsupported | A recognized feature that cannot be parsed yet |
| invalid | Violates the format or refers out of range |
| skipped | Skipped by resource budget or settings |

## Acceptance matrix

C14 to C16 were verified locally within the scope of C.1, and C03, C04 and C13 within C.2. C01 to C03 completed local acceptance in C.3, C05 to C09 in C.4, C10 and C14 in C.5, and C11 and C12 in C.6. C.7 completed the repeat of C13 and acceptance of C17 to C20, and all 20 cases passed the local regression on macOS. Own, reproducible samples come first, with expected values and floating point tolerances fixed in advance. Binary samples that really have to be stored use Git LFS. The stage may only be marked done when C01 to C20 and the regression all pass.

| ID | Main stage | Sample and steps | Pass condition |
|---|---|---|---|
| C01 | C.3 | Indexed cube with side 2, centered on the origin, 8 shared vertices | 8 vertices, 36 indices, 12 triangles, range [-1, 1] on all three axes |
| C02 | C.3 | C01 scaled by 2, 3 and 4 along the three axes | The original size stays 2×2×2, the world size is 4×6×8 |
| C03 | C.2, C.3 | Two shoes with the same name refer to the same mesh and material | Two node IDs with their own transforms, one geometry measurement and one material, counted twice in instance statistics |
| C04 | C.2 | Several levels of parent rotation and translation | Parent chain, world matrices and references match values calculated by hand, and a cycle can be diagnosed |
| C05 | C.4 | A known chain of three joints with an ordinary node added | Only three joints are counted, with correct order, transforms and inverse bind matrices |
| C06 | C.4 | Two weights of 0.25 and 0.75, zero weights and a wrong sum | Effective influences and joint coverage are correct, and the problem leads to the right vertex |
| C07 | C.4 | Body and skirt share the hip node | The shared joint can be traced, and the skirt's own chain is not mixed into the body's joints |
| C08 | C.4 | Several attached chains on the same mount | Branches, chain lengths and tips can be queried separately and are not merged by equal names |
| C09 | C.4 | Head morph target with known displacement | Default, node override, affected vertices and largest displacement match |
| C10 | C.5 | Several material slots share an embedded image | Slots and UV references are kept, image size and digest agree, and content is deduplicated |
| C11 | C.6 | One character with several animations at uneven intervals | Clips can be queried separately, with correct duration, sample times, interpolation and target joints |
| C12 | C.6 | An animation mixing bone rotation and expression weights | Both kinds of channels lead to target node and morph sequence |
| C13 | C.2, C.7 | A new version reorders nodes and reuses names | Without trusted evidence old identity is not continued, and old records can still be queried |
| C14 | C.1, C.5 | References to a missing external texture and a network URI | Only unresolved dependencies are registered, without external reads or network access |
| C15 | C.1 | Unsupported compression without usable fallback data | Affected fields are marked unsupported, and other readable structure is kept |
| C16 | C.1 | Truncated chunk, accessor out of range and illegal stride | Marked invalid with the reason located, the affected analysis stops safely, and other files continue |
| C17 | C.7 | Rescan with equal content and settings, and check after a restart | Components, relationships and measurements are not created again, and results can be reused |
| C18 | C.7 | Upgrade the analyzer after human revisions | Old and new results can be traced, and original component identity and human records are kept |
| C19 | C.7 | Retry after analysis or publication was interrupted | No half-finished record counts as success, old results can be read, and a retry publishes only one valid result |
| C20 | C.7 | Two logical assets are confirmed to refer to the same content | They share the content's measurements, while asset, component, source and scope of review stay independent |
