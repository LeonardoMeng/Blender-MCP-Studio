# Searching and importing CC0 assets online

Python 0.3.0a29, accepted locally on macOS with Blender 5.3.1. The client can find and fetch realistic props, materials and lighting directly instead of making them from zero. The current source is [Poly Haven](https://polyhaven.com), whose assets are all [CC0](https://polyhaven.com/license) and need no account or key.

| Tool | Arguments | Result |
|---|---|---|
| search_online_assets | query, kind (model, texture, hdri), optionally limit and offset | Name, author, license, size, face count and page, with a thumbnail for each result |
| import_online_asset | asset, resolution (1k, 2k, 4k, default 1k) | Downloads and prepares usable files, and returns paths, measured size and a preview |

- Search works in Chinese and English. The service matches by meaning and always returns something, so the client has to judge from the pictures whether a result really fits.
- There are no characters, clothes or cartoon-style assets.
- Only new files are written, and the scene the user has open is not touched. Importing the same version again uses the existing files without another download.
- Search terms are sent to polyhaven.com, so do not include private information. The other tools still work offline.

## Files after import

| Kind | Content |
|---|---|
| model | A collection in a .blend, and a GLB in the asset folder (STUDIO_ASSETS) that works directly with [attach_parts](OUTER_PARTS.md#describing-parts) |
| texture | A material in a .blend, with a sample panel tiled at real size |
| hdri | A world environment in a .blend |

All textures are packed into the file, and units are metres. Files go to online in the local data folder by default, one folder for each asset, or to the folder in STUDIO_ONLINE. The folder name contains resolution and version, so an update by the author does not overwrite the old version.

To put a prop into a character's hand, use turn (angles around its own origin) and move (shift in head heights) to bring the handle to the palm:

```json
{
  "name": "katana", "mount": "rightGrip",
  "shapes": [{
    "type": "model", "file": "antique_katana_01-1k-0dfd31f5.glb",
    "size": 1.6, "turn": [90, 0, 0], "move": [0, -0.22, 0]
  }]
}
```

## Sources and licenses

Every import records title, author, page, license and provider in four places:

1. source.json in the asset folder, which also has the import time, download addresses and the SHA-256 of every file.
2. Inside the GLB, where it survives copying and renaming.
3. The asset information of the .blend. Author and license show in Blender's asset browser.
4. The character file that uses the model. check_character and request_save return sources, which lists where body, parts and motions came from. The user also sees this when confirming a save to the library.

A GLB that someone put into the asset folder without a record shows its license as unknown. Nothing is guessed.

```sh
studio-online list
studio-online search chair
studio-online import ArmChair_01
```

## Safety limits

- Connects only to three fixed Poly Haven domains, follows no redirects and uses only HTTPS.
- A single file is at most 128 MiB and one import at most 200 MiB. Every file is checked by MD5.
- Downloads only glTF, textures and HDR files, never the .blend offered by the provider, so no scripts come along.
- A failure at any step leaves nothing half-finished.

## Program name

Poly Haven offers its API for free, but [requires every program to state its own name in requests](https://polyhaven.com/our-api) and to tell users that the assets come from Poly Haven. The default is a generic name without the project name, which STUDIO_USER_AGENT can change. **It should be changed to the official name before a public release.**

## Acceptance record

| Case | Result |
|---|---|
| Size | Armchair, potted plant, katana and fish knife differ from the sizes on the website by at most 3 mm |
| Look | A separate script appended chair, plant, katana, mud and sky to one scene and rendered it with Cycles, with all textures present |
| Held item | A chibi character holding the katana plays idle, passes the check, and lists the authors of katana and motions as sources |
| MCP | A standard client over stdio searched all three kinds in Chinese and imported a model. The second import did not download again |
| Failures | Unknown domains, damaged files, excess size, unsafe file names and a lost connection were all refused without leaving files |

Automatic tests use a simulated service without a network, see [test_online.py](../tests/test_online.py).

## Known limits

- Poly Pizza is not connected. Its API requires a key and answers 401 without one.
- Materials have no displacement, so close up the relief of a surface comes from normals only.
- Parts are rigid, so props do not bend. Fingers do not close around them automatically.
- Not tested in real Codex and Claude Code conversations.
