# Choosing a body and applying motions

Python 0.3.0a28, accepted locally on macOS with Blender 5.3.1. With two MCP tools a client gets a moving character, without writing modeling or animation code on the spot.

| Tool | Arguments | Result |
|---|---|---|
| choose_body | body (male, female, chibi), name, and for chibi parameters and colors (skin, basewear) | A new .blend with skeleton, weights and materials, and layout (mounts and body sizes in head heights) |
| apply_motion | character, motions (body: idle, walk, wave and [game and everyday motions](GAME_MOTIONS.md), face: blink, smile, angry, sad, surprised, several allowed), save_as, optional [adjust](GAME_MOTIONS.md#adjusting-a-motion) | Saved as a new character file. Every motion is an Action of its own, marked as looping or not. The first body motion and the first face motion are active |

- Both tools run in a separate background Blender and do not touch the scene the user has open. Open or append the returned file when needed.
- They only write new files and refuse a character name that exists. Characters are stored under characters in the [asset library](ASSET_LIBRARY.md), or in STUDIO_CHARACTERS.
- The body is the base. Expressions and other capabilities are installed as [character plugins](PLUGINS.md). Face motions need the expression plugin, and a missing one is reported.
- The bones of all three bodies use [VRM humanoid names](CHIBI_BASE.md#four-layer-specification). Walking loops on the spot.
- Since 0.3.0a37 there are also cat and dog bodies with motions of their own, which need no pack. See [animals on four paws](ANIMALS.md).

## Installing the packs

The male and female bodies and all motions come from third-party CC0 packs. They are not in this repository, and the tools do not download them automatically. Download the free versions from these pages and install them:

```sh
.venv/bin/studio-starter install downloaded-pack.zip
.venv/bin/studio-starter list
```

| Pack | Author | Use |
|---|---|---|
| [Universal Base Characters, Standard](https://quaternius.itch.io/universal-base-characters) | Quaternius | Male and female bodies |
| [Universal Animation Library, Standard](https://quaternius.itch.io/universal-animation-library) | Quaternius | Death for male and female. Run, punch, slash and roll for all bodies |
| [KayKit Character Animations, Free 1.1](https://kaylousberg.itch.io/kaykit-character-animations) | Kay Lousberg | Wave and death for chibi. Jump and hit for all bodies |
| [Mesh2Motion, selection for Studio 1](https://github.com/LeonardoMeng/3DAssets/blob/main/downloads/mesh2motion-studio-1.zip) | [Mesh2Motion](https://github.com/Mesh2Motion/mesh2motion-app) | Idle, walk, talk, pickup and opendoor for all bodies. Wave, clap, salute, confused and reject for male and female |

The license inside all four archives is CC0 1.0. Installation checks the SHA-256 and extracts only the files listed in [starter.json](../src/blender_mcp_studio/starter.json) and the license. When an author updates an archive its digest changes, and the content has to be checked again before the list is updated. Packs go to packs in the asset library by default, or to STUDIO_PACKS.

The Mesh2Motion archive is made for Studio. It holds ten clips of version 342da14 of the mesh2motion-app repository, without their compression, which not every Blender can read, and with the bone head renamed to Head. Nothing else was changed.

Since 0.3.0a38 idle and walk need this archive, on every body. Characters made earlier keep their motions until apply_motion runs again.

### What the free versions contain

- There is one male and one female body, both in the Superhero build with visible muscles. The regular and teen builds are only in the paid version.
- The free animation library has 43 clips and no wave.
- The glTF of the bodies refers to texture names that do not exist, such as T_Eye_Normal_png.png. Installation changes them to the names actually in the package.

## Converting motions

All three skeletons rest in a T-pose facing -Y, so the world rotation of each bone relative to the rest pose is passed on directly.

1. Hip movement is scaled by leg length.
2. The legs are bent again to [keep the feet on the floor](#keeping-feet-on-the-floor), then the whole body moves up or down until its lowest point touches the floor.
3. Bones missing in the source keep their rest pose. KayKit has no fingers, so the palm of the chibi body is open in a wave.
4. When arms or legs enter another part of the body, they are opened in steps of 4° (for legs, the feet are moved apart and stay on the floor). The smallest angle that separates them is used, up to 32°. Arms also avoid hair and parts on the head, and if they still touch, the elbow is straightened by up to another 40°. When the angle for the worst moments leaves another moment above the threshold, that one is included and the angle is chosen again. The result is written to opened.
5. Intersections, floor contact and the loop seam are checked frame by frame, and values above the threshold are written to warnings.

Normal squeezing at joints and fingers touching in a fist do not count as intersections. No warnings only means that no obvious fault was found. It is not a rating of animation quality.

### Keeping feet on the floor

If only leg angles are copied, feet of a different length float or slide. Now the source decides when each foot is on the floor and where it points, and the angles of thigh and lower leg are solved from that:

- On the floor, the foot is placed using the real sole mesh of this body.
- When standing, feet are locked. When walking on the spot, feet on the floor move back at one speed, as if planted on the ground.
- In the air, the path of the source is kept and blends smoothly into the next contact.
- If a leg cannot reach, the hips are lowered smoothly. The direction of the knee does not change.

The largest change to the legs compared with the source is written to legsBent, in degrees. Foot direction and upper body do not change, so a foot on tiptoe in the source stays on tiptoe. Existing characters need apply_motion again for this to take effect.

## Acceptance record

Idle and walk of all bodies and the wave of male and female were replaced in 0.3.0a38. Their results are in [everyday motions](GAME_MOTIONS.md#everyday-motions). The table shows the clips used before.

| Case | Result |
|---|---|
| Three bodies with three motions each | No warnings in all nine combinations, and no intersections between different body parts in any frame |
| Compared with the source motions | A separate script compared limb directions. Apart from deliberately opened angles and legsBent, the error is below 1°, including half frames |
| Feet on the floor | In nine combinations of three bodies, sliding is below 0.5% of the body height and nothing floats. Before the change the chibi walk slid by 9%, and the left foot was 1.3% to 3.1% above the floor in the wave |
| Chibi wave | Converted directly, the hand entered the head and the feet touched. This disappeared after opening the right arm by 20° and the legs by 4° |
| Female idle and walk | The hands touched the thighs, which disappeared after opening the arms by 4° |
| MCP | A standard client called both tools in turn over stdio. All three bodies succeeded, and duplicate names were refused |

Tests with packs need STUDIO_TEST_BLENDER and STUDIO_TEST_PACKS, where the latter points to the installed packs folder. See [test_starter.py](../tests/test_starter.py).

## Known limits

- Other clips in the packs have to be verified before they are registered in starter.json.
- Feet are placed for flat ground, and stairs were not tested. For jumping, rolling and falling see [game motions](GAME_MOTIONS.md).
- The male and female bodies have no shape parameters. They have mounts since 0.3.0a25. The twelve checks of studio-body do not apply to them, see [what is checked](OUTER_PARTS.md#what-is-checked).
- Only the body mesh is checked when applying motions. Hair, tails and other parts are checked by [check_character](OUTER_PARTS.md).
- Not tested in real Codex conversations.
