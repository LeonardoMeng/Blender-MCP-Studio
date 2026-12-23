# Making hair from a picture

Python 0.3.0a31, accepted locally on macOS with Blender 5.3.1. The AI does not have to name the hairstyle. It describes what it sees zone by zone, the tool generates the locks, and the result is compared with the reference picture.

| Tool | Arguments | Result |
|---|---|---|
| make_hair | character, hair, save_as, reference (optional) | Makes or changes hair, saves a new character file and returns a picture from five directions. With a reference it also returns the comparison |
| compare_hair | character, reference | Only compares and does not change the character. Hair made with attach_parts can be compared too |

## Zones

| Zone | Content |
|---|---|
| cap | Every character has it. It lies on the skull and hides the scalp. Includes fullness, hairline, how much of the face shows, parting and short tufts on top |
| bangs | Straight, swept to one side, or opening to both sides from a parting |
| left, right | Side hair from the cheek to behind the ear, falling in front of the shoulders. Without right it mirrors left |
| back | Back hair from behind the ears to the back of the head, falling behind the shoulders |
| tails | One ponytail or twin tails, with height, thickness, curve and hair tie |

Descriptions shared by the zones:

- **length**: where on the body the tips end, such as brow, chin, shoulder or waist, or a number of head heights below the crown.
- **locks**: how many, where fewer means thicker.
- **volume**: distance from the head, which decides the outline.
- **sharp, curl, flip, flare, messy, layers**: pointedness, curl, tips turned in or out, narrowing or spreading as a whole, messiness, number of layers.

Submit only the zones and fields to change. Everything else stays, and null deletes a zone. Motions and other parts are kept. Buns, braids and an ahoge are added with attach_parts, on top of the usual cap.

Zones that the picture does not show go into guessed. The tool reminds the client to tell the user that this part was guessed.

## Comparing with a reference

Each view gives the picture path, a box around the hair, the positions of crown and chin, the hair color and other colors. The tool separates the hair by color, aligns the images and compares them pixel by pixel:

- **match**: overlap, where 1 is identical.
- **redo**: zones that are clearly off, with the shares of too much and missing hair, worst first. Only these need to be redone.
- **outline, fringe**: left and right edge at each height and the lower edge of the bangs, in head heights.
- In the picture, gray is overlap, red is missing on the model and blue is too much on the model.

Below the chin, arms and clothes hide the hair and the pose differs from the picture, so only places free on both sides are compared. Animal ears, tails and headwear in the hair color have to be boxed out with ignore.

The views of a character sheet often contradict each other. There is no need to chase 1, and two or three rounds are usually enough.

## Checking for visible scalp

check_character looks outwards from all over the scalp and warns, with a position, when skin shows between locks. Behind the ears and at the neck it only counts gaps with hair on both sides, so short hair that shows the neck causes no false alarm. Small pieces such as bows do not count as a hairstyle.

## Hair and motions

- apply_motion now keeps the arms clear of hair and parts on the head. The upper arm opens by at most 32 degrees, and the elbow is straightened if it still touches.
- Above 40 degrees it warns that the gesture may become weaker or be hidden by hair, and that preview_motion should be checked.
- Changing the hair does not require applying motions again. That is only needed when a check says that an arm touches the hair.

## Hair and sway

