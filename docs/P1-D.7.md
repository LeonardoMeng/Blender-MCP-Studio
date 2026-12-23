# P1-D.7: Animation, shape keys and performance controls

Python 0.3.0a17. On top of the [scene identity of D.2](P1-D.2.md), the [driver definitions of D.4](P1-D.4.md) and the [materials of D.6](P1-D.6.md), this adds animation records from a single observation. SQLite stays at schema 5, and no snapshots are stored or links across files created.

## Entry points and boundaries

- Offline, use `background.offline(path, target, allowed=check, trusted=True, level="animation")` with the [execution limits for trusted, self-contained projects](P1-D.1.md). The saved frame of the target scene is read, without playback and without walking the timeline.
- For the active scene, use `await bridge.scene(target, level="animation")`. A trusted host offers a fixed get_scene_animation without arguments, which calls active(session_id) of the [collector](../src/blender_mcp_studio/_blender_animation.py). Two observations in a row have to agree. There are still three public MCP tools.
- Animation is traced through the objects, data, shape keys, materials and shader trees the scene can reach. Orphan actions that are not used are left out. Coverage is partial, and the active response and the combined background output are each limited to 1 MiB. Long animations are not paged.

## Reading the evidence

| Field in animation | Interpretation |
|---|---|
| timeline | Start and end, current frame and subframe, markers, nominal frame rate and base. The actual frame rate is fps divided by fpsBase |
| actions | Action definitions by ID within the source. Layered actions record slots, and the channel bags within layers and strips. Legacy actions list F-Curves directly. A slot handle is only valid within its action. Property path, array index, keyframes, interpolation, handles, sampled points and types of curve modifiers are recorded |
| owners | The current action and NLA tracks of a target ID. Bound, legacy and unresolved slots are told apart. A strip ID combines target, track and order of strips and is only valid within this observation. Source range, playback range, scale, repeats, reversal, blending, mute, and time and influence curves are kept |
| objects | Links shape keys, paths of pose bones, names of custom properties on bones, hints of constraints, UV layers and material trees. Bones are recorded as control candidates, and use for the face has to be confirmed later |
| shapeKeys | Basis key, relative key, value range, current value, vertex group and path of the driver target per data block. They can be compared with source variables, targets and expression text in owners. The region really deformed and the quality of weights were not measured |

[Validation and comparison with an export](../src/blender_mcp_studio/animation_capture.py) checks frame rate, objects, basis keys, references, slots, order of keyframes and strip identity. compare_export takes a source capture chosen by the caller and a P1-C animation report of a GLB. It lists the measured export channels separately from source controls that channels cannot prove, such as NLA, slots, active bindings, drivers, shape key definitions and bone controls. Without matching evidence they stay unverified, and equal names or time ranges are not taken as a derivation.

## Local acceptance

macOS, Python 3.12.4, Blender 5.3.1. The test fixture creates a project in a temporary folder and separately exports a GLB sampled by scene. The export only runs while building the sample. The collector only reads definitions, runs no driver expressions and bakes nothing. The original file is identical in bytes before and after offline capture.

| Case | Result |
|---|---|
| D17 | The custom property smile on the face is the shared source of two muted drivers, which point to the mouth corner and to a corrective shape key. The relation of basis and corrective key, the range of −0.5 to 1.5, target paths, source object and property path can all be checked. Only the definition is verified, not how it behaves |
| D18 | Two actions are used four times across three tracks. The first two strips of the main track share one action with two slots and have separate instance IDs. The first strip has source frames 1 to 11, a scale of 1.5, 2 repeats and playback frames 1 to 31. The other action is reversed and added, with 2 frames each of blend in and out. A muted track and a muted strip were also tested |

Also tested were the current frame 12, a smile marker, a frame rate of 30/1.001, a jaw control bone, animated inputs of a Mapping node, UV layers and refusal of damaged references. In the real GLB a translation channel was found, and no source driver or track structure was concluded from it. The active path uses a separate background Blender with a test bridge. Reading legacy channels was only verified with simulated data. Older Blender versions, other systems, third-party graphical add-ons and large production projects were not measured.

Rerun with this command.

```sh
STUDIO_TEST_BLENDER=/Applications/Blender.app/Contents/MacOS/Blender .venv/bin/python -m unittest discover -s tests -p test_animation_capture.py -v
```

Source code and separate wheel each passed 169 Python tests, 9 of them dedicated. The CLI and stdio restart of the package passed. TypeScript passed 4 and skipped 1, and Python MCP passed 5.
