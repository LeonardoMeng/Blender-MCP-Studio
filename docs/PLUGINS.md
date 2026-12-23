# Character plugins

Python 0.3.0a31, accepted locally on macOS with Blender 5.3.1. A character consists of a **base plus plugins**. The base is the body from [choose_body](STARTER.md), with only a skeleton and body motions. Expressions and other capabilities are installed one by one as the purpose requires, and there are no preset tiers.

A plugin here is a capability installed on a character, not an add-on for Blender.

| Tool | Arguments | Result |
|---|---|---|
| list_character_plugins | character (optional) | All plugins, when to install each and when not to. With a character it also lists what is installed, broken and still installable |
| install_character_plugin | character, plugin, save_as, options | Installs the plugin and its dependencies, and saves a new character file after the checks pass |

Users usually say just one sentence. The client compares the purpose with useWhen and skipWhen, infers what is needed, installs it directly and tells the user in one sentence what was installed and why. For example, "a cat-ear girl who greets people" needs expression, "a group of guards in helmets" does not.

## Overview

| Plugin | Capability | Status | Bodies |
|---|---|---|---|
| expression | Blinking, smiling, angry, sad, surprised | Available | Chibi |
| outfit | Tops, bottoms, socks and shoes that bend with the body | Available | Chibi |
| fingers | Five separately moving fingers | Planned | Chibi. The male and female bodies already have finger bones |
| lipSync | Lip shapes | Planned, depends on expression | Chibi |
| sway | Swinging hair, tails and skirts | Available | All three, skirts only on chibi |

Planned plugins are listed but cannot be installed, and the tool asks the client to say so to the user.

## When a capability is missing

Every motion declares the capabilities it needs under needs in [starter.json](../src/blender_mcp_studio/starter.json). apply_motion reads the character file first. If a capability is missing, it writes nothing and returns the plugin to install:

```text
smile needs expression, which kitty does not have. Install it first:
install_character_plugin(character='kitty', plugin='expression', save_as=...), then use the new character.
```

If the body does not support the plugin, it returns the reason and asks to leave out the motion. The judgment is based on the shape keys that really exist in the file rather than on an install mark alone, so a face deleted by accident in Blender is noticed too.

## Expression plugin

The head of the chibi body is smooth. The plugin makes a face mesh that lies on the head surface, with eyes, brows and a mouth, and does not change the mesh or weights of the body.

