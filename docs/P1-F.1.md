# P1-F.1: Asset search, component view and special parts

Python 0.3.0a22, local acceptance on macOS with Blender 5.3.1. This stage lets a client find assets that are already in the library before it starts modeling, and describes special parts such as animal ears and tails.

## Two read-only MCP tools

| Tool | Parameters | Returns |
|---|---|---|
| search_assets | query, asset, limit, offset | Matching assets and components, with the basis for every concept. An empty query lists assets, and asset pages through the components of one asset |
| view_component | asset, component | Hierarchy, materials, size, material regions, part marks, name hints and source |

The tools read the local library. They do not scan, write, upgrade the database or open asset files. When the library does not exist or has another version, a clear error is returned. GLB files whose authorization was withdrawn, or that are excluded, do not show up. The default location of the library is the same as for the CLI and can be set with STUDIO_DB.

## Matching names

- Names are split by case, underscores, digits and suffixes like .001 and then compared with the vocabulary. 1H_Sword and KnightSword_R are both found with "sword", in English or Chinese, and Swordfish is not.
- Every concept of the query has to match. "Whale tail" needs both whale and tail. Words outside the vocabulary are matched as they are.
- The basis is human_mark, name, detail_name (name of a mesh or material) or asset_name, in this order. A name is only a hint. HairBow_Tail_A, for example, appears among the results for "tail" on the basis of its name.
- The [semantic inference of E.2](P1-E.2.md) still uses exact name rules and is not affected by this looser matching.

## Three dimensions for special parts

There is no fixed category such as "whale girl". The body is still humanoid, and parts are recorded separately:

| Dimension | Examples |
|---|---|
| part | Ear, tail, horn, wing, fin |
| origin, where the shape comes from | Whale, cat, fox, dragon, elf |
| form | Airplane ear, upright, drooping, pointed, fluke |

Marks can only be added by a person with the local CLI, and MCP offers no way to write them. A mark is bound to the content of the file observed and is not inherited when the content changes. Old marks are shown as outdatedMarks. Withdrawing keeps history.

```sh
studio-scenes capture /absolute/path/character.blend --trusted --level geometry --object Head
studio-parts mark --snapshot SNAPSHOT_ID Head --part ear --origin whale --form "airplane ear" \
  --material MAT_EarOuter --material MAT_EarInner --reason "pair of ears on the head mesh"
studio-parts search "airplane ear"
```

For parts that share one mesh with the body, --material names the region, which needs a geometry snapshot of that object first. Regions are divided by material slot and measured by connected faces, so a pair of ears gives separate sizes for left and right. In a GLB, mark the ID of the primitive directly.

Marks and proportions are references for generating a part again. They do not say that a part can be taken off or put on another character.

## Storage

SQLite schema 7 only adds the table part_marks and backs up the schema 6 library before the first write. The semantic tables designed in [E.7](P1-E.md#minimal-design-for-sqlite-schema-8) move to schema 8.

## Acceptance record

| Case | Measured |
|---|---|
| Whale tail of a character | A separate mesh, WhaleTail. It is found by name before marking and comes first on the basis of a human mark afterwards |
| Airplane ears of the same character | Part of the same mesh as Head. Searching "airplane ear" finds nothing before marking. Afterwards it is found, with two regions measured for left and right |
| Six GLB files of D.9 | "Sword" finds components such as the knight's 1H_Sword, and "tail" only finds the three tail bones of Fox |
| Original file | The digest of the character's project is the same before and after capture |

The marks were written to a temporary library only for acceptance. Automated tests are in [test_parts.py](../tests/test_parts.py).

## Known limits

- Regions can only be divided by material slot. A part without its own material first needs one assigned in Blender.
- Every search reads the structure graphs of all assets. Six assets take about 0.2 seconds, and a large number would need an index.
- At the time of this stage it had not been tested whether a model in Codex or Claude Code chooses these two tools by itself.

## Relation to mcp-for-blender

[mcp-for-blender](https://github.com/ahujasid/mcp-for-blender) uses GPL-3.0-or-later since 2.4.0, and MIT up to 2.3.4. None of its code was copied in this stage. The new version is still connected as a separate process, and this repository stays under the MIT license.
