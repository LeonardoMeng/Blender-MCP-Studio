# Shaping a character with scripts

`shape_character` runs Python inside a separate Blender. `studio`, `np` (numpy), `math`, `bpy`, `Vector` and `Matrix` are ready. Fixed: skeleton, joints and motions. Free: everything that is seen.

Metres, Z up, floor at Z 0. The character faces -Y, its left is +X. Shapes are made in the pose of the picture, with the arms `arms` degrees below the T pose. Use the same `arms` in every call.

## Order of work

1. Look at the picture. List every part and where it starts, ends and hangs on: also small ones such as cuffs, bows, buttons, prints, stitching, hair highlights. Decide what each part is: something at the side of the head can be an ear, hair or jewellery. This is the table for `plan_character`, and building starts when it is settled.
2. `choose_body` with the plan, `visible` false and the proportions of the picture: headRatio = (floor - crown) / (chin - crown), legLength = (floor - crotch) / (floor - chin).
3. Measure instead of guessing: a script that only prints returns its text. Print outline runs every 20 to 40 pixels in each view, and colors. With `focus` the same call shows that place of the picture enlarged: look at face, prints and side view this way before you model them.
4. Build in a few scripts: head with face, hair, clothes, limbs, details. After each one read `differences` and look at the second picture: it shows the places that are most off, the reference above and the model below, with the same numbers. Every entry names the view, the place in pixels and the part in front. Correct them in the scripts, worst first, and compare again. New ones move up, so repeat until what is left is small or cannot be avoided, and tell the user what stays different. `match` and `color` are means: they hardly change when an eye is hidden or a frill looks wrong, so do not stop because of them.
5. Then sway (for hair, tails, hanging cloth), `apply_motion`, `check_character`, `preview_motion`, `export_character`.

## Places

- `studio.at(view, x, y)`: pixels to metres, (X, Z) for front and back, (Y, Z) for side. Works on lists.
- `studio.size(pixels)`: a length in metres. `studio.pixel(view, points)`: metres back to pixels.
- `studio.runs(view, y, color=None)`: [(first x, last x), ...] of the character, or of one color, in a row of pixels.
- `studio.color(view, x, y)`: color as '#rrggbb'. `studio.picture(view)`: all pixels, [row][column][rgb], 0 to 1.
- `studio.bone(name)`: start and end of a bone. `studio.mount(name)`: a place on the body. `studio.head`, `studio.height`: metres.

Bones: hips, spine, chest, neck, head, and with left or right: Shoulder, UpperArm, LowerArm, Hand, UpperLeg, LowerLeg, Foot, Toes, such as leftUpperArm. Mounts: hair, face, leftEar, leftTopEar, back, waist, tail, leftGrip, and the same for right.

Limbs have to run along their bones, or they bend in the wrong place. Head, hair, skirt and so on can have any size and form.

## Shapes

- `studio.grid(rows, wrap=False, caps=False, thick=0, flip=False)`: a surface through your own points, rows[i][j]. The freest one: heads, hair shells, dresses, collars. wrap closes each row to a ring, thick gives a single sheet two sides. If it looks inside out or its outline covers it, use flip.
- `studio.lathe([(z, rx, ry), ...], sides=72, wave=None, caps=True, smooth=True)`: rings, also (z, rx, ry, x, y). wave(angle, share) returns a factor for folds and frills.
- `studio.tube(path, width, thick=None, facing=None, sides=20, steps=48)`: locks of hair, limbs, ribbons, piping. width and thick are full sizes and may be lists along the path, 0 makes a tip. facing is where the flat side looks.
- `studio.frill(path, width, out, waves=20, depth=None, thick=0, closed=False)`: gathered cloth with a scalloped edge: ruffled headdress, lace, hem, cuff, collar. path is the seam, out the direction in which it stands off, one vector or one per path point. Paint it with `studio.folds(waves, color, line, edge=None)`, which draws the lines between the folds. Use it wherever the picture shows gathers: a tube with waves or a row of balls looks like a string of beads. A flat strip cannot be seen from its edge, so lean `out` the way the side view shows, such as up and back for a headdress. Two frills with different `out` make a full ruffle, a tube along the path the band.
- `studio.ball(center, radii, square=2)`: square 2.3 to 2.8 gives a boxier chibi head.
- `studio.cushion(outline, thick, origin, right, up)`: a drawn outline (u, v) with a rounded front and back: fins, bows, petals, aprons, badges.
- `studio.melt([shapes], cell, soft=4)`: one closed skin around shapes that overlap, with rounded seams, for bodies and limbs without visible joints. cell is the size of its faces in metres.
- `studio.skin(*bones)`: surface of the guide body with its weights, such as hands: `studio.skin('leftHand', 'leftThumbMetacarpal', 'leftThumbProximal', 'leftMiddleProximal', 'leftMiddleIntermediate')`.
- `studio.Shape(points, faces, uv=None)`: anything else. `studio.curve(points, steps, closed=False)`: a smooth way.

