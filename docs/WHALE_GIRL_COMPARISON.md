# Whale girl: Studio and mcp-for-blender with two prompts

2026-12-23, macOS, Blender 5.3.1. Studio 0.3.0a33 and mcp-for-blender 2.7.0 (latest release that day). The first part is a comparison only. The [second part](#second-round-free-shapes) repeats it after Studio got [free shapes](SHAPING.md). The character sheet, models and pictures are not in this repository because the rights to the character are unclear.

## Conclusion

- **mcp-for-blender came closer to the picture** with both prompts, mainly in the face, painted textures, color gradient of the hair and outlines.
- **Studio was faster with the simple prompt, its files have about half the triangles or less, and its walk is livelier.** Its fixed parts limit likeness.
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

A related fault did happen in Studio: **the human ears of the standard body stay visible beside the whale ears**, so the character has two pairs. It arises when the body is chosen, the final check does not report it and neither conversation mentioned it.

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

One run had to keep the visible base body with its head, face, ears and hands, and was free in everything else. It scored the same as the runs without a visible body. **So the base body was not the main cause. The missing free shapes and textures were.** The base body still costs something: round hands without outlines and a fixed side profile of the face.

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

- Better than mcp-for-blender in these runs: outline and color of the whale girl, about half of its triangles there, hair, skirt and tail that swing, and automatic checks of motions and files.
- Equal: the fox.
- Not better: time on the whale girl, grey shade on faces, eyes covered by side hair in the side view, arms held wide in the walk, and no blinking on painted faces.
- Shoes sank up to 2% of the height into the floor while walking in these files. That was fixed afterwards and checked by applying the motions again to both characters. The runs were not repeated.

One or two runs per case show a direction, not a reliable average.