- Shape keys use the names of [VRM 1.0 expressions](https://github.com/vrm-c/vrm-specification/blob/master/specification/VRMC_vrm-1.0/expressions.md): blink, blinkLeft, blinkRight, happy, angry, sad, surprised.
- Options are eyeColor, lineColor and mouthColor, written like `#3f6fa8`. blushColor adds blush to both cheeks and is none by default. Installing again replaces the face and keeps the face motions that are playing.
- apply_motion gains blink, smile, angry, sad and surprised. Body and face motions are independent and can play together, so `["wave", "smile"]` waves with a smile.
- The preview of check_character gains a row of face close-ups: neutral, eyes closed, smiling, angry, sad and surprised.

### Male and female bodies

The male and female bodies of the CC0 pack were inspected: they have eyes, brows and a mouth, with edge flow around eyelids and lips, but no shape keys and no face bones. Expressions would need deformations made for each of the two meshes, which is modeling work. This version marks them as unsupported and gives the reason on installation.

### Install checks

| Check | Content |
|---|---|
| installed | The face mesh and all expression shape keys are present |
| effect | Every expression visibly changes the face, and closed eyes are really shut |
| sides | A wink does not affect the other eye |
| surface | Neutral, half and full expressions stay on the head surface |
| follow | The face follows the head |

If installation fails a check, no file is written. check_character runs the same checks again for installed plugins.

## Outfit plugin

Garments are made by offsetting the body surface outwards and use the weights of the body, so sleeves bend with the arms and shoes follow the feet. The skirt hangs from the waist, and part of the hem follows the thighs. The body mesh is not changed, and installing again replaces the whole outfit.

| Option | Choices | Default |
|---|---|---|
| top, topColor | long, short, sleeveless, none | long |
| bottom, bottomColor | skirt, shorts, pants, none | shorts |
| socks, socksColor | ankle, knee, none | ankle |
| shoes, shoesColor | shoes, none | shoes |

Installation and check_character both check that all garments are present and bound to the skeleton, that skin does not visibly poke through at rest and with arms down, bent elbows, a squat and a bend at the waist, that no garment stays behind, and that shoes are not below the floor.

Limits:
- There is one style of each kind, without hoods, prints or pockets. Add small items with attach_parts.
- Skirts have no cloth simulation, and legs passing through the hem are not checked. For motions with high legs, look at preview_motion.
- Intersections in motions are checked only for body and parts, not between garments.
- The male and female bodies have different meshes and are not supported yet.

## Sway plugin

Once installed, long hair, tails and skirts swing in every body motion. The swing is computed in advance and written into the motion, so playback needs no physics and a GLB export takes it along.

| Area | Bones |
|---|---|
| Cap, bangs, and side and back hair that does not clearly pass the chin | None, follows the head |
| Side hair | 1 chain per side with 2 to 4 segments |
| Back hair | 3 parallel chains with 2 to 4 segments each |
| Ponytail, twin tails | 3 to 6 segments each |
| Animal tail (a part on the tail mount) | 1 chain with 3 to 6 segments |
| Skirt | 16 chains with 2 segments each |
| Parts named in extra, such as braids and ribbons | 1 chain each with 2 to 6 segments |

| Option | Choices | Default |
|---|---|---|
| amount | little, normal, much | normal |
| tail | none, gentle, wag | gentle |
| extra | Names of other parts that should swing, separated by commas | none |

- Later calls to make_hair, attach_parts, apply_motion or a change of clothes update bones and swing automatically, without installing again.
- sway in the result lists what swings and what stays rigid, with the reason.
- Swinging avoids the body and arms. Parts that are too short or too round get no bones.

### How the number of segments was chosen

Different counts were compared on the chibi walk and wave, taking the smallest one beyond which nothing improved:

| Area | Compared | Conclusion |
|---|---|---|
| Back hair | 3, 5 and 7 chains | No difference in intersections or bending, so 3 |
| Ponytail | One segment per 0.2, 0.28 and 0.45 head heights | Denser was not smoother and brushed the arms more easily, so about 0.4 |
| Skirt | 8 and 16 chains, 2 and 3 segments | Average share of the skirt that legs pass through when walking: 1.6% rigid, 2.2% with 8 chains, 0.5% with 16 chains of 2 segments. 0.3% after adjusting distance and bending |

### Limits

- Motions you add yourself in Blender have no swing. Installing the plugin again adds it.
- Intersections between hair, tails and clothes are not checked.
- Walking is on the spot, so there is no headwind.
- With a leg at its highest, the knee may briefly push through the skirt.

## Adding a plugin

1. Register capability, dependencies, supported bodies (with a reason where unsupported), useWhen, skipWhen and checks in [plugins.json](../src/blender_mcp_studio/plugins.json).
2. Register the generated data, the names to verify and the judging function in [plugins.py](../src/blender_mcp_studio/plugins.py).
3. Register the module in [_blender_plugins.py](../src/blender_mcp_studio/_blender_plugins.py), with the three functions install, works and measure.
4. State under needs in starter.json which motions require it, and open it in the plugin argument of install_character_plugin.

The manifest can only refer to registered code and cannot name commands or scripts. Dependencies are installed first automatically, and circular ones are refused.

## Acceptance record

| Case | Result |
|---|---|
| Cat-ear girl who greets people | A standard MCP client over stdio chose a body, installed the expression plugin, attached ears and tail, applied wave with smile, checked and requested a save. The check passed |
| Missing capability | Asking for a smile without the plugin returned the plugin to install and wrote no file |
| Male and female bodies | Installing expressions and asking for a smile were both refused with the reason |
| Extreme body shapes | 2 heads tall and stout, and 3.5 heads tall and slim, both passed the install checks |
| Damage | Deleted shape keys, a deleted face and a smile pressed into the head were each found by the matching check. A character with missing shape keys recovered after installing again |
| Playing together | A separate script read every frame: arm and expression change at the same time, the loop closes, and the face does not slide on the head. After switching to walk, the smile stayed |
| GLB export | Contains 7 morph targets and two animations, for body and face |
| Sway | On all three bodies with walk and wave, long hair, twin tails, ponytail, cat tail, fox tail, braids and skirt swing and loop cleanly. Removed bindings and removed swing were found and recovered after installing again. The GLB has all sway bones and animations |
| Outfit | Three outfits each on two extreme body shapes passed. A deleted top, a removed binding and a top pressed into the body were all found |

See [test_plugins.py](../tests/test_plugins.py), [test_outfit.py](../tests/test_outfit.py) and [test_sway.py](../tests/test_sway.py).

## Known limits

- There is only one flat cartoon style, without eye sockets or a modeled mouth.
- The eyes always look straight ahead, and the eye bones are not connected to the face yet.
- Face motions hold one expression and blink, without transitions between expressions.
- Hair, glasses and other parts covering the face are not checked, so look at the preview.
- Whether a model infers plugins by itself in real Codex conversations has not been tested. A fresh Claude Code conversation did so once, see the [one-sentence test](ONE_SENTENCE_TEST.md).
