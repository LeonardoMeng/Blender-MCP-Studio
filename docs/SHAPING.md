# Free shapes

`shape_character` lets the AI client make the visible form of a character with a Python script. The skeleton stays fixed, the look does not. It is the way to follow a picture. For quick and plain characters the ready parts take less work: [plugins](PLUGINS.md), [hair](HAIR.md) and [outer parts](OUTER_PARTS.md).

## What is fixed and what is free

| Fixed by Studio | Free |
|---|---|
| Joints, bone names and proportions of the skeleton | Every mesh: head, face, hands, hair, clothes, shoes, accessories |
| How parts follow the body: a mount, bones, or hanging from the hips | Number of parts, outlines, folds, thickness |
| At most four bones per point, no loose points | Colors, gradients and painted textures |
| Motions, sway, checks, preview and export | What a part is and how it is split |

`choose_body` with `visible` false gives the skeleton with an unseen guide body. The guide keeps motions and the checks working. Shoes and feet made by the script touch the floor in its place. It is not drawn and not exported. With `visible` true the plain body shows and free shapes can be added to it.

## A typical run

1. `plan_character` for the parts, which [you confirm](PLANNING.md) unless you leave it to the client.
2. `choose_body` with the proportions of the picture.
3. `shaping_guide`, which explains the script commands to the client. The text is in [shaping_guide.md](../src/blender_mcp_studio/shaping_guide.md).
4. `shape_character` several times: measure the picture, then head, hair, clothes and details. Each result shows the picture, the model at the same scale and their difference.
5. The sway plugin, `apply_motion`, `check_character`, `preview_motion` and `export_character`, as for every character.

`compare_character` shows the comparison again without a change, or one place enlarged.

Shapes are made in the pose of the picture, with hanging arms, and stored in the T pose. Outlines are a modifier in Blender and become faces in exported files. Hanging cloth such as skirt, petticoat and apron shares one set of swinging bones, and so do all locks of one hair zone.

## How differences are found

`match` and `color` are means over a whole view. They hardly change when a lock of hair hides an eye, so they are not enough to correct a character. Every comparison therefore also returns `differences`, at most eight, worst first:

| Kind | Meaning |
|---|---|
| color | A connected area with another color, such as hair in front of the face |
| missing, extra | An area that only the picture or only the model has |
| plainer, busier, drawing | Color and outline fit, but folds, lines or patterns do not |

Each one names the view, the place in pixels and the part in front. A second picture shows all of them enlarged, the reference above and the model below. Areas on the head count twice when they are ranked. The means are calculated as before and stay comparable with earlier results.

The search only points at places. It does not know whether a difference matters: a tail that lies in another place on purpose is listed too.

## Light, arms and wrists

- **Undersides stay as light as the paint.** Normals that point down are turned level, so a face does not go grey towards the chin. Exported files keep this. `shaded=True` turns it off for a part.
- **Arms hang as in the picture** in idle and walk of the chibi body, on average, unless a hand would then enter clothes or hair. Without a picture, arms are only lowered, to at least 50 degrees below the T pose. The bend of the elbows is halved.
- **Wrists of the chibi body bend by 10 degrees at most**, except in motions made for a held item. The short hand would leave a sleeve through its side.
- **Hands are checked against everything visible** by `apply_motion`, `preview_motion` and `check_character`: a hand that cuts through its sleeve, a skirt or hair is named with its frame.

## Scripts and safety

The client writes the scripts, so Studio treats them as untrusted:

- They run in a separate Blender in the background. The open scene is never touched.
- On macOS that process is locked with `sandbox-exec`: no network, no other programs, no reading in the folders of users, on other volumes or in temporary folders, and no writing outside its own temporary folder. It gets copies of the character and of the reference picture.
- A second Blender that never runs the script checks the result. Script texts and drivers are removed, linked files and unpacked images are refused, and a changed skeleton, base body or motion list stops the run.
- The result is a new file. A script that fails or runs for more than 3 minutes leaves nothing behind.

**Limits of this protection:** `sandbox-exec` comes with macOS but Apple calls it deprecated. Memory use is not limited. Files outside user folders, such as installed programs, can still be read, but there is no network to send them anywhere. Printed text and pictures go back to the client.

On Linux there is no such lock yet, so scripts are refused. Setting `STUDIO_UNLOCKED_SCRIPTS=1` runs them anyway, **with the full rights of your account**. Only do that in a machine or container that holds nothing of value.

## Not included

- Faces that are painted on a free head cannot blink or change expression. The expression plugin needs the visible base body.
- Scripts can copy the reference onto the model. Only use pictures you have the right to use.
- The checks measure joints, floor, gaps and collisions of the guide body. Of the free shapes only hands are measured against other parts. Look at `preview_motion` for the rest, such as legs in a skirt.
