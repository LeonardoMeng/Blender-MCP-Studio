# Animals on four paws

Since 0.3.0a37. Studio makes cats, dogs and animals built like them in the same way as people: you agree on the parts, the skeleton, motions and checks are ready, and the look is shaped freely from a picture or a sentence.

Ask your client something like:

> Make this cat from the picture. It should walk, sit down and jump. Export a GLB.

## How it works

1. The client writes the [part table](PLANNING.md), and you confirm it or leave it to the AI.
2. `choose_body` with `cat` or `dog` makes a skeleton and an unseen guide body. Both are the same skeleton with different default proportions. 14 values set them, all as shares of the height: back, trunk, legs, stance, head, muzzle, tail and so on.
3. `compare_character` lays guide body and bones over the picture before anything is shaped. The client corrects the proportions until the joints lie where they belong. This decides how good the motions look.
4. `shape_character` makes the visible animal with scripts, see [free shapes](SHAPING.md). Two tools were added for it: `studio.melt` joins overlapping shapes into one skin, and `studio.dye` paints a coat by place in space, without seams. Both also work for people.
5. `apply_motion`, `check_character`, `preview_motion` and `export_character` work as for people.

## Skeleton

33 bones. The legs use the names of the matching human bones, because they are the same bones: a front leg is Shoulder, UpperArm, LowerArm, Hand and Fingers, a hind leg UpperLeg, LowerLeg, Foot and Toes. The tail has seven bones and each ear one. The rest pose is standing on four paws. The numbers are in [quadruped.json](../src/blender_mcp_studio/quadruped.json).

## Motions

| Motion | Loops | Notes |
|---|---|---|
| idle, sit, lie | Yes | Breathes, looks around, moves ears and tail |
| walk, trot, run | Yes | On the spot. The game moves the animal |
| eat | Yes | Lowers the head to the floor, also for sniffing |
| jump | No | On the spot |
| sitDown, lieDown | No | End where sit and lie start |

The motions are calculated for the proportions of each animal, no pack is needed. Paws are placed on the floor and the legs follow, so they neither slide nor sink, whatever the length of the legs. Lying and sitting height is measured on the visible shape. Cats and dogs differ in pace, head and tail.

## Tested

2026-12-23, macOS, Blender 5.3.1. Both animals were built by the developer with the tool functions, not by a fresh client. The question to the user about the part table was not part of it.

| | Cat from a picture | Dog from a sentence |
|---|---|---|
| Input | A sheet with front, side and back, drawn for this test | "A cheerful shiba" |
| Shared outline with the picture | front 0.92, side 0.90, back 0.92 | No picture |
| Triangles | 262,000 | 189,000 |
| Ten motions | No warnings, paws slide at most 1.2% of the height while walking and running | The same |
| check_character | No problems | No problems. Two warnings: head and collar touch the chest while eating |
| GLB | Ten clips, equal to the character after loading it again | The same |

The trial found and fixed: a hind leg that turned over while sitting, hocks below the floor for legs thicker than the guide, front paws that slid on landing, creases at the hip, and previews that cut off long bodies. [test_quadruped.py](../tests/test_quadruped.py) also covers a dog with short legs and a long body.

## Limits

- **No face that moves:** no blinking and no opening mouth, also not while eating. Expressions, clothes and quick hair are for people.
- **No VRM.** That format is for human bodies. GLB works.
- **Hips still crease a little** when a hind leg swings far forward, mostly on thick thighs.
- **Fur is form and paint.** There are no single hairs.
- **Paws only.** Hooves, birds and animals without this build have no body of their own yet. Horses or cows could be tried with other proportions, but this is untested.
- No scratching, lying on the side or play motions yet, and one gait style for each of the two kinds.
- The preview only marks overlaps that are above the limit, because legs always fold against the trunk.
