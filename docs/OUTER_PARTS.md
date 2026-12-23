# Attaching parts, checking characters and requesting a save

Python 0.3.0a31, accepted locally on macOS with Blender 5.3.1. Following [choosing a body and applying motions](STARTER.md), a client can make a moving character with parts using only MCP tools.

| Tool | Arguments | Result |
|---|---|---|
| attach_parts | character, parts, save_as | Puts ears, tails, hair, held items and more on mounts, saved as a new character file |
| check_character | character | Problems, warnings and a picture with four views (front, front left, left, back) |
| request_save | character, note | Leaves a request to save to the library. **It does not save anything** |

The typical order is choose_body, [character plugins](PLUGINS.md) by purpose, attach_parts, apply_motion, check_character. If there are problems, change the parts and check again. Once the user is satisfied, call request_save. All tools run in a separate background Blender. They do not touch the scene the user has open and do not change existing character files.

## Describing parts

The three bodies share one coordinate system: the origin is the mount, X points to the character's left, Y behind it, Z up, and 1 is one head height. The same part therefore fits both the chibi and the realistic bodies.

```json
{
  "name": "cat ear", "mount": "leftTopEar", "mirror": true,
  "shapes": [{
    "type": "tube", "color": "#4a3728",
    "points": [[0, 0, -0.08], [0.04, 0, 0.12], [0.07, 0, 0.32]],
    "radii": [[0.17, 0.05], [0.12, 0.04], 0]
  }]
}
```

| Shape | Use |
|---|---|
| tube | Closed shape whose thickness varies along a path, can be flattened and pointed. For ears, tails, horns and locks |
| ball | Ellipsoid |
| mesh | Vertices and faces given directly |
| model | A GLB in the asset folder (STUDIO_ASSETS), attached at its own origin and adjusted with turn and move. Imported [online assets](ONLINE_ASSETS.md) are here too |

- choose_body and check_character return layout with the position of every mount and body section. Part coordinates are the target position minus the mount position, so there is no need for test balls.
- mirror also makes the other side, for ears that come in pairs.
- A part with the same name is replaced, so submit it again to change it. Motions already applied are kept and need not be applied again.
- For hair prefer [make_hair](HAIR.md), and add here only shapes it cannot make, such as buns or an ahoge.
- Parts are regenerated from a reference. Moving parts from one character to another is not offered.
- Mount names are the same as on the [standard chibi body](CHIBI_BASE.md#mounts). Mounts on the male and female bodies are placed automatically in choose_body. Early male and female characters without mounts have to be created again.

## What is checked

| Check | Meaning | What is returned for fixing it |
|---|---|---|
| attachment | Does not follow the right bone | Attach it again |
| floating | The part or one piece of it floats | move, which closes the gap when added to the coordinates of that piece |
| buried | More than 90% of the vertices are inside the body | Move it outwards or make it larger |
| crossing | Passes through another body part | Position, the bones involved, and the motion and frame |
| scalp | Scalp shows between locks, only a warning | Position. A cap from make_hair can cover it |
| floor | Below the floor | Depth and moment |

- Faults in the rest pose and in any motion in the file count as problems. The eight test poses are extreme and only count as warnings.
- About 25 frames are taken from each motion at most, so very short intersections may be missed. [preview_motion](MOTION_PREVIEW.md) checks every frame of one motion and shows it as a strip.
- The chibi body also runs its twelve original checks. The male and female bodies come from a third party and run only five, for body, bones, hierarchy, mounts and deformation. The others are listed in skipped.
- sources lists the [sources and licenses](ONLINE_ASSETS.md#sources-and-licenses) of body, parts and motions.
- Installed character plugins are checked again, see [install checks](PLUGINS.md#install-checks).
- The checks only find obvious faults and do not judge beauty. The client should also look at the four views.

## Confirming a save by hand

request_save checks the character again and records the file digest. MCP has no tool that writes to the asset library. Only the user can save, in their own terminal:

```sh
.venv/bin/studio-save list
.venv/bin/studio-save confirm REQUEST_ID
.venv/bin/studio-save decline REQUEST_ID --reason "reason"
```

- confirm shows the preview path, parts, motions and check results, and writes only after the character name is typed. Outside an interactive terminal it refuses.
- If the file changed after the request, it refuses and a new request is needed.
- Saving stores a structure snapshot and the geometric size of every part, and search_assets can then find the character by part name for later reference. The character file stays in the characters folder, so do not move or delete it.
- The first confirmation creates the database studio.db in the [asset library](ASSET_LIBRARY.md), or at the place given by STUDIO_DB. Requests are in the requests folder by default, or in STUDIO_REQUESTS.

This confirmation prevents mistakes by a client and saving without permission. It is not a security boundary: a client that can run any command on the machine could in theory imitate a terminal, so do not allow clients to run studio-save.

## Acceptance record

| Case | Result |
|---|---|
| Chibi cat-ear girl | A standard MCP client called five tools in turn over stdio, without modeling code, and the check passed. After confirmation it was found by searching for cat ears, before that it was not |
| Three bodies | The same ears and tail with three motions passed the check on all of them. Attaching again while a motion is active gives the same position as at rest |
| Five parts made wrong on purpose | Floating, buried, touching the floor and passing through an arm were each found by the matching check. Applying the returned move removed the floating fault |
| Following and mirroring | A separate script turned the bones: parts keep their position relative to the bone, left and right are symmetric, normals point outwards |
| Refusals | A mistyped name, a non-interactive terminal, a changed file and a second confirmation wrote nothing to the library |

See [test_outer.py](../tests/test_outer.py). All of these save tests used temporary libraries.

## Known limits

- Parts are rigid. Tails and named parts can swing with the [sway plugin](PLUGINS.md#sway-plugin). Clothes and shoes use the [outfit plugin](PLUGINS.md#outfit-plugin), with small items such as pockets and collars added as parts.
- Intersections between parts are not checked, for example between hat and ears.
- When apply_motion adjusts arm angles it avoids the body and parts on the head but no other parts, so check again after applying motions.
- Not tested in real Codex and Claude Code conversations.
