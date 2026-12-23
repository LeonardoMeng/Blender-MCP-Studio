# P1-E.1: Classification and vocabulary

Python 0.3.0a19, E01 to E04 passed locally on macOS. The implementation is in [taxonomy.py](../src/blender_mcp_studio/taxonomy.py) and only depends on the Python standard library. Looking up terms and registering explicit labels work offline. They read no models and infer no categories. SQLite stays at schema 6, and no CLI or MCP tool was added.

## Example

Run this in the repository root with a Python that has the project installed. The version IDs are placeholders. A real caller reads version_id from report.bindings of a bound asset and is responsible for checking the source, so that a file name is never used to identify a version.

```python
from pathlib import Path
from blender_mcp_studio.taxonomy import Taxonomy, VersionLabels

base = Taxonomy()
terms = base.extend(Path("tests/fixtures/vehicles.json").read_text(encoding="utf-8"))
assert [t.id for t in terms.lookup("Mount")] == ["example.vehicles:mount", "studio:mount"]
assert terms.lookup("Mount", dimension="category")[0].version == "1.0.0"
assert terms.lookup("Mount", dimension="role")[0].id == "studio:mount"

labels = VersionLabels(terms)
labels.register("v1", ["studio:humanoid", "studio:knight", "studio:cartoon"])
assert labels.versions_for("studio:organism") == ("v1",)
assert labels.versions_for("studio:organism", descendants=False) == ()
assert labels.register("v2", unresolved=["unknown label"]).category_unknown
```

A version can have several dimensions and several labels in one dimension. When register succeeds, it replaces the version's whole record in memory, and when it fails, the original record stays. get reads by version, and versions_for includes subcategories by default. Text that could not be resolved is passed in by the caller as unresolved, and the original report is kept separately. With only a style or an identity, the category is still unknown. Labels are not kept after the process ends. Past decisions and persistence are left to E.6 and E.7.

## Term packs

- The [built-in vocabulary](../src/blender_mcp_studio/vocabulary.json) uses the namespace studio and started at 1.0.0 with 20 terms. category has four roots: organisms, artifacts, environments and reusable resources. identity, style, wear and role describe identity, style, state of wearing and role in a relationship. A role label does not by itself create a connection between objects.
- The [vehicle example](../tests/fixtures/vehicles.json) shows how to add categories and refer to existing parents. extend takes JSON text and returns a new set of terms. Within a set, each namespace accepts only one pack. To change a version, load again from the base set and keep the old set to explain past labels.
- Top-level fields are namespace, version and terms. The version has three numbers separated by dots with 1 to 9 digits each. A term requires id, dimension, zh and en, and may have aliases and parent. Namespace, local ID and dimension start with a lowercase letter, followed by lowercase letters, digits, dots, underscores and hyphens, up to 64 characters. The stable identifier is namespace:id. A parent is given by its full identifier, in the same dimension with a single parent, and forward references within the pack are allowed.
- Display names in Chinese and English and aliases keep their original text. Lookups use Unicode NFKC, case folding and normalized whitespace, and results are sorted by stable ID without duplicates. No match returns an empty tuple, ambiguity keeps all candidates, and the origin of a term can be traced by ID and version. Registering a stable ID that was not declared is an error.
- A pack may have up to 1,000,000 characters and 4,096 terms, each with up to 64 aliases, and every name or alias up to 256 characters. Blank text, control characters, unknown fields, repeated keys, repeated IDs, conflicting namespaces, invalid parents and cycles are refused. Term packs load no scripts and access no external paths. An error in a parent names the identifiers involved and a cycle gives the path. After a whole pack is refused, the original set can still be queried.

## Acceptance record

| Case | Measured locally |
|---|---|
| E01 | One knight was registered as humanoid with an identity, two styles and a state of wearing. Querying each and the parent returns the same version, a second version is independent, and a faulty registration keeps the previous state |
| E02 | Aliases in Chinese and English, full-width and with extra spaces are normalized. After the extension, Mount returns both the animal to ride and the attachment point with namespace and version, and can be limited by dimension |
| E03 | A GLB was analyzed and bound in a temporary schema 6 library. An unrecognized label keeps its original text, the category is unknown, the structure graph can be queried, and nothing was written to annotations |
| E04 | The vehicle pack loads, and the chain of parents can be queried across packs. Repeated IDs, version conflicts, cycles, illegal references and command fields are all refused, and the original set still works |

The [dedicated tests](../tests/test_taxonomy.py) also check illegal formats and limits. 5 passed each for source and separate wheel, and the CLI and stdio restart after installation passed. Rerun with this command.

```sh
.venv/bin/python -m unittest discover -s tests -p test_taxonomy.py -v
```

The Python regression with Blender 5.3.1 and the D.9 samples passed 181. Python MCP passed 5, and the TypeScript comparison passed 4 and skipped 1 interoperability check only for Python.

P1-E.2 had not started. This stage does not infer labels from names or model structure, and the structural regression of D.9 does not count as the P1-E recheck with real finished assets.
