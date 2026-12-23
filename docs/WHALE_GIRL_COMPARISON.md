# Whale girl: Studio and mcp-for-blender with two prompts

2026-12-23, macOS, Blender 5.3.1. Studio 0.3.0a33 and mcp-for-blender 2.7.0 (latest release that day). The first part is a comparison only. The [second part](#second-round-free-shapes) repeats it after Studio got [free shapes](SHAPING.md). The character sheet, models and pictures are not in this repository because the rights to the character are unclear.

## How results are judged

**The only measure is how close the result comes to the picture**, by eye and with the two values for outline and color. This was decided on 2026-12-23, after both rounds. Triangle counts, file sizes and times are kept as information and are no advantage or disadvantage: how many triangles a character may have is [up to the user](PLANNING.md#limit-for-triangles), and without a limit finer is better.

## Conclusion

- **mcp-for-blender came closer to the picture** with both prompts, mainly in the face, painted textures, color gradient of the hair and outlines.
- **Studio's fixed parts limited likeness.** It was faster with the simple prompt and its walk is livelier, which does not count here.
- **The optimized prompt gave no measurable gain in likeness** for either tool. By eye it improved details: eyes, frills and pattern in Studio, ears and hair tips in mcp-for-blender. It cost more time in both.
- All four files load as GLB with skeleton, skin and both motions.

## Conditions

Four fresh Claude Code conversations with the same model, no memory and no source access, one run each. They could read and write files in an empty folder and use one of the two tools. The simple prompt asks for a character like the sheet with skeleton, walk, wave and GLB. The optimized prompt adds proportions, colors, nine described parts, an order of work and final checks, without naming any tool. Limit: 45 minutes, not reached. Two conversations ran at a time, so times are approximate.

mcp-for-blender ran in a separate Blender. Its paid or external generators, its external rigging and its cloud rendering were switched off, so this is not a test of everything it offers.

**Limitation:** the usage limit of the account was reached about 14 minutes into both optimized runs. Both conversations saw a notice and wrapped up early. The optimized results may therefore be worse than they could have been.

## Results

Overlap is the mean outline overlap in front, side and back view, on the first frame of the walk. An unrelated cat girl scores 0.49. Color is the mean color difference where both overlap, lower is better. Both only roughly measure likeness.

| | Studio, simple | Studio, optimized | mcp-for-blender, simple | mcp-for-blender, optimized |
|---|---|---|---|---|
| Time | 7:50 | 14:22 | 12:45 | 15:02 |
| Tool calls, without file access | 37 | 50 | 18 | 28 |
| Errors, file access included | 1 | 3 | 1 | 0 |
| Overlap | 0.878 | 0.861 | 0.901 | 0.894 |
| Color difference | 15.1 | 15.4 | 12.9 | 12.5 |
| Triangles | 117,000 | 151,000 | 280,000 | 284,000 |
| GLB size | 4.1 MB | 4.1 MB | 10.1 MB | 9.8 MB |

One of the three errors in the optimized Studio run came from the test setup: the empty library had not been set up with studio-init.

Motions: every loop closes and no part stays behind. In both Studio files a foot goes up to 1.5% of the height below the floor while walking, in mcp-for-blender at most 0.6%. The optimized mcp-for-blender walk has very short steps, and by its own report the sleeve passes through the side hair in the wave. The hand only reaches the cheek in all four. Foot sliding and intersections were not measured independently.

## How the parts were understood

| Part | Studio, simple | Studio, optimized | mcp-for-blender, simple | mcp-for-blender, optimized |
|---|---|---|---|---|
| Whale ears | Ears, on the ear mounts | Same | Fin-shaped ears that can move, too small | Ears, own bones on the head |
| Whale tail | Tail, on the tail mount | Same | Tail fin that can move | Tail, chain of bones from the hips |
| Headdress, ahoge | On the head | Same | Made | Made |
| Bow | Near the left ear | Same | Same place | Same place |
| Skirt, apron | Rigid, on the waist | Same | Skinned | Skinned |

No conversation took the whale ears for hair ornaments, not even with the simple prompt, which does not mention them. The optimized prompt names them as ears, so those two runs say nothing about this risk. One run each does not show that the mistake never happens.

**Correction:** an earlier version of this page said that the human ears of the standard body stay visible beside the whale ears. That was wrong. The chibi body has no ears. The skin seen beside the whale ears in the simple run is the bare side of the head between side hair and back hair, as a render of the body alone showed. The gap in the hair is a fault, but not a second pair of ears.

Points worth confirming with the user, judging from these runs: whether animal ears replace the human ears, where ears and tail attach, and which parts should move or stay rigid.

## What Studio could not do here

- Shoe straps: there is no mount on the feet.
- A smooth gradient on the hair. The optimized run added separate tips, with visible steps.
- A skirt that bends with the legs.
- Outlines and painted highlights as in the picture.
- Long side hair, which was shortened to keep the waving hand free.

# Second round: free shapes

Same day, Studio 0.3.0a34 in development, same sheet and same simple prompt, again fresh conversations with one run each. This time only one conversation ran at a time. The mcp-for-blender column repeats its better result from the first round, it was not run again.

## Why Studio was behind

Compared from the tool calls of the four conversations above:

- **No free modeling.** Studio offered fixed parts, and its tool descriptions told the client not to model. The other conversations wrote their own meshes.
- **No painted textures.** Eyes, hair gradient, apron picture and skirt pattern need them. Studio had plain colors.
- **No comparison of the whole character with the picture.** Only hair could be compared. The other conversations measured the sheet and looked at both side by side.
- **No outlines, and a rigid skirt.**

## Did the base body hold the AI back?

One run had to keep the visible base body with its head, face and hands, and was free in everything else. It scored the same as the runs without a visible body. **So the base body was not the main cause. The missing free shapes and textures were.** The base body still costs something: round hands without outlines and a fixed side profile of the face.

## Whale girl

| | Studio before | mcp-for-blender | Studio, body kept | Studio, free, run 1 | Studio, free, run 2 |
|---|---|---|---|---|---|
| Time | 7:50 | 12:45 | 13:07 | 18:53 | 15:55 |
| Overlap | 0.878 | 0.901 | 0.923 | 0.922 | 0.921 |
| Color difference | 15.1 | 12.9 | 11.9 | 11.4 | 11.8 |
| Triangles | 117,000 | 280,000 | 146,000 | 157,000 | 151,000 |

Run 1 met several faults of the new tool, which were fixed before run 2. The kept-body run lies between them.

## A second character

A fox ranger boy, drawn for this test, with short hair, trousers, a bag and one large tail. Both tools got the same sheet and prompt.

| | mcp-for-blender | Studio, free |
|---|---|---|
| Time | 8:56 | 7:24 |
| Overlap | 0.788 | 0.791 |
| Color difference | 17.9 | 13.1 |
| Triangles | 138,000 | 126,000 |

**This is a draw, not a win.** The outlines match equally well. Studio is closer in color, but the color value depends on the light of the test picture: mcp-for-blender made brighter materials, and by eye its face is cleaner while the Studio face looks grey in the shade. The first frame of the walk differs too, with the arms further out in Studio.

## What is better now, and what is not

- Better than mcp-for-blender in these runs: outline and color of the whale girl. Besides likeness: hair, skirt and tail that swing, and automatic checks of motions and files.
- Equal: the fox.
- Not better: time on the whale girl, grey shade on faces, eyes covered by side hair in the side view, arms held wide in the walk, and no blinking on painted faces.
- Shoes sank up to 2% of the height into the floor while walking in these files. That was fixed afterwards and checked by applying the motions again to both characters. The runs were not repeated.

One or two runs per case show a direction, not a reliable average.

# Third run: confirmed parts, no limit for triangles

Same day, Studio 0.3.0a35, same sheet. The part table was [confirmed first](PLANNING.md), and the client was no longer told to save triangles. One run, measured like run 2, on the first frame of the walk.

| | mcp-for-blender | Studio, free, run 2 | Studio, confirmed parts |
|---|---|---|---|
| Overlap | 0.901 | 0.917 | 0.920 |
| Color difference | 12.9 | 11.9 | 11.9 |
| For information: triangles | 280,000 | 151,000 | 716,000 |
| For information: time | 12:45 | 15:55 | 25:07 and 0:31 for the table |

Run 2 has 0.921 and 11.8 in the table above, because its walk was captured one frame earlier. **The two Studio runs score the same, so more triangles did not bring the result measurably closer to the picture.** By eye hair ends and outlines are cleaner. The headdress still looks like a row of beads, the side hair still covers part of the eye in the side view, and by its own report hands briefly touch the side hair in the walk.

# Fourth run: faults that the scores did not show

Same day, Studio 0.3.0a36 in development, same sheets, same simple prompt, fresh conversations. **One run for each character**, and mcp-for-blender was not run again. The scores are calculated exactly as before, on the first frame of the walk.

| | mcp-for-blender | Studio before | Studio now |
|---|---|---|---|
| Whale girl, overlap | 0.901 | 0.920 | 0.930 |
| Whale girl, color difference | 12.9 | 11.9 | 10.8 |
| Fox, overlap | 0.788 | 0.791 | 0.791 |
| Fox, color difference | 17.9 | 13.1 | 12.5 |
| For information: triangles, whale and fox | 280,000 and 138,000 | 716,000 and 126,000 | 854,000 and 510,000 |
| For information: time, whale and fox | 12:45 and 8:56 | 25:07 and 7:24 | 27:24 and 14:17 |

Studio before is the third run for the whale girl and the second round for the fox. **The scores move little, and one run each is within what chance can do.** The relaxed arms also bring the first frame of the walk closer to the pose of the picture, which helps the overlap without better shapes.

## What changed by eye

| Fault | Cause | Now |
|---|---|---|
| Grey faces | Undersides point away from the light, which darkens paint that already is right | Gone in both, also in exported files |
| Eye behind hair in the side view | Made by the client, but no score showed it | The comparison names the place and the lock. The eye is visible in both. In the whale girl its shape still differs, in the fox the bangs still cover a little |
| Arms held wide in the walk | The source clip belongs to a stocky figure | Arms hang as in the picture, on average 28 degrees below the T pose before and about 50 to 57 now |
| Hands through the side of cuffs | Wrists bent by up to 58 degrees | At most 10 degrees, and no finding in either walk. The new check finds the fault in the older files |
| Headdress like beads | A tube with waves | A ruffle with scalloped edge, also from the side and back. Its folds are more regular than in the picture |

## What is still different

- Whale girl: the back hair is flatter and its waves are weaker than in the picture, and weaker than in the third run. The tail is mostly hidden from behind. Side curls touch the arm slightly.
- Fox: the tail is a compromise, because the views of the sheet do not agree on it. Hair shows beside the cheeks in the front view. The hood touches an arm in the walk.
- Painted faces still cannot blink.

The second change to the list, at most two entries for each part, was made between the two runs: in the fox run the tail alone filled most of the list.
