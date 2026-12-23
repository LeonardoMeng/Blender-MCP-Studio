# Agreeing on the parts first

Since 0.3.0a35. Before anything is built, the AI client splits the character into parts and writes them into a table. By default you confirm this table once. It applies to [free shapes](SHAPING.md) and to [ready parts](PLUGINS.md) alike.

A picture can be read in more than one way: a fin at the side of the head can be an ear, hair or an ornament. That decides where it hangs and whether it moves, and is cheap to correct before building and expensive afterwards.

## Two ways to take part

| | Confirm key steps (default) | Leave it to the AI |
|---|---|---|
| Part table | You look at it once, before building | Written down, but nobody asks you |
| Rows the AI is unsure of | Asked first, each with a suggestion | The AI takes its suggestion |
| Rows you do not mention | Count as accepted | |
| At the end | You look at the result and hear what differs from the table | You get a list of the decisions the AI made |
| Saving to the library | Only you, in a terminal | The same |

Say "you decide" or "do not stop to ask me" to choose the second way, at the start or as an answer to the table.

## The table

One row for each part, a pair of ears in one row:

- **what it is:** body (grows on the character, such as animal ears and tails), hair, clothes or accessory
- **where it starts**
- **how it moves:** rigid, bends with the joints, or swings
- **how sure the AI is, and why.** An unsure row needs a question that names the other reading

Separately it says whether **human ears** are seen, because animal ears usually replace them. The chibi body has none, so they only exist if they are made. The realistic male and female bodies have ears that cannot be removed. If the plan wants none there, `choose_body` says that hair has to cover them.

## How Studio takes care of it

- `plan_character` stores the table and `confirm_plan` your answer, with your words as the client quotes them.
- `choose_body` refuses to start without a settled plan, whichever AI client is used.
- Every file made from that character belongs to the same plan. If the client changes what a part is, where it starts or how it moves, or adds or drops a part, the plan is open again. Until you answer, the building tools refuse to go on. Unchanged rows stay confirmed.
- `check_character` and `export_character` return the agreed parts, and in the second way the unsure rows that the client decided. Decisions made while building are only known to the client, and it is told to add them.

Plans are kept in `requests/plans` of the [asset library](ASSET_LIBRARY.md). Git leaves that folder out, because plans hold your words. Characters from earlier versions have no plan and can be used as before.

## What this cannot do

**Studio cannot tell whether you really answered.** It only sees what the client reports. A client that ignores its instructions could confirm its own table or claim that you left the decisions to it. The quoted words can be read later in the plan file, but they are the client's account too. The step prevents misunderstandings, it is no protection against a dishonest client. Only `studio-save` asks you directly.

Studio also does not compare the finished shapes with the table. The client does that by looking at the pictures.

## Limit for triangles

Without a limit, characters are made as fine as the client can. You can set one:

```sh
.venv/bin/studio-init --triangles 50000
.venv/bin/studio-init --triangles none
```

This applies to all characters on this computer. For a single one, tell the client a number, which takes precedence, or say that this one has no limit. The client has to stay below it, and checks and exports warn when it does not. Studio does not reduce meshes by itself.

There is no built-in limit for triangles. These technical limits remain, so that a faulty script cannot block the computer: 3 minutes for one script, 4 to 5 minutes for each other step, 256 MB for a character file and 4096 pixels for a painted texture. A test character with 2,075,828 triangles stayed within them from shaping to export. Its check took about 2 minutes and its GLB has 67 MB.

## Tested in fresh conversations

2026-12-23, macOS, Blender 5.3.1. Claude Code without memory or source access, one run each. The answers of the user were written by the tester.

| Request | What happened |
|---|---|
| The whale girl sheet, no word about asking | Stopped after 31 seconds with a table of 17 parts. It asked whether the fins are ears or ornaments, whether the tail grows on the body, and which of two contradicting views counts for its side. Everything else was marked as sure or as a guess |
| The answer: ears, tail on the hips, front view counts, no bow at the back | Recorded as given, 2 rows changed, 1 removed. Built with free shapes and exported without another question. The report lists what was built as agreed and what differs from the picture |
| A chibi cat girl in one sentence | Stopped after 13 seconds, asked whether she should have a tail |
| The same with "you decide the details" | Did not ask. Built with ready parts and exported in 80 seconds. The report lists seven decisions, including one made while building: shorter twin tails, so that they do not hide the wave |

Not tested: Codex, a change of the plan in the middle of building by a real client, and a client that tries to get around the step. The tests in [test_plan.py](../tests/test_plan.py) cover the rules of Studio only.
