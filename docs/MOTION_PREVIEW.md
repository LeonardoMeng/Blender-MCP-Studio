# Motion preview

Python 0.3.0a27, accepted locally on macOS with Blender 5.3.1. check_character only shows a character standing still. preview_motion lets the client see a motion unfold and find intersections and sliding feet by itself.

| Argument | Meaning |
|---|---|
| character | Character name |
| motion | Motion name, by default the active one. Body and face motions both work |
| start, end | Look only at these frames, by default the whole motion |
| focus | body (default), feet, head, leftHand, rightHand. Face motions default to head |

It returns a strip of pictures and findings. The tool runs in a separate background Blender, only reads a copy of the character file, and stores pictures in characters/previews.

## Reading the picture

- Time runs from left to right in up to eight moments, with the frame number at the top left. If something intersects, the nearest moment is replaced by the worst frame.
- There are four rows by default: front, left side, back, and a close-up of the feet from the left. Other focus values have three rows.
- **Red rings** mark intersections.
- **The four-colored ruler under the feet** is the scale of the floor. When walking on the spot it moves back at the walking speed of the character, so a foot on the floor should stay on the same place of the same color. If foot and color drift apart, the foot slides.

## findings

| Check | Meaning | Threshold |
|---|---|---|
| crossing | Body parts pass through each other, or a part passes through the body. Every frame in the chosen range is checked | Same as apply_motion and check_character |
| sliding | A foot slides against the floor while touching it | 4.5% of the body height |
| hover | A foot never touches the floor in the whole motion | More than 1% of the body height above it |

Every finding has a look. Pass its start, end and focus back to see it closely. crossing can be fixed with attach_parts or apply_motion. For sliding and hover, apply the motion again with apply_motion, which [keeps the feet on the floor](STARTER.md#keeping-feet-on-the-floor). If a problem remains, the client should tell the user. slide in the result is the largest slide in the whole motion, as a share of the body height.

Motions that play once, such as jump and punch (loop is false), are checked against a floor that stands still and need not end as they began. Roll and death allow a little contact between body parts, 5% for roll and 1.5% for death.

Walking speed is the median movement per frame of all foot points on the floor, and 0 when standing. When a realistic body walks, the rolling foot alone causes a movement of about 2.5%, which looks normal, so the threshold lies above that. This value dates from before feet were kept on the floor. Motions applied now stay below 0.5%.

## Acceptance record

| Case | Result |
|---|---|
| Motions broken on purpose | A 10% side slide, a floating body and an arm through the body were all found. Standing still and moving back evenly caused no false alarm |
| Male and female walk | No findings, and the pictures look normal |
| Chibi walk | Each foot slid by about 9% of the body height, because the foot in the source moves fast and then slow after landing |
| Wave | The left foot never touched the floor: 3.1% above it for the male body, 1.3% for chibi. The male and female waves both come from KayKit, and the pictures showed bent knees and toes on the floor |

The last two were real faults of apply_motion in 0.3.0a27. They are fixed since 0.3.0a28, and all nine combinations of three bodies have no findings. See [test_preview.py](../tests/test_preview.py).

## Known limits

- The ruler assumes that the character walks at an even speed. Stylized motions with uneven foot speed are reported as sliding and have to be judged from the picture.
- In motions that play once, a foot that the source moves quickly on purpose does not count as sliding. Neither do frames with the body off the floor.
- Intersections between parts are not checked, and whether a motion looks good is not judged.
- Not tested in real Codex and Claude Code conversations.