Every lock is its own closed mesh and stores its middle line from root to tip in studio_strands. The [sway plugin](PLUGINS.md#sway-plugin) places bones along that line. Without it, hair is rigid and follows the head.

### Findings while building sway

The hair design was sufficient and needed no rework for sway. The middle lines could be used directly, and the cap hides the gaps that open while swinging. These points are recorded for the joint optimization later:

| Finding | Effect | Current handling |
|---|---|---|
| Side hair falls in front of the shoulders, right in the path of swinging arms | With rigid long side hair, 4% of the faces pass through the hand when walking. With sway it is below 1% and no longer reported | Solved by sway avoiding the arms |
| In a wave, the arm avoids the hair first and sway is computed afterwards | The hair could already give way, but the arm still opens as if the hair were rigid, so the wave is low | Unchanged. Later the arm could avoid only the parts that do not swing, which would also help with restricted waves |
| The rest pose has both arms stretched out | Hair and braids that reach arm height may touch the arms at rest | Unchanged. Swinging only guarantees that they do not come closer than at rest |
| A single ponytail lies against the back | On the male and female bodies, about 1% to 2% of the faces brush the back when walking, compared with 2% to 3% when rigid | Unchanged. Later the ponytail could sit further from the back |
| Parts were assumed to be rigid | Checks, preview and arm avoidance could not read positions after swinging | Changed to read positions after swinging |

## Acceptance record

2026-12-23, chibi body, about three rounds for each hairstyle:

| Reference | Source | Front | Side | Back |
|---|---|---|---|---|
| Neck-length bob | Character sheet drawn by the AI in the last retest | 0.83 | 0.85 | 0.96 |
| Twin tails | Flat-colored picture drawn by a program for this test | 0.72 | 0.76 | 0.83 |
| High ponytail with side parting | Same | 0.69 | 0.74 | 0.86 |
| Spiky short hair | Same | 0.73 | 0.78 | 0.84 |
| Long curls down to the hips | An existing character sheet with painted shading | 0.77 | 0.69 | 0.90 |

Visible scalp was below 0.5% for all five hairstyles, and all passed check_character with wave, idle and walk.

Two fresh Claude Code conversations without project memory or access to the source code were each given one picture:

| Reference | Front | Side | Back | Process |
|---|---|---|---|---|
| Long curls | 0.77 | 0.79 | 0.89 | Settled after three versions of the hair, and added an ahoge and curled tips on its own. To keep the wave visible, it also lengthened the arms and redid the character several times |
| High ponytail | 0.71 | 0.83 | 0.88 | Four versions of the hair, everything done in about a minute and a half |

The check also finds the skin showing at the side of the old character from the last retest, 1.6% of the area that should be covered.

Following feedback from the two conversations, the hair tie can now be left out, the box in the reference may be looser, and there is a warning about weaker gestures. No further fresh conversations were run after these three changes.

Limits: three of the five pictures were drawn by this project with simple lines and do not stand for every art style. Each case ran only once.

See [test_hair.py](../tests/test_hair.py).

## Status and open items

Since 2026-12-23 hair stays at the current version until later modules and the overall result are visible, and is then optimized together with them. The current version makes hairstyles from pictures, hides the scalp and works with motions. These problems are known and left for later:

| Open item | Current state | How to tell it has improved |
|---|---|---|
| Accuracy of the outline | Match of 69% to 83% in front, 69% to 85% at the side and 83% to 96% at the back | Retest the same five pictures, with all three directions higher |
| Spiky hair | Too round, without spikes bursting outwards | Retest the spiky short hair and see pointed corners in the outline |
| Hair color | One color for all hair, with no gradients, streaks or highlights | Color can change by zone or from root to tip |
| Left and right bangs | Share one set of parameters, so a side parting cannot be adjusted per side | Each side takes its own length and number of locks |
| Buns and braids | make_hair cannot make them, they need attach_parts | Described directly as a zone |
| Restricted wave | Very wide hair pushes the arm towards horizontal | Arms open by no more than 40 degrees with wide hairstyles |
| Face count | The hair of the twin-tail test character has 57,304 triangles, about 83% of the character. See [export](EXPORT.md#effect-on-earlier-modules) | Only matters with a [limit for triangles](PLANNING.md#limit-for-triangles): then the same look with fewer |
| Lying down and rolling | Long hair, ponytails and tails sink into the floor or pass through arms and head. See [game motions](GAME_MOTIONS.md#effect-on-earlier-modules) | Hair stays above the floor in death and roll |
| Test samples | Three of the five references are simple pictures drawn by a program | Retest with pictures in several real art styles |

## Known limits

- The hair of a character has one color, without gradients or highlights.
- Left and right bangs share one set of parameters, so the two sides of a side parting cannot be adjusted separately.
- A single ponytail can only sit at the center of the back and cannot be moved sideways.
- Very wide or very long hair pushes a wave towards horizontal.
- The realistic male and female bodies can be used, but very long hair enters the shoulders when the head turns. Neck-length back hair on the male body has 1% of its faces passing through the upper chest in a wave, so the automatic test uses chin length instead.
- match only looks at the outline. It does not judge the flow of the locks or beauty.
