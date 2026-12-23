# Trying exported characters in Godot

A first look at whether GLB files from [export_character](EXPORT.md) work in a real game engine. Godot 4.8, macOS, M1 Pro, 2026-12-23. The test scene is local (git-ignored `output/godot`) and lets a person walk two characters around with the keyboard: the chibi cat girl with twin tails and the realistic man, each with all ten body motions, plus five face motions on the cat girl.

## Result

Both files load with the default import settings and can be used.

| Checked | Result |
|---|---|
| Size and direction | 1.00 m and 1.82 m, scale 1, feet on the floor, facing +Z as glTF demands |
| Skeleton and skinning | 77 and 65 bones with the standard names. No torn or displaced parts seen |
| Materials | Colors, roughness and textures arrive. The white eyebrows below were already white in Blender |
| Expressions | All seven shapes are there. Five face motions play while the body moves |
| Sway | Hair tails, cat tail and skirt swing in the motions, as baked in Blender |
| Motions | Idle, walk, run, jump, punch, slash, hit, roll, death and wave play and blend into each other in 0.18 s |
| Floor contact | During contact in a run the toes move back at nearly constant speed, so the feet stay put when the game moves the character at that speed |
| Mounts | Arrive as nodes on the bones. A sword put on MOUNT_rightGrip follows the hand |

## Findings

| Finding | Belongs to | State |
|---|---|---|
| Eyebrows of the realistic bodies are white. The pack keeps their dark color in a second color layer that Blender and glTF programs do not use | Studio, when it loads the body | Fixed for newly made bodies. Existing character files keep white eyebrows |
| A face clip that moves only the face gets the rest pose of the whole skeleton in Godot, which would push the body into its T pose | Godot import | Worked around in the scene: copy the clip, keep only its blend shape tracks and play it with a second AnimationPlayer |
| Clips do not loop. glTF has no field for it, and Godot only guesses from names or import settings | Format and Godot import | Set in the scene. The result of export_character says which clips loop |
| The game has to know how fast to move the character. Measured from the clips: cat girl 0.48 m/s walking and 1.57 m/s running, man 0.99 and 6.20 m/s | Studio | Open. Studio could report the speed with each motion |
| "UVs are required to generate tangents" for parts without UVs, such as hair | Godot import | Harmless with plain colors. Textured hair would need UVs |
| The man is a 16 MB file, nearly all of it seven PNG textures | Studio | Open, for the joint optimization |

## Speed

1280 x 720 with shadows and 4x MSAA, vertical sync off. The crowd stands 5 to 15 m away. One run of two seconds per row, so small differences mean nothing.

| Cat girls in the crowd | With hair | With hair, no automatic detail levels | Without hair |
|---|---|---|---|
| 10 | 161 fps | 161 fps | 161 fps |
| 50 | 156 fps | 135 fps | 159 fps |
| 100 | 127 fps | 93 fps | 138 fps |

About 160 fps was the ceiling of this scene. Godot makes simpler versions of each mesh on import and shows them at a distance, so the hair costs little here. It stays a task for engines without this feature, for phones and for crowds close to the camera, none of which were tried. Each character also takes roughly 36 draw calls including shadows, because its parts and materials are separate.

## Limits

- Not tried: the VRM file, the female body, phones, web export, and swing computed live by the engine. Baked sway does not react to turning or stopping.
- Known intersections of hair, tail and body from [game motions](GAME_MOTIONS.md) are the same here.
