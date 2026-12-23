# The asset library

Since 0.3.0a33. Assets are kept apart from the code, in a folder that you choose. It can be on another drive, and it can be a Git repository of its own.

## Choosing the folder

```sh
.venv/bin/studio-init ~/my-3d-assets
.venv/bin/studio-init
```

Run them in the folder of the code. The commands are not on your PATH, so studio-init alone is not found.

The first command sets the folder, the second shows the current one. Run it again with another folder to switch. The former folder stays as it is.

- A new or empty folder is prepared. In a folder that is already a library, only missing parts are added. Files that exist are never changed.
- A folder that holds other files, or that is inside the code of Studio, is refused.
- The path, and the [limit for triangles](PLANNING.md#limit-for-triangles) if you set one, are recorded in config.json in blender-mcp-studio in the user data folder: ~/Library/Application Support on macOS, XDG_DATA_HOME or ~/.local/share on Linux, LOCALAPPDATA on Windows. STUDIO_LIBRARY takes precedence.
- There is no default. Without a folder, or when its drive is not connected, tools stop with a message that says what to do. They never create a library on their own. studio_status shows the state to the client.

## Layout

| Path | Content | In Git |
|---|---|---|
| studio-library.json | Marks the folder as a library | Yes |
| assets | GLB files for attach_parts and inspect_glb, and reference pictures | Yes |
| packs | Body and motion packs, installed with [studio-starter](STARTER.md#installing-the-packs) | Yes |
| characters | Character files | Yes, without previews |
| online | Imports from [Poly Haven](ONLINE_ASSETS.md) | Yes |
| exports | Exported GLB and VRM files | No |
| studio.db, requests, reviews | Search database, save requests, [plans](PLANNING.md) and review records of this computer | No |

The last two rows contain names and paths of your computer, or can be made again. The .gitignore written by studio-init leaves them out.

## Sharing it with Git LFS

studio-init also writes a .gitattributes that sends models, pictures, audio and video to [Git LFS](https://git-lfs.com). Studio runs no Git commands itself.

```sh
git lfs install
git clone https://example.com/your/assets.git ~/my-3d-assets
.venv/bin/studio-init ~/my-3d-assets
```

Without Git LFS, a clone holds short text files in place of the models. studio-init reports them, tools refuse them by name, and git lfs pull in the library downloads the real files.

Before publishing a library, check the license of every file, and check .blend files for paths of your computer. Blender stores some in the file.

## Coming from an earlier version

Until 0.3.0a32 everything was in the user data folder. To keep using it there, run studio-init on that folder. To move, run studio-init on a new folder and copy the subfolders over. Do this before saving characters to the library, because the database records where the files were.
