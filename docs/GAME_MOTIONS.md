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

All of them come from the free CC0 packs of Quaternius and KayKit.

- Motions are bound to the standard bones, so every character made from the three bodies can use them, whatever its proportions, hair, clothes or accessories. Models from elsewhere cannot use them yet: they first need a skeleton mapped to the standard names.
- Run, jump and roll play on the spot, and the game moves the character. The body moves back when hit or falling.
- airborne lists the frames in which the body is off the floor, so a game can split takeoff, flight and landing.
- slash needs a held item: attach it to rightGrip with attach_parts, with the blade towards -Y.

## Everyday motions

Since 0.3.0a38, from [Mesh2Motion](https://github.com/Mesh2Motion/mesh2motion-app) (CC0), whose clips move the fingers. They need [their own archive](STARTER.md#installing-the-packs).

| Motion | Name | Playback | Clip | Bodies |
|---|---|---|---|---|
| Stand | idle | Loop | Idle_Subtle | All |
| Walk | walk | Loop | Walk_Relaxed | All |
| Wave | wave | Loop | Greeting | Male and female. Chibi keeps KayKit Waving |
| Talk | talk | Loop | Idle_Talking | All |
| Take from the floor | pickup | Once | Pick Up | All |
| Open a door | opendoor | Once | Open Door | All |
| Clap | clap | Loop | Clapping | Male and female |
| Salute | salute | Once | Salute | Male and female |
| Scratch the head | confused | Once | Confused | Male and female |
| Refuse | reject | Once | Reject | Male and female |

- The hands are relaxed in idle and walk. The clips used before kept them closed to fists on the male and female bodies.
- On the chibi body the hand does not reach the forehead in salute or the head in confused, the palms do not meet in clap, and the arms enter the body in reject. apply_motion refuses these four and lists what the body can play.
- The chibi hand is a mitten, so only bending and the thumb show.
- Walk is calmer than before on the chibi body. Long hair at the sides swings about 1 cm instead of 8 cm, twin tails and a cat tail swing more than before.
- pickup and opendoor move an empty hand. Things are not grabbed, and there is no door.

## Adjusting a motion

Since 0.3.0a39, `adjust` in apply_motion changes a body motion to fit the character, for example `{"run": {"lean": -12, "kneeBend": 80, "armsOut": 4}}`. Without it nothing changes.

| Value | Meaning |
|---|---|
| armsOut, armsForward | Degrees to move the whole arm away from the body or forward, below 0 the other way |
| armSwing, elbowBend, fingerBend | Factors for the swing of the arm and the bend of elbow and fingers |
| wristBend, wristTwist | Most degrees that the hand may bend or roll against the forearm |
| left, right | The values above for one arm only |
| lean | Degrees to lean the trunk forward, below 0 back. The head keeps half of its look ahead |
| chestTwist | Degrees that the chest turns along with the arms when they swing furthest. The arms keep their direction, which keeps them out of the back |
| shoulderFollow | Share of the swing of the arm, 0 to 1, that the shoulder rolls along with, in place of its own movement. Bind wings and plates above shoulder armor to leftShoulder and rightShoulder, then they give way to the arm |
| kneeBend | Most degrees that a knee may bend while its foot is in the air |
| stride | Factor for how far the feet move forward and back |
| bounce | Factor for how deep the hips sink below their highest point |
| speed | Factor for the tempo |

- The result holds `pose`: the smallest and largest degrees of lean, arms, elbows, wrists and knees. Apply once, read it, then adjust.
- Values count from the ready motion, so a second call starts anew. They are kept in the action as `studio_adjust`.
- Feet are planted after stride, bounce and speed, so they still do not slide. A knee is straightened only as far as the floor below the foot allows, so the result can stay above kneeBend. A lower bounce makes room.
- After a strong adjustment a hand can still meet the body. The arm is then opened as without adjust, see opened.
- Motions of the cat and dog bodies and of the face cannot be adjusted.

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
| Adjusting a bulky robot | Same shape before and after. Hands in the thigh armor: walk 4.9% of their faces to none, wave 17% to none. Run: lean 20 to 30 degrees down to 8 to 18, knee at most 122 degrees down to about 100, no sliding found by preview_motion. The shin armor still meets the thigh when the knee is bent most. With chestTwist 20, shoulderFollow 0.8 and the wing plates bound to the shoulders, the upper arm no longer enters the back plate, and the part of the plates hidden in the shoulder armor falls from 27% to 2% |
| Slash with a sword | No intersections for male and female, with the blade pointing the right way. The hilt passes through the waist of the chibi body in the lunge |
| Chibi with cat ears and twin tails, clothes, expression and sway | All seven motions play, and hair, tail and skirt swing along. The intersections in the next table remain |
| GLB export | Twelve motions match the original character after loading again, with correct loop flags |
| Male and female bodies with all ten everyday motions | No warnings. In wave the fingertips rest on the hip and in confused on the head, as meant |
| Salute of the female body | The fingertips entered the thigh at the end, because only the worst moments were looked at when opening the arm. Others count now too |
| Chibi with idle, walk, talk, pickup and opendoor | No warnings. The other four are refused |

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
