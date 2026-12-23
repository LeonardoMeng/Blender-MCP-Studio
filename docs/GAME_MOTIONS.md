# Game motions

Python 0.3.0a32, accepted locally on macOS with Blender 5.3.1, 2026-12-23. The client first calls list_motions to see what exists and then applies motions with [apply_motion](STARTER.md).

| Motion | Name | Playback | Source for male and female | Source for chibi |
|---|---|---|---|---|
| Run | run | Loop | Quaternius Jog_Fwd_Loop | Same |
| Jump | jump | Once | KayKit Jump_Full_Short | Same |
| Punch | punch | Once | Quaternius Punch_Cross | Same |
| Slash | slash | Once | Quaternius Sword_Attack | Same |
| Take a hit | hit | Once | KayKit Hit_A | Same |
| Roll | roll | Once | Quaternius Roll | Same |
| Fall down | death | Once, stays on the floor | Quaternius Death01 | KayKit Death_A |

All of them come from the free CC0 packs that are already installed, without new downloads.

- Motions are bound to the standard bones, so every character made from the three bodies can use them, whatever its proportions, hair, clothes or accessories. Models from elsewhere cannot use them yet: they first need a skeleton mapped to the standard names.
- Run, jump and roll play on the spot, and the game moves the character. The body moves back when hit or falling.
- airborne lists the frames in which the body is off the floor, so a game can split takeoff, flight and landing.
- slash needs a held item: attach it to rightGrip with attach_parts, with the blade towards -Y.

## What differs from looping motions

1. Motions that play once start and end differently, so they are not joined into a loop and the seam is not checked.
2. The floor stands still. Feet on the floor are locked, except for feet that the source moves quickly on purpose, such as the lunge in slash.
3. When lying down, torso and head decide the height and the legs are laid flat with the body. The large chibi head would tilt the body, so the whole body leans to bring the back close to the floor.
4. When a hand touches the large chibi head, the arm is opened outwards first and lowered if it still touches. When the bowed head touches the chest, the neck bends less. These changes are written to opened, in degrees.
5. Run and jump must leave the floor, while punch, slash and hit must not. Deviations are written to warnings.

## Acceptance record

| Case | Result |
|---|---|
| Three bodies with seven motions each | No warnings in all 21 combinations, no findings in preview_motion, lowest point not below the floor, sliding below 3% of the body height |
| Existing idle, walk and wave | Results match the existing tests |
| Chibi run | The KayKit run chosen first made the chibi body almost kneel, with the lower legs passing through the hips. This disappeared after switching to the Quaternius jog |
| Slash with a sword | No intersections for male and female, with the blade pointing the right way. The hilt passes through the waist of the chibi body in the lunge |
| Chibi with cat ears and twin tails, clothes, expression and sway | All seven motions play, and hair, tail and skirt swing along. The intersections in the next table remain |
| GLB export | Twelve motions match the original character after loading again, with correct loop flags |

See [test_starter.py](../tests/test_starter.py).

## Effect on earlier modules

| Module | Finding | Handling |
|---|---|---|
| Sway | Fast motions move hair and skirts further in one frame than the old limit | The limit is relaxed for motions that play once. Loops are unchanged |
| Hair, tails | They sink into the floor in death and roll, by up to about 0.9 head heights. In death 16% of the tail faces pass through the head, in jump and roll 2% of the hair faces pass through the arms | Sinking into the floor is now a warning. Intersections are still listed as problems and left for the joint optimization |
| Held items | A long sword passes through the head in run, punch and roll | Advice to put away held items in these motions |
| Export | No change needed | None |

## Known limits

- There is one motion of each kind. Blocking, dodging and more weapon attacks from the knight model are not connected yet.
- There are no transitions between motions, and no running or idling with a sword.
- The frame in which an attack lands is not marked.
- Nothing was tried in Unity or Unreal. Godot was [tried later](GODOT_TEST.md).
- Whether a model picks these motions by itself in real Codex and Claude Code conversations has not been tested.
