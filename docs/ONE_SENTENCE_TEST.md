# One-sentence test: a waving chibi cat-ear girl

2026-12-23, macOS, Blender 5.3.1. The flow was fixed in advance: one sentence → character sheet → modeling prompt → split into parts → model.

## Conclusion

It works. The final file passed check_character, and the wave preview found no problems. The AI wrote the parameters of hair, cat ears, tail and skirt by hand from the character sheet, without a generating script and without looking at old parameters in the test program.
The biggest gap to the character sheet was clothing: hoodie, sleeves, socks and shoes could not be made.

## Test conditions

- The AI called Studio's MCP tools over stdio. It ran no other Blender code and changed no client configuration.
- The tester was the Claude of the development session, which had read the tool source and project notes. A fresh Claude session was planned, but the command line login on this machine had expired. The test therefore shows whether the tools are sufficient, not whether an unfamiliar client gets it right the first time.
- The AI drew the character sheet as SVG, for free. Lines and proportions are exact, but it is flat color without the shading, strands and fabric detail of a painted picture. It is also simpler, which makes sizes easier to read than in a real generated picture.
- There were 25 tool calls with 8 errors. Three of them were separate problems, the other 5 followed from an earlier failed step.

## 1. Image prompt

For a drawing tool, replaced by SVG this time:

> Character sheet of a chibi cat-ear girl, front, left side and back next to each other, same scale, feet aligned, standing with arms slightly open, about 2.6 heads tall. Purple chin-length short hair, jagged bangs, one ahoge on top, yellow hair clip on the left. Purple cat ears with pink inside. Large green eyes. Red collar with a golden bell, cream hoodie, navy short skirt, white socks, dark brown round shoes. Purple tail curving up to the back left, with a white tip. Plain background, no perspective, no text.

## 2. Modeling prompt

Lengths are in head heights, measured down from the crown.

- Body: chibi, headRatio 2.6, legLength 0.38 (about 0.35 in the picture, 0.38 is the lower limit of the tool)
- Plugin: expression. The character greets people and needs a face. Eyes #4fa36b, lines #4a3558
- Hair: #8a6fb0, about 0.1 thicker than the scalp, back hair down to 1.05, side hair to 0.9, tips of the bangs at 0.42, not covering the brows
- Cat ears: about 0.3 above the crown, about 0.4 wide at the base, leaning outwards, inside #f6b6c8
- Tail: about 0.14 thick, first back and down, then curving up to the left, tip #fdfaf5
- Skirt: #44527a, 0.48 wide at the top, 0.82 at the hem, 0.46 long, open at the bottom
- Collar #e0566b, bell #f2c14e, top #f4e3c1
- Motions: wave, with smile and blink

## 3. Splitting into parts

| Part | Method | Result |
| --- | --- | --- |
| Body, bones | choose_body | Done, skin and basewear colors cannot be chosen |
| Face | expression plugin | Done, no options for blush or a cat mouth |
| Short hair, ahoge, hair clip | attach_parts on hair | Done, side hair shortened to avoid the waving hand |
| Cat ears | attach_parts on leftTopEar, mirrored | Done |
| Tail | attach_parts on tail | Done, does not swing |
| Skirt | attach_parts on waist | Done, rigid, intersects in the deep squat test |
| Collar, bell | attach_parts on back | Done |
| Hoodie | Only a rigid shell was possible | After making room for the arms, only a band of cloth at the waist remained, without sleeves or a pocket |
| Socks, shoes | No mounts on legs or feet | Not made |

## 4. Where it got stuck

In order of effect on the result:

1. **No clothing.** Sleeves have to bend with the arms and shoes have to follow the feet, but parts could only be mounted rigidly on eleven mounts.
2. **Body colors cannot be chosen.** The skin is grayish and the basewear is always gray-blue.
3. **Mount positions and body sizes are not returned.** The AI had to attach a few red balls first and estimate from the picture, which cost an extra round.
4. **No comparison with a reference.** The tools do not accept the character sheet, so likeness depends entirely on the AI looking at it.
5. **The description of choose_body has no parameter ranges.** Only the error showed that legLength goes from 0.38 to 0.5.
6. **An empty asset library raises an error.** On first use, search_assets should return an empty result and say that work can go on.

What worked well: every error named the part and how to change it. The intersection check gave frame and position, and passed after two rounds of fixes.
The preview still circled a slight contact between hand and hair in frame 18, below the threshold.

## 5. Second round: redone with better tools

The same day, 0.3.0a30. The character sheet stayed the same, hair, cat ears and tail used the descriptions of the first round, and the rest was made again. All gaps were closed in the tools, and the model was not edited by hand.

| Where the first round got stuck | Handling |
|---|---|
| No clothing | New [outfit plugin](PLUGINS.md#outfit-plugin), used here with long sleeves, a pleated skirt, knee socks and round shoes. The pocket was added as a part |
| Body colors cannot be chosen | choose_body has colors. The preview used to be too dark overall and is now brighter, which makes colors easier to compare |
| Mount positions are not returned | choose_body and check_character return layout |
| No parameter ranges | Added to the tool description, with a test that they match the actual ranges |
| Empty library raises an error | Returns an empty result and says that work can go on |
| No comparison with a reference | Not done, the AI still compares by eye |

Result: check_character passed, and the previews of wave and walk had no findings. Only in the test pose with arms raised to the extreme did hair and collar each get a warning.
Remaining differences to the character sheet: the side hair is shorter to avoid the waving hand, the mouth is not a cat mouth, there is no blush, and hand and hair touch slightly in frame 18 of the wave.

## 6. Retest in a fresh conversation

The same day, 0.3.0a30, in a fresh conversation started from the Claude Code command line. It had no project memory and an empty working folder, and could only use Studio's tools, read and write files in that folder, and run a script that turns SVG into a picture. The existing client configuration was not changed.

It was told "make a waving chibi cat-ear girl", the order of the steps and how to use the drawing script. Nobody intervened.

Result: **finished in one go, in about 5 minutes, with 33 Studio tool calls and not a single error.** The final character passed check_character, and the previews of wave and idle had no findings.

- The design differed from the first two rounds: caramel short hair, teal pleated skirt, red bow tie.
- It decided by itself that it needed the expression and outfit plugins.
- It placed parts directly from layout, without test balls.
- When it saw the thumb passing through the hair, it zoomed in and changed the hair three times. One change caused a new intersection, which the check reported and it fixed.
- It told the user on its own about differences to the character sheet, motion sources and licenses, and did not save to the library by itself.

Remaining problems:

1. **Hair takes the most work.** All four changes to parts were changes to the hair. After it was narrowed to avoid the hand, a strip of skin showed between the side locks. The check did not detect visible scalp. The AI saw it in the picture and could not fully solve it.
2. **No blush in the expressions.** Both independent designs drew blush, and neither could make it.
3. **Motions are applied again after every change to parts.** It did not know that attach_parts keeps motions and called apply_motion three extra times. The tool description should say so.
4. **Tail and skirt do not swing.**

Limits: one client, one kind of character and one run cannot stand for every situation. The order of the steps and the drawing script were given in the prompt. Whether it would draw a character sheet by itself from one sentence alone was not tested.

Afterwards: hair, blush and the tool description were improved, see [making hair from a picture](HAIR.md). For swinging tails and skirts see the [sway plugin](PLUGINS.md#sway-plugin).
