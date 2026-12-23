# Standard chibi body

Python 0.3.0a23, standard studio-chibi 1.0.0, accepted locally on macOS with Blender 5.3.1. Bodies are no longer modeled from zero each time. Every character starts from the same skeleton, mesh, weights and mounts, adjusts only body parameters and then adds outer parts. This stage built the parts of [P4 skeleton and P5 skinning](ROADMAP.md) that chibi needs ahead of schedule. It does not include a realistic body.

The body is generated directly by code in [body.py](../src/blender_mcp_studio/body.py), without any third-party model, and is covered by the MIT license of this repository. The data of the standard is in [body_standard.json](../src/blender_mcp_studio/body_standard.json).

## Usage

```sh
.venv/bin/studio-body standard
.venv/bin/studio-body build character.blend --set headRatio=2.0 --set girth=1.1
.venv/bin/studio-body check character.blend --trusted
```

- build only writes new files and refuses to overwrite one of the same name.
- check measures a temporary copy and does not change the original. If it fails, the exit code is 1 and every reason is listed. Blender has no sandbox, so only check projects you trust.
- For characters not made from this body, add `--any-mesh --body MESH_NAME` to skip the topology and mount checks.

## Four-layer specification

| Layer | Rules |
|---|---|
| Skeleton | 32 bones. All except root use the names and hierarchy of the [VRM 1.0 humanoid bones](https://github.com/vrm-c/vrm-specification/blob/master/specification/VRMC_vrm-1.0/humanoid.md), including all 15 required ones. The rest pose is a [T-pose](https://github.com/vrm-c/vrm-specification/blob/master/specification/VRMC_vrm-1.0/tpose.md) with thumbs pointing 45° forward |
| Base mesh | 2858 vertices and 2856 quads, closed and symmetric. Edge flow, weights and UVs do not change with the parameters and are locked by a topology digest. Includes a material area for light gray basewear |
| Body parameters | Height, head ratio, shoulder width, hip width, leg length, arm length, girth. Joints and surface move together |
| Outer parts | Hair, clothes, ears and tails are generated from a reference and placed on mounts. Facial features and expressions come from the [character plugins](PLUGINS.md) |

Body parameters are written into the mesh when it is generated. The file has no shape keys to drag. To change the shape, generate the body again and attach the outer parts again.

Hands are mittens with a thumb. The mitten is driven by the VRM middle finger bones (MiddleProximal, MiddleIntermediate). The other finger bones are optional in VRM and are not provided by this body.

## Mounts

Mounts are empties that follow a bone, named `MOUNT_` plus the mount name, with local Z pointing out of the surface. They are tied to fixed mesh points, so they stay on the surface for any body shape.

| Mount | Follows bone | Use |
|---|---|---|
| hair, face | head | Hair, hats, glasses |
| leftEar, rightEar | head | Side ears, such as airplane ears or elf ears |
| leftTopEar, rightTopEar | head | Animal ears on top of the head, horns |
| back | chest | Wings, backpacks |
| waist, tail | hips | Belts, tails |
| leftGrip, rightGrip | leftHand, rightHand | Held items |

## Automatic acceptance

There are 12 checks: a single body and skeleton, all bones present, hierarchy, skeleton symmetry, rest pose, proportions, mesh, topology, UVs, weights, mounts and deformation in poses. The last one actually sets eight poses (arms down, arms raised, reach forward, bent elbows, squat, bend at the waist, turned head, fist) and measures edge stretch, collapsed faces, volume and intersections.

The deformation thresholds come from measurements of this body and are meant to find obvious faults. They are not a rating of artistic quality. Raising the arms is limited to about 45°, because the chibi head is large and higher arms would touch it.

## Acceptance record

| Case | Result |
|---|---|
| Default shape | All 12 checks passed |
| Both extremes of six parameters at once, all except height | All 64 combinations passed. The lower limit of leg length used to be 0.36, where a squat with 2 heads tall and a stout body stretched too much, so it was tightened to 0.38 |
| Deliberate damage | 12 kinds of damage were each found by the matching check, see [test_body.py](../tests/test_body.py) |
| GLB export | 32 joints, UVs, weights and mount nodes were exported. VRM files can now be [exported](EXPORT.md) too and were loaded with three-vrm |
| An earlier hand-made chibi character | About 2.0 heads tall, within the parameter range. Only a copy was read, and the digest of the original did not change |

### From zero compared with the standard body

The same new character, a "Shiba courier", used identical code for hair, ears, tail and clothes. Only the body differed. The version from zero used primitives, voxel remeshing and automatic weights.

| Item | With the standard body | From zero |
|---|---|---|
| Code to write for the body | About 450 characters | About 4700 characters |
| First acceptance | Passed | 2 checks failed: asymmetry and faulty weights |
| Rework | None | Passed after 1 round |
| Vertices | 2858 | 10144 |
| Edge stretch in a squat (99th percentile) | 1.63 times | 1.35 times |
| Newly intersecting faces in a squat | 2.9% | 0.6% |
| Topology, UVs and weights usable for the next character | Yes | No, they have to be generated again |

The standard body wins on code size, rework and reuse. **It does not win on deformation in motion.** The mesh from zero is about 3.5 times as dense and bends more smoothly. Only bending at the waist stretched it more, out of eight poses. The two densities differ, so the shares of intersecting faces are not strictly comparable.

Limits of this comparison:

- One character, made once, by the same AI.
- The version from zero already knew the standard joint positions and acceptance rules, which helped it.
- There is no reliable record of how long the writing took. The scripts all ran within seconds, with little difference.
- The one-time cost of developing the standard body is not included.

## Known limits

- The head is a smooth shape without eye sockets or a mouth. Eyes, brows, mouth and expressions come from the [expression plugin](PLUGINS.md#expression-plugin).
- Edge flow around knees, hips and finger joints is sparse. Improving deformation there is the focus of the next version. Changing the edge flow changes the topology digest, so the version of the standard has to be raised as well.
- Creating a body and applying motions have [MCP tools](STARTER.md), as do [attaching parts and automatic acceptance](OUTER_PARTS.md).
