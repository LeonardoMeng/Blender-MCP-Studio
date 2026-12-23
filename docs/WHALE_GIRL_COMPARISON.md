# Whale girl: Studio and mcp-for-blender with two prompts

2026-12-23, macOS, Blender 5.3.1. Studio 0.3.0a33 and mcp-for-blender 2.7.0 (latest release that day). A comparison only, nothing was improved. The character sheet, models and pictures are not in this repository because the rights to the character are unclear.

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