How fine: the goal is to come as close to the picture as possible, so spend points where they are seen. Raise sides, steps, `rows` and `columns` of a ball and `detail` of a cushion for large round parts and close-ups, model folds, frills and single locks instead of leaving them out, and give faces and prints canvases of 2048 or 4096. Only when a result shows a `triangleLimit`, which the user set, stay below it: save first on hidden and tiny parts.

Each has `.move(x, y, z)`, `.scale(x, y, z, about=)`, `.turn('x', degrees, about=)`, `.mirror()` (other side of the body) and `.bend(function)`, where the function gets and returns an array of points: curve an apron around a skirt, or push a face forward. `a + b` joins two shapes.

## Paint

A paint is a color, a run of colors from top to bottom `[(0, '#4c599e'), (1, '#6f94d7')]` along the shape, or a canvas:

    c = studio.canvas(box, view='front', size=1024, color='#feece4', behind=None)

With a view, box and all places are pixels of the reference, and the paint is projected from that side: what you paint at a pixel appears there. Faces that look away get `behind`, another canvas or its first color. Without a view, box is the range of your own units, laid over the shape: across the columns and down the rows of a grid.

- `c.area(points, color, smooth=False, edge=None, width=1, soft=0, alpha=1)`, `c.oval(x, y, rx, ry, color, turn=0)`, `c.line(points, width, color, taper=False, soft=0, alpha=1)`, `c.fill(color)`. A color can also be a run `[(y, color), ...]`, across with sideways=True.
- `c.picture(points=None, soft=0, alpha=1)` copies the reference itself, inside an outline. Good for prints and eyes that lie free. Do not copy where hair or a hand covers the part, paint there.

`studio.dye(shape, function)` paints by place in space instead: the function gets an array of points in metres and returns red, green and blue from 0 to 1 for each. The result is a shape with its paint: `studio.part('Coat', [studio.dye(skin, coat)], wear='body')`. `studio.mix(a, b, share)` blends two colors by one share per point, `studio.rgb('#4c599e')` turns a color into numbers.

    def coat(p):
        belly = np.clip((z0 - p[:, 2]) / soft, 0, 1)
        stripes = np.clip(8 * np.sin(p[:, 1] * 90) - 5, 0, 1) * (1 - belly)
        return studio.mix(studio.mix('#d08a4a', '#f6e6cf', belly), '#8a4f22', stripes)

Paint what makes a drawing: for eyes a white, iris run, pupil, two or more highlights, thick upper lashes, lid line and brow. For hair darker strands, a band of highlights and lighter tips. For cloth fold lines, hems and prints. Use blush with soft edges.

## Parts

    studio.part(name, shape, paint, on= | hair= | wear=, hang=False, outline=0, line='#262654', smooth=50)

shape can be a list of (shape, paint). A part with the same name is replaced, `studio.remove(name)` deletes one. Choose how it follows:

- `on='hair'` or another mount: rigid. Head, ears, headdress, bows and hats go on 'hair', tails on 'tail', wings on 'back'. Make a tail with stem, fin or tuft as one part, a list of shapes, because each part swings on its own. Plates and fins that stand over shoulder armor take wear=['leftShoulder'] and wear=['rightShoulder'], one part each, so that shoulderFollow in adjust of apply_motion turns them with the arm.
- `hair='cap' | 'bangs' | 'left' | 'right' | 'back' | 'tails'`: hair. Everything but cap and bangs swings if it is long. Left and right are the character's own and need a part each. All locks of one zone swing together, so make as many parts as you like.
- `wear='body'`: bends with the nearest parts of the body. Dresses, trunk. Name bones where neighbours must not pull: `wear=['leftUpperArm', 'leftLowerArm', 'leftHand', 'leftShoulder']` for a left sleeve, `wear=['leftLowerLeg', 'leftFoot', 'leftToes']` for a left shoe.
- `hang=True` with wear: cloth that falls from the hips, such as skirt, petticoat and apron. It swings together. A number instead sets the height where it starts.

outline draws a dark line around the part, in metres, about `studio.size(3)`. Use it on all parts if the picture has lines. Parts that nobody sees need none.

Undersides stay as light as the paint, because a drawing has its shade in the paint already. That keeps a face from turning grey towards the chin. `shaded=True` leaves a part to the light alone.

Things to know: close the head and the hair at the back, nothing is behind them. The neck has to reach into head and dress. Clothes, sleeves and legs need depth like the side view shows. The side view should show the face as in the picture: keep bangs and side locks as far back or as short as they are there. In most drawings bangs lie in front of the forehead and side locks start behind the eye, so model them in the side view too, not only from the front. Let hair stand clear of the shoulders so that arms can move. A sleeve ends before the hand, with an opening a little wider than the wrist: a cuff that covers the hand cuts through it when the arm bends.

