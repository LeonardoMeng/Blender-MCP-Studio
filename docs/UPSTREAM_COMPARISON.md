# Comparison with mcp-for-blender

Checked on 2026-12-23. This compares the README and tool source of [mcp-for-blender](https://github.com/ahujasid/mcp-for-blender), main branch at 2.7.0, with the code of Studio 0.3.0a30. It is only a record. The "Later" column lists candidates, not a development plan.

The two have different aims. mcp-for-blender lets an AI write Python in the Blender the user has open. It can do anything, and the result depends on the AI's code. Studio offers a fixed character workflow, processes character files in the background and checks every step automatically.

## What it has, and where Studio stands

| mcp-for-blender | Studio today | Later |
|---|---|---|
| execute_blender_code: runs any Python in the open Blender | Not in the open Blender. Since 0.3.0a34 shape_character runs [scripts for character shapes](SHAPING.md) in a locked background process | Use it together with mcp-for-blender for scenes |
| get_scene_info: reads the open scene | Partly. scene_summary passes on to an mcp-for-blender that the user configures and only returns a summary | |
| look: viewport, camera, several angles and animation strips, as solid, wireframe, X-ray, rendered and more | Partly. check_character gives four views, preview_motion gives a motion strip and measures sliding and intersections. Only character files, not the open window, in a fixed style | |
| search_assets, import_asset: Poly Haven | Yes. search_online_assets and import_online_asset, with source and license recorded automatically | |
| Same: Poly Pizza (low poly, CC0 or CC-BY) | Not connected, needs an API key | The CC0 part could be connected with a key |
| Same: Sketchfab (models uploaded by users) | Not connected, licenses differ by model | Licenses must be checked one by one |
| generate_3d: models from text or images with Tripo, Hunyuan 3D, Rodin or Meshy | No | Suits props and accessories |
| rig_model: rigs any model, with external services for bipeds, quadrupeds and more | No. Humanoids use standard bodies with their own skeleton and weights | To be considered for quadruped characters |
| generate_image: generates pictures | No | Could become optional, for character sheets, or users supply their own |
| generate_video: turns an animation into realistic video | No | |
| generate_gaussian_world: generates Gaussian splat scenes | No | |
| render_cloud: cloud rendering | No | |

Generating 3D models, pictures, videos and scenes, and cloud rendering, need paid credit or a provider key.

## What Studio has without a matching tool there

An AI could write code to do some of this with mcp-for-blender, but there are no dedicated tools.

- Standard bodies: male, female and chibi, with shared bone names and mounts, and shape parameters for chibi.
- Character plugins: expressions, clothes and swinging hair, tails and skirts, checked automatically on installation.
- Attached parts: ears, tails, hair and more described by mount and head height, usable on different bodies.
- Ready motions: idle, walk, wave and seven game motions, with feet kept on the floor and fewer intersections.
- Character checks: which part, frame and position has a fault, and how to fix it.
- Local asset library: scanning, component marks and provenance, with every save confirmed by the user.

## License

mcp-for-blender is under GPL-3.0 or later since 2.4.0. MIT only applies to 2.3.4 and earlier, see its [LICENSE-MIT](https://github.com/ahujasid/mcp-for-blender/blob/main/LICENSE-MIT). Studio is under MIT and contains no copy of its code. It only uses it as a reference for features, or connects to it as a separate process.
