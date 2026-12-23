# Assembly presets and acceptance with real finished assets

**[P1-D.9](P1-D.9.md) passed local tests with five kinds of assets. The real-asset recheck of P1-E and P1.5 have not been run.** Following the [architecture principles](ARCHITECTURE_PRINCIPLES.md#finished-assets-are-valid-starting-points) and the [domain model](DOMAIN_MODEL.md#assembly-presets), one batch of real finished assets connects the acceptance of capture, classification and catalog. The researched candidates below are recorded separately from the samples actually tested. Files and licenses are in the acceptance report.

## Acceptance with five kinds of real assets

The [P1-E recheck](P1-E.md#recheck-with-five-real-assets) reuses the exact sample versions of D.9. The P1-E judgments in the table still have to be verified. Structural evidence from D.9 is not automatically promoted to a classification or a general capability.

Choose at least one different real third-party character for each kind, preferably a version with editable source files and verifiable CC0 evidence. R01 and R02 are chosen by the character category stated by the author. Record how each sample is really assembled, and do not infer structure from the category. Together the five cover at least one finished asset that can be used without taking it apart and one preset with replacement parts.

| ID and sample | P1-D.9 steps and pass condition | P1-E judgment and negative case |
|---|---|---|
| R01 Fully dressed man | Read the default combination in a clean project. Check clothes, materials, skeleton and required dependencies. Compare with a reference picture, confirm nothing is missing, and load no extra base body | Usable as a whole. Samples that cannot be split keep their entry as a whole, with no promise of changing clothes without evidence |
| R02 Fully dressed woman | Record clothing coverage, visible body areas, material slots and skinning. Compare the default pose with one existing motion frame, and record missing faces, intersections and what was not tested | Distinguish a single mesh, a clothed torso module and separate garments. Deliberately removing a required torso module must be reported as missing, while hidden areas left out by the author are not |
| R03 Character with replaceable modules | Choose two original parts for the same slot, switch by hand in a copy, and check seams, transforms, skeleton, materials and pose. Record the original combination and the result | Confirm only tested combinations. Provide a part with the same name but an incompatible rig, which must be refused or sent to review. The preset should describe defaults and exclusive options |
| R04 Knight with weapon and gear | Locate helmet and weapon, and check parent, mount, local transform and holding motion. Compare copies with and without the gear. The original stays unchanged | Distinguish required armor from optional gear. Without the optional weapon the character is still usable as a whole, and the ability to hold a sword is marked as missing a dependency |
| R05 Character with a separate skirt or extra bone chain | Check which skeleton body and extra chain belong to, mounts, parent relations, positive weights and following in two poses. Record shared joints and independent ends | Distinguish shared driving from independent control. The look of a long skirt or a separate mesh does not prove an independent bone chain, and a bone chain does not prove cloth simulation |

### Running the tests and keeping evidence

1. First set the baseline by hand. Register author, original page, date obtained, package version, file list, digest of each file, license evidence and redistribution rights. Record free packs, paid source files and optional material separately. Packs without a basis for review must not enter the starter catalog.
2. P1-D.9 runs before P1.5. Lawful samples may be obtained by hand, without a downloader. External files go through trust and isolation checks, and scripts inside a package must never run automatically. If isolation is not possible, record the case as blocked. Originals are read-only, and switching, removing and fault injection happen only in test copies.
3. Use real Blender to compare live observation with the offline copy, with fixed scene, view layer, frame, units, Blender version and collector version. Record expected and actual results, error or reference screenshot, evidence location and a recheck of the source digest. If only an export exists, mark that separately. Source control relationships are then unknown, and if a required item cannot be proven, choose another sample.
4. Each case is listed as passed, failed or blocked. Missing real samples, captures over the limits and missing key evidence do not count as passed. R05 verified the extra tail chain of the Fox model, not a real skirt. The self-made regressions D11 and D13 are kept and cannot stand in for R05.
5. P1-E uses these records to form candidates and human conclusions, stating verified, unsupported, unknown and the conditions. Original observations are not overwritten, and a changed dependency only sends the related conclusions back to review. A test report may contain just the list and digests. Third-party models are not committed to the main repository.

## Researched candidates

| Source | What it could verify |
|---|---|
| Quaternius [Modular Men](https://quaternius.com/packs/ultimatemodularcharacters.html) and [Modular Women](https://quaternius.com/packs/ultimatemodularwomen.html) | R01, R02, R03. Check the dressed combinations and the boundaries of the four modules in a given version |
| Quaternius [RPG Characters](https://quaternius.com/packs/rpgcharacters.html) and [Animated Knight](https://quaternius.com/packs/knightcharacter.html) | Complete characters, gear and grip mounts |
| [KayKit Adventurers](https://kaylousberg.itch.io/kaykit-adventurers) | Complete characters by another author, free exchange formats and separately supplied source files |
| Quaternius [Universal Base Characters](https://quaternius.com/packs/universalbasecharacters) and [Fantasy Outfits](https://quaternius.com/packs/modularcharacteroutfitsfantasy.html) | How base characters and clothes fit together. Check the version actually available, and do not assume that skirts have extra bones |

## From an empty library to an editable instance

Take "a black-haired character in a long blue skirt holding a staff". P1-E can describe an existing dressed character as a complete preset, recording how far the skirt can be recolored and the hand mount. P1.5 provides the [starter catalog](REGISTRY.md#cc0-starter-catalog) and installs the chosen version. P2 checks the local library first and compares candidates from public sources once these are enabled. If only the staff is missing, it lists the missing part and the adaptation cost. If the task requires changing the skirt separately, a whole character that merely looks similar does not meet the requirement.

P3 verifies creating two instances from the same preset and changing the color or gear of only one. The other instance and the source file stay the same. A missing dependency or failed replacement restores the original combination. The user can trace a variant to its original version, download source and local changes. None of this requires a network on first start.