## Animals on four paws

The rest pose is standing, facing -Y, and Y 0 is midway between front and hind paws. `arms` has no meaning. The side view matters most: middle is the point midway between the front and hind paws there, crown the top of the skull without ears, chin the lower edge of the head.

1. Read the proportions from the side view (shares of floor - crown), then `choose_body` cat or dog with `visible` false. Call `compare_character` with the picture before any script: blue is the unseen body, red its bones. Correct the parameters until leg joints, back, head and tail lie inside the drawing. This decides how well the motions look.
2. Trunk, neck, legs, paws and tail are one continuous skin, not separate tubes. Make each from tubes and balls that overlap well, then `studio.melt([shapes], cell, soft=4)` gives one closed surface with rounded seams. cell is the size of its faces: height / 120 for a fine skin. `studio.part('Body', skin, paint, wear='body')` binds it to the nearest bones. Give large tubes 40 or more sides, or their flat facets show in the light. A tube ends flat, so put a ball of its size at shoulder, thigh, rump and tip. Lay the shapes along the bones, `studio.bone('leftLowerLeg')`, and keep a gap between left and right legs and between legs and belly, or they melt together.
3. Paint it with a canvas of the side view, with `behind` for a plain color, or point by point: `studio.dye(shape, function)`, see Paint. It has no seams, so use it for coats: a light belly and muzzle, stripes, spots, socks, a dark back.
4. The head is a part of its own `on='hair'`, reaching into the neck, with muzzle, nose, mouth line and eyes. The neck of the skin has to reach well into the head. Ears go `on='leftTopEar'` and `on='rightTopEar'`: they have bones that twitch. A separate tail uses `wear=['tail1', ..., 'tail7']`. A collar uses `wear='body'` or `on='neck'`.
5. Fluffy fur: many small pointed tubes or cushions along chest, cheeks and tail, laid in the direction of the hair, melted in or standing off. A silhouette with tufts looks more like fur than a painted pattern.

Bones: hips, spine, chest, neck, head, tail1 to tail7, and with left or right: Ear, Shoulder, UpperArm, LowerArm, Hand, Fingers (front leg from shoulder blade to toes), UpperLeg, LowerLeg, Foot, Toes (hind leg, where Foot runs from hock to paw). Mounts: hair, face, mouth, leftEar, leftTopEar, neck, back, tail. Zones of `hair=` and `hang=` do not work here.

## Example

    # reference with a front view, arms 45
    S = studio.size
    x = lambda v: studio.at('front', v, 0)[0]
    z = lambda v: studio.at('front', 0, v)[1]
    face = studio.canvas((180, 200, 480, 500), 'front', 1024, '#feece4')
    for m in (1, -1):
        e = lambda px, py: (330 + m * px, py)
        face.oval(*e(65, 390), 30, 40, [(350, '#2f4a8f'), (430, '#7fb4e6')], edge='#2a2f5c', width=3)
        face.oval(*e(65, 395), 11, 17, '#1f2f66').oval(*e(55, 372), 8, 11, '#ffffff')
        face.line([e(28, 372), e(62, 344), e(104, 368), e(112, 360)], [3, 10, 8, 2], '#1d1d38')
        face.oval(*e(100, 440), 22, 10, '#f7b9b4', soft=16, alpha=.6)
    studio.part('Head', studio.ball((0, 0, z(330)), (S(150), S(140), S(158)), square=2.4), face, on='hair', outline=S(3))
    studio.part('Skirt', studio.lathe([(z(560), S(50), S(45)), (z(640), S(90), S(80)), (z(720), S(130), S(115))],
                wave=lambda a, t: 1 + .04 * t * math.cos(14 * a)), [(0, '#333866'), (1, '#2b2f58')], wear='body', hang=True, outline=S(3))
    a, b = studio.bone('leftUpperArm'); b, c = studio.bone('leftLowerArm')
    sleeve = studio.tube([a, b, c], [S(48), S(56), S(70)])
    studio.part('Sleeve L', sleeve, '#333866', wear=['leftShoulder', 'leftUpperArm', 'leftLowerArm'], outline=S(3))
    studio.part('Sleeve R', sleeve.mirror(), '#333866', wear=['rightShoulder', 'rightUpperArm', 'rightLowerArm'], outline=S(3))
    lock = studio.tube([(x(480), 0, z(250)), (x(505), -.02, z(450)), (x(490), 0, z(640))], [S(30), S(60), 0], S(35), facing=(1, 0, 0))
    studio.part('Hair L', lock, [(0, '#4c599e'), (1, '#6f94d7')], hair='left', outline=S(3))
