# P1-D.9: Acceptance with real Blender

[D01 to D24](P1-D.md#acceptance-matrix) and [R01 to R05](ASSEMBLY_PRESETS.md#acceptance-with-five-kinds-of-real-assets) passed locally. P1-E had not started. This only verifies the given inputs and observation conditions.

## Conditions and evidence

Samples were obtained on 2026-12-21 UTC. macOS, Blender 5.3.1 (6dba84d904e6), Studio 0.3.0a18. Scene, ViewLayer, 24 fps, a unit scale of 1 and whole frames were used. The real finished assets are third-party GLB files without external buffers or image URIs. Files were checked against fixed Git versions and then compared one by one with the [list of SHA-256 digests](../tests/test_finished.py). Only the six files below are used, and no code from the downloads is brought in.

| Role and file | Source, version and license |
|---|---|
| R01 Male/Worker.glb, R02 Female/Medieval.glb, R03 Male/Suit.glb and Male/Adventurer.glb | Quaternius, the [men's](https://quaternius.com/packs/ultimatemodularcharacters.html) and [women's](https://quaternius.com/packs/ultimatemodularwomen.html) series. [GLB versions in Ducz.CharacterCreator](https://github.com/LuanDucate/Ducz.CharacterCreator/tree/fcd215b58eec5c9ed97d0ba5f696d0e7dc085e08/public/models), with [models and animations declared CC0](https://github.com/LuanDucate/Ducz.CharacterCreator/blob/fcd215b58eec5c9ed97d0ba5f696d0e7dc085e08/README.md) |
| R04 Knight.glb | Kay Lousberg, [KayKit Adventurers 1.0](https://github.com/KayKit-Game-Assets/KayKit-Character-Pack-Adventures-1.0/tree/672074b73ba276876a19e8816ecdc5241817ab47/addons/kaykit_character_pack_adventures/Characters/gltf), [CC0](https://github.com/KayKit-Game-Assets/KayKit-Character-Pack-Adventures-1.0/blob/672074b73ba276876a19e8816ecdc5241817ab47/LICENSE.txt). The paid source project was not used |
| R05 Fox.glb | Khronos [Fox with itemized licenses](https://github.com/KhronosGroup/glTF-Sample-Assets/blob/6927e3f720516e33929f0361d564a2c075f4b3d2/Models/Fox/metadata.json), the glTF-Binary version. Model by PixelMannen under CC0. Rig and animation by tomkranis and conversion by @AsoboStudio and @scurest under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Only imported, sampled and rendered locally, and not part of the CC0 catalog |

Third-party files are not distributed in the repository. The tests copy verified GLB files to a temporary folder and import them in a background Blender with factory settings, offline and with auto-run scripts off. Swapping and removing parts only happens in copies. This setup gives no security isolation at the operating system level, so do not feed it arbitrary external projects. Controllers in the authors' source projects that were not exported were not checked.

## Results with real finished assets

Each time, the imported working copy is saved first, the collector for the active scene is called directly, and then a separate Blender process reads an offline copy. The structure graphs, rig reports, object counts and scene conditions of all 11 pairs agree fully. Active object, selection, mode, frame and modified flag are the same before and after capture, and input files and the digest of the offline source did not change. Local Cycles previews were checked by eye. No user GUI or real pair of clients was connected, and behavior on other platforms was not verified.

| Case | Expected and observed |
|---|---|
| R01 passed | Worker at frame 0, checked against the yellow hard hat, orange vest, work trousers and boots in the [author's reference image](https://quaternius.com/assets/images/fullres/modularcharacters.jpg). The default combination is complete, without loading an extra body. Torso, feet, head and legs have 4, 2, 5 and 2 material slots and share an armature of 62 bones, with no linked libraries or missing images |
| R02 passed | Medieval by default at frame 0 and Walk at frame 12. Hood, shoulder armor, top, trousers and boots cover the body, with face and hands visible. The four modules have 6, 2, 5 and 1 slots and share CharacterArmature. Seen from the front and slightly from the side there are no obvious missing faces or intersections. The back, hidden inner areas and all frames in between were not checked |
| R03 passed | Suit at frame 0 and Walk at frame 12. At frame 12, Suit_Head was replaced by Adventurer_Head, keeping its materials and bound to the original armature. World transforms match the rest bone matrices, evaluated torso vertices did not change, and the preview shows no obvious gap at the neck. Only this pair of heads was verified |
| R04 passed | The original pack has several weapons, and the copy only keeps 1H_Sword in the right hand. Knight_Helmet hangs on head and the sword on handslot.r. Between frames 0 and 12 of 1H_Melee_Attack_Chop the world transform of the sword changes, and its matrix relative to the mount differs by at most 1.19×10⁻⁷, below 10⁻⁴. Removing the sword at frame 12 takes the object count from 11 to 10, with the helmet still there |
| R05 passed | The root armature of Fox has 24 bones. Below b_Hip_01 of the body come b_Tail01_012, b_Tail02_013 and b_Tail03_014 in turn, the last without children. The three segments have 120, 108 and 130 vertices with positive weight, which may overlap. From frame 0 to 12 of Survey the bone tails move by about 0.730, 2.381 and 9.991, and the largest world displacement of vertices weighted to the last segment is 18.808. This covers an attached bone chain. An independent skirt chain is still covered by D11, and nothing was concluded about cloth |

## D24 and regression

The [snapshot tests](../tests/test_snapshots.py) build a schema 5 library with the old set of migrations, inject a failed upgrade, and check old reports, binding traces, review records and the rollback. After upgrading to schema 6 it is reopened, and the backup is copied to a new path and opened as schema 5. For both versions integrity_check is ok and foreign_key_check is empty. An interrupted snapshot transaction was tested as well, and after a real export a new Python process queried report and sources with exactly the results of the original process. No user database was touched.

Put the six files, under their original names, flat into the given folder. Without the environment variable, tests with real finished assets are skipped. The tests below print the digest of every working copy, and temporary files are deleted afterwards. To look at images yourself, run the [Blender fixture](../tests/finished_fixture.py) separately with the same three arguments as the test and its own output folder.

```sh
STUDIO_TEST_FINISHED="$PWD/.studio/d9" \
STUDIO_TEST_BLENDER=/Applications/Blender.app/Contents/MacOS/Blender \
.venv/bin/python -m unittest discover -s tests -v
npm test
STUDIO_TEST_PYTHON=1 npm test
```

All 176 Python tests passed, including P1-B, P1-C, D01 to D24 and the regression on finished assets. The TypeScript comparison passed 4 and skipped the interoperability item only for Python. Python MCP passed 5.
