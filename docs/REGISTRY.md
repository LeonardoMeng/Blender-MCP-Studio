# Public asset library and downloads on demand

The public asset library is planned to have its own repository, review and releases. The first batch verifies humanoid motions and a catalog of CC0 starter characters side by side. Other components and materials can follow. This page is the design of P1.5. No official asset source is online yet.

## CC0 starter catalog

The starter catalog is the individually reviewed CC0 subset of the public catalog, for users whose local library is empty. It shares manifests, versions and the download process with the public library. A separate asset repository publishes the versioned index and files that may be distributed. The main project only maintains interfaces, specifications, pointers to sources and the self-made test samples it needs. Installing the MCP brings no large packs and does not enable a public source automatically.

The first version provides at least one complete dressed character and one [assembly preset](DOMAIN_MODEL.md#assembly-presets) with a default combination and optional replacements, accepted separately from the first humanoid motion. Samples that passed among the [five kinds of real assets](ASSEMBLY_PRESETS.md#acceptance-with-five-kinds-of-real-assets) come first. Passing technical tests does not replace the review before publishing.

- **Conditions for inclusion:** Record author, original page, date obtained, exact package version and [CC0 evidence](https://creativecommons.org/publicdomain/zero/1.0/). Check models, textures, animations, previews and required dependencies one by one. Files with unclear or restricted rights or unverified ways to obtain them are neither mirrored nor downloaded automatically. Free and paid versions are reviewed separately. CC BY assets can follow the rules of the general public library but do not count towards the CC0 subset.
- **Catalog content:** Uses the general fields and adds the root version of the preset, completeness, worn state, form of assembly, style, tested capabilities with evidence, default parts and replaceable slots. Files and download sizes are listed separately for required at runtime, required for editing, optional variants, previews and source projects. Only verified ways to obtain a file are shown. Source files that users have to get themselves must not be a required dependency of the free default combination.
- **Installation boundary:** Syncing the catalog only writes metadata. After a choice is confirmed, the required versions and dependencies are resolved and locked, without variants that were not chosen. If a release can only be downloaded as a whole, show its real size and do not promise downloads by part. After verification, register source, version, digest, dependencies and a snapshot of the license. Private changes stay local and are not sent back.

## Publishing catalog and files separately

To begin with, a Git repository manages specifications, manifests and contribution records, a static site publishes a versioned JSON catalog, and asset packages are on a separate release page. GitHub Pages and Releases can be assessed first, with a move to object storage and a CDN as the library grows. The client locates assets by source, asset ID and version. Download addresses may change, but the content of a published version cannot be overwritten.

| Manifest field | Use |
|---|---|
| Asset ID, version, specification version, dependencies | Fix a reproducible installation |
| Author, source, license, proof of license, attribution text | Review redistribution rights and generate a list of credits |
| Motion semantics, side, duration, loop, root movement | Support search and comparison |
| Skeleton specification version, required joints, adjustable parameters and ranges | State what adaptation needs, with missing information marked unknown |
| Purpose, format, address, size, SHA-256 and license of each file | Fetch animation, preview and editable source separately |

GLB animations come first, with previews and .blend sources optional. P1.5 records skeleton requirements, and P4 verifies actual retargeting. Equal bone names are not enough to call skeletons compatible.

## Catalog metadata for planning

P1.5 gives [P2 asset search and creation planning](P2.md) a versioned catalog that can be filtered offline. It uses the fields, units and meaning of unknown from [P1-E](P1.md#p1-e-evidence-for-creation-planning). The catalog describes what the provider declares, and the client stores local retests and human confirmations separately.

| Field group | Minimum convention |
|---|---|
| Search | Type, language, name and aliases, style, worn state, type of assembly, motion semantics and suitable uses |
| Quality and budget | Measures by dimension, units, scope, level of detail, measurement state, tool version, evidence reference and unknowns |
| Conditions for combining | Skeleton specification, required joints and face channels, body proportions, clothing size, mounts, slots, dependencies, exclusions and existing adaptations |
| Cost and permission | Source and license scope, version, format, digest, file size by purpose and hints on adaptation work. Installed state, cache hits and incremental download size are computed locally |

**Additional acceptance:** With only the catalog synced, characters can be found by alias, motions can be filtered by mount, and the download sizes of a whole set and of parts can be compared. Old manifests without a field return unknown, conflicts between a declaration and a local retest keep both, repeated files are not counted twice, and licenses are still checked by source. With the public source off, local search works alone. Syncing the catalog downloads no previews, models or motions, and does no scoring or assembly.

## Extension for performance assets

Declare type, suitable skeleton or topology, semantic specification version, required channels, dependencies and origin of rights separately for [facial rig templates, base shapes, expression presets, expression animations and character face adaptations](P6.5.md#five-facial-asset-libraries). Character adaptations stay local by default. A public template does not automatically allow distributing deformation data generated from a private character.

To accept downloads on demand, install the animation "surprise turning into a smile" on a character with an existing local mapping, and fetch only the missing versions of animation and presets. No source face, rig template, recording or calibration of another character may come along. Also test that a target without required channels gets a list of what is missing, that an incompatible shape package is refused, and that the installed version stays.

The manifest of P1.5 reserves types for expressions, blinking and gaze, lip mapping, performance style, speech timeline and complete clips. Acceptance of the first motion pack does not change. Performance assets are verified step by step in [P6.5](P6.5.md) and [P7.5](P7.5.md).

The manifest separates general semantic curves from character-specific mappings, and declares channel specification version, required capabilities, items that may fall back, language, time base and dependencies of each track. Models, recordings, rights to a voice, transcripts, facial capture and derived animations each register their source and their licenses for use and redistribution. Private recordings and capture data stay local by default.

During acceptance, downloading only an expression preset should show its dependencies and use the local character mapping, without downloading voice audio automatically. If the audio may not be redistributed, block a package that contains it, and check separately which curves can be published alone. Without audio, state that sync between sound and picture cannot be verified.

## Client flow

1. Once the user enables a public source, only the catalog is synced to local SQLite. Networking can be turned off, and private or trusted third-party sources can be used. Models, review records and the local index are not uploaded by default.
2. Show source, version, license, required dependencies, download size and local state. Previews are fetched separately. By default the user confirms a download, or sets trusted sources, a size limit and allowed licenses.
3. Fix the chosen versions and reuse equal content that has been verified. Download only the chosen files and required dependencies to a temporary folder. Restrict download addresses by source, and verify size, SHA-256, format and paths. A digest verifies content. Trust in the source is a separate judgment.
4. Register the installation after everything is verified. On interruption, damaged content or a full disk, clean up temporary files and keep the old version. Scripts in a package never run automatically, and external Blender files are opened with automatic scripts disabled.
5. Offline, keep using local assets and installed motions, and clearly mark assets that only exist in the catalog. Upgrades are an explicit choice, and project version locks are kept. User changes are saved as separate variants.

## Community contributions

To begin with, the official library should only accept works under CC0 or CC BY 4.0. Contributors submit source, author, change record and proof that redistribution is allowed, including motion capture rights where needed. Manifests, dependencies, sizes and digests are checked automatically, and a person reviews rights and motion quality before publishing. The MIT license of the core code does not automatically apply to the catalog and assets. Files with unclear rights do not enter the public library.

## First acceptance

Motions and the starter catalog are accepted separately. The starter catalog has to pass these scenarios.

| Step | Pass condition |
|---|---|
| Start with an empty library and public sources off | No network requests, local features work, optional sources are mentioned |
| Enable a public source and sync the catalog | Default combinations, licenses and installation sizes are visible, with no models, textures, previews or motions transferred |
| Choose a complete dressed character | Only the locked version and required dependencies are installed. Clothes, materials and root reference are correct in an empty project, without looking for another body |
| Install a modular preset, then choose a replacement | The default combination is complete, a sample split into packages fetches only the new part, and installing again transfers nothing twice. Source projects not asked for stay uninstalled |
| Inject a license conflict, missing part, circular dependency, damaged download or interruption | Faulty combinations are refused, no half-finished record remains usable, temporary files are cleaned up, and the old version still works offline |
| Open a locked version offline | The installed combination and its sources can be traced, and variants not installed are clearly unavailable. An upgrade does not overwrite local changes |

Publish two versions of a self-made wave with the right hand, with a separate preview and source file. Verify that updating the catalog downloads no motion, that choosing the GLB does not fetch the source, and that installing again transfers nothing twice. Simulate a wrong digest for the new version and confirm that the old one still works offline. Then verify that downloads with unsuitable licenses are refused, and that authors and sources can be exported for assets that require attribution.
