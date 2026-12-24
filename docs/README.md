# Documentation

New here? Start with the [README](../README.md) of the project.
Changing something? Read the [rules for contributors](../AGENTS.md).

## Guides

| Page | Content |
|---|---|
| [Asset library](ASSET_LIBRARY.md) | Choosing the folder for your assets, its layout, sharing it with Git LFS |
| [Bodies and motions](STARTER.md) | Choosing a body, installing packs, applying motions |
| [Game motions](GAME_MOTIONS.md) | Run, jump, punch, slash, hit, roll and death. Talk, pickup, opendoor, clap, salute, confused and reject |
| [Agreeing on the parts first](PLANNING.md) | The part table, two ways to take part, the limit for triangles |
| [Free shapes](SHAPING.md) | Following a picture with shaping scripts, and how scripts are locked in |
| [Animals on four paws](ANIMALS.md) | Cats, dogs and similar animals: skeleton, motions, limits |
| [Character plugins](PLUGINS.md) | Expressions, clothes and sway |
| [Hair](HAIR.md) | Making hair by zones and comparing it with a picture |
| [Parts, checks and library requests](OUTER_PARTS.md) | Ears, tails and held items, checking a character, saving it |
| [Motion preview](MOTION_PREVIEW.md) | Seeing a motion as a strip of pictures |
| [Export](EXPORT.md) | GLB and VRM |
| [Godot test](GODOT_TEST.md) | How exported characters behave in a game engine |
| [Online assets](ONLINE_ASSETS.md) | CC0 assets from Poly Haven |
| [Standard chibi body](CHIBI_BASE.md) | Skeleton, mounts and shape parameters |
| [Installation details](P0.5.md) | Client setup, troubleshooting and test runs |

## Command line tools

Run them from the folder of the code as `.venv/bin/studio-init` and so on, or `.venv\Scripts\studio-init.exe` on Windows. The name alone gives "command not found", because the installation does not change your PATH. From another folder, use the full path. Stage records shorten the commands to their names.

| Command | Purpose |
|---|---|
| `studio-init` | [Chooses the folder of the asset library](ASSET_LIBRARY.md) and the [limit for triangles](PLANNING.md#limit-for-triangles) |
| `studio-starter` | [Installs body and motion packs](STARTER.md#installing-the-packs) |
| `studio-save` | [Confirms saving a character to the library](OUTER_PARTS.md) |
| `studio-body` | [Generates and checks chibi bodies](CHIBI_BASE.md) |
| `studio-online` | [Searches and imports online assets](ONLINE_ASSETS.md) |
| `studio-scan` | [Scans folders](P1-B.md) and [analyzes GLB files](P1-C.7.md) |
| `studio-scenes` | [Stores snapshots of Blender scenes](P1-D.8.md) |
| `studio-parts` | [Marks parts such as ears and tails](P1-F.1.md) |
| `studio-library` | [Creates the library and imports old reviews](P1.md#p1-a-usage-and-acceptance-record) |
| `studio-review` | [Records a human review of a GLB](P0.5.md) |

Commands that write to the library back up an older database in the same folder and upgrade it when they first open it. Stop other writers before upgrading, and see [how to go back](P1-D.8.md#upgrading-from-schema-5-and-rolling-back).

## Design

- [Project background](PROJECT_CONTEXT.md) and [roadmap](ROADMAP.md)
- [Technical design](ARCHITECTURE.md), [architecture principles](ARCHITECTURE_PRINCIPLES.md), [domain model](DOMAIN_MODEL.md) and [extension mechanism](EXTENSIONS.md)
- [Assembly presets](ASSEMBLY_PRESETS.md) and [public asset registry](REGISTRY.md) (planned)
- [Comparison with mcp-for-blender](UPSTREAM_COMPARISON.md)
- [Whale girl and fox: tests against mcp-for-blender](WHALE_GIRL_COMPARISON.md)

## Stage records

What was built in each stage, how it was tested and what was not verified. Numbers and versions are those of the time.

| Stage | Pages |
|---|---|
| P0, connection and licensing | [P0](P0.md), [P0.5](P0.5.md) |
| P1, local asset library | [P1](P1.md), [P1-A.5](P1-A.5.md), [review](P1-A.5-REVIEW.md), [P1-A.5-R](P1-A.5-R.md), [P1-B](P1-B.md) |
| P1-C, measuring GLB files | [Plan](P1-C.md), [C.1](P1-C.1.md), [C.2](P1-C.2.md), [C.3](P1-C.3.md), [C.4](P1-C.4.md), [C.5](P1-C.5.md), [C.6](P1-C.6.md), [C.7](P1-C.7.md) |
| P1-D, measuring Blender scenes | [Plan](P1-D.md), [D.1](P1-D.1.md), [D.2](P1-D.2.md), [D.3](P1-D.3.md), [D.4](P1-D.4.md), [D.5](P1-D.5.md), [D.6](P1-D.6.md), [D.7](P1-D.7.md), [D.8](P1-D.8.md), [D.9](P1-D.9.md) |
| P1-E, meaning and assembly | [Plan](P1-E.md), [E.1](P1-E.1.md), [E.2](P1-E.2.md), [E.3](P1-E.3.md) |
| P1-F, search tools | [F.1](P1-F.1.md) |
| Whole workflow | [One-sentence test](ONE_SENTENCE_TEST.md) |
| Planned | [P2](P2.md), [P2-F](P2-F.md), [P5.5](P5.5.md), [P6.5](P6.5.md), [P7.5](P7.5.md) |

## Contributing files

Assets do not belong in this repository. Keep them in an [asset library](ASSET_LIBRARY.md). The assets folder, .studio, databases, backups and .blend files are ignored, and Git LFS tracks the 3D, audio and video formats in .gitattributes in case a test needs one. Confirm the right to redistribute a file before committing it.
