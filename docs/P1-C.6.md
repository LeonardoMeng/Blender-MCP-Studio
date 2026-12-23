# P1-C.6: Animation clips and channels of a GLB

Python 0.3.0a9, macOS arm64, Python 3.12.4. Isolated local acceptance passed. SQLite is at schema 4, and P1-C.7 had not started.

## Local usage

```sh
studio-scan roots
studio-scan validate ROOT_ID "characters/performance.glb" --animations
```

Use the ID of an authorized folder and a path relative to the root. To name a database, put the same --db argument before the subcommand. --animations includes the structure graph automatically and can be combined with --rig, --geometry and --materials. The default checks, scans and three read-only MCP tools do not change. The detailed report is printed by the command, and the local index only records the task and kind of result.

## How to check the report

First check status and diagnostics at the top level, then read facts.animations.clips. A file without animation returns an empty list.

- **Identity of clips.** id and locator lead to the animation component in facts.graph, and the original name is kept. Clips with equal or no names can be located separately. Identity only applies to the content of this file.
- **Time.** In seconds. start of a clip is the earliest first key of its channels, end the latest last key, and duration the difference. A channel with a single key has a duration of zero. keyframes of a clip is the sum over channels, and a shared sampler counts once per channel. Each channel keeps times and the differences between neighbors, intervals, without assuming a fixed frame rate.
- **Targets.** target_nodes and target_joints record the deduplicated target nodes and those among them that are skin joints. In channels, node is the ID in the structure graph, node_index the node index in the source, and joint_slots lists each skin and slot it belongs to. A joint may belong to several skins.
- **Channel values.** sampler is the sampler index within the clip, and input and output are accessor indices. property tells translation, scale, rotation and morph weights apart. Translation is in metres, and rotation is a quaternion in xyzw order. Each row of weights follows the slots of morph_targets. Together with --rig, channel IDs lead to the morph instance, and original static weights stay separate.
- **Interpolation.** STEP, LINEAR and CUBICSPLINE are supported. The sampled values are kept in values. in_tangents and out_tangents of cubic splines are stored separately, do not count as extra keyframes, and are not checked as unit quaternions. Normalized integers are restored by component range. The reader does not resample, play back or infer looping or the meaning of a motion.

## Faults and resource limits

Times have to be non-negative, finite and strictly increasing. Number and shape of input and output, non-finite values, repeated target properties and length of rotation keyframes are checked. The tolerance for the length of floating point quaternions is 0.0001, plus one quantization step for integers. Invalid channels are marked invalid, external data that was not read unknown, and unsupported targets unsupported. If a clip has unfinished channels, its state is incomplete, and overall start, end, duration and number of keys are left empty. After the checks have passed, wrong values in one channel do not affect other readable channels. Errors found by the checks, such as references out of range, still stop the analysis of the whole file.

The budgets for files, structure and time apply. The animation report has another limit of 1 million units, used up by reserved times and intervals, output components, target nodes, joint slots and references to morph targets. Going over returns skipped without half an animation report. Not implemented are animations through extended property pointers, retargeting, additive use and storing in the database.

## Local acceptance

See the [analysis module](../src/blender_mcp_studio/animations.py), the [11 dedicated tests](../tests/test_animations.py) and the [package test](../tests/smoke_install.py). Own temporary GLB files were used.

| Case | Measured result |
|---|---|
| C11 several clips and uneven sampling | Two animations with the same name have different IDs. The first spans 0 to 3 seconds over its channels, with translation at 0.5, 0.75 and 2 seconds, intervals of 0.25 and 1.25 seconds, and scale using STEP. The second runs from 1 to 4.5 seconds with a duration of 3.5 seconds. Target joints and ordinary nodes were checked separately |
| C12 bones and expression mixed | A clip of 1 second contains rotation and morph weights for two slots. Joint IDs and morph slot IDs match the rig report. The weights of the two cubic spline keys are [0, 0.25] and [1, 0.5], with in and out tangents stored separately |
| Boundaries and regression | Covers single keys, sparse displacement, normalized integer rotation, non-unit tangents, shared samplers, several skins, missing external data, isolation of invalid input and stopping by budget |

107 Python tests passed each for source and separate wheel. The CLI and stdio restart of the package passed. With all four analysis options, C11 and C12 exit with 0, a sample with repeated timestamps exits with 1, and the source bytes do not change. TypeScript passed 4 and skipped 1, and Python MCP passed 5, covering reading each other's data. Windows, Linux and large real animated assets were not measured.
