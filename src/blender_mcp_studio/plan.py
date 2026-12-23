"""The part table of a character: what every part is, where it starts, how it moves, and who decided.

A client writes the table from a picture or a wish and talks to the user. Studio keeps it and does
not start a character before the table is settled. It only knows what the client reports: whether the
user really said so cannot be checked here. Only saving to the library needs the user in person.
"""

from datetime import datetime, timezone
import json
import re
from typing import Annotated, Literal
import uuid

from pydantic import BaseModel, ConfigDict, Field

from . import core, quadruped, save, starter

WAITING, SETTLED = "waiting", "settled"
Text = Annotated[str, Field(min_length=1, max_length=400)]
Name = Annotated[str, Field(pattern=r"^\w[\w \-]{0,39}$")]
Ears = Literal["shown", "none"]
Triangles = Annotated[int, Field(ge=0, le=100_000_000)]


class Part(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: Name = Field(description="Short name in the language of the user, one row for a pair")
    kind: Literal["body", "hair", "clothes", "accessory"] = Field(
        description="body: it grows on the character, such as animal ears, tail, wings, horns. accessory: worn, stuck on or held"
    )
    attach: Text = Field(description="Where it starts, such as 'sides of the head, at eye height' or 'back of the hips, under the skirt'")
    moves: Literal["rigid", "bends", "swings"] = Field(
        description="rigid: keeps its form and follows one bone. bends: with the joints, such as sleeves. swings: sways after the body, such as long hair"
    )
    sure: Literal["high", "medium", "low"] = Field(
        description="low when the picture allows another reading, views contradict each other, or nothing shows it"
    )
    why: Text = Field(description="What in the picture or in the words of the user speaks for this row")
    question: Text | None = Field(
        default=None, description="Needed when sure is low: one question with the other reading. This row is your suggestion"
    )


def plans_root():
    # Words of the user stay on this computer: Git already leaves out the folder of requests.
    return save.requests_root() / "plans"


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _write(item):
    folder = plans_root()
    folder.mkdir(parents=True, exist_ok=True)
    draft = folder / f".{item['id']}.{uuid.uuid4().hex}"
    draft.write_text(json.dumps(item, ensure_ascii=False, indent=2), encoding="utf-8")
    draft.replace(folder / f"{item['id']}.json")


def load(uid):
    if isinstance(uid, str) and re.fullmatch(r"[0-9a-f]{12}", uid):
        path = plans_root() / f"{uid}.json"
        if path.is_file():
            return json.loads(path.read_text(encoding="utf-8"))
    raise ValueError(f"No plan {uid}. Write one with plan_character")


def _rows(parts):
    rows = [p if isinstance(p, Part) else Part.model_validate(p) for p in parts]
    names = [r.name.lower() for r in rows]
    if not rows or len(rows) > 64 or len(set(names)) != len(names):
        raise ValueError("Give 1 to 64 parts with different names")
    for row in rows:
        if row.sure == "low" and not row.question:
            raise ValueError(f"{row.name}: a row you are not sure about needs a question")
    return [r.model_dump() for r in rows]


def _words(text):
    text = (text or "").strip()
    if not text:
        raise ValueError("Quote what the user said in user_words. Do not answer for them")
    return text[:2000]


def _same(row, old):
    return old is not None and all(row[k] == old[k] for k in ("name", "kind", "attach", "moves"))


def limit(item=None):
    """The most triangles the user wants, or None. A character may differ from the choice in studio-init."""
    own = item and item.get("triangles")
    return core.triangle_limit() if own is None else own or None


def plan_character(name, parts, human_ears, involvement="confirm", user_words=None, triangles=None, plan=None):
    """Write or change a part table. Rows that were settled before stay settled if they are the same."""
    rows, before = _rows(parts), load(plan) if plan else None
    if before and involvement == "confirm" and before["involvement"] == "ai" and not user_words:
        involvement = "ai"  # The user handed it over earlier and has not taken it back
    words = list(before["userWords"]) if before else []
    if involvement == "ai" and not (before and before["involvement"] == "ai"):
        words.append(dict(time=_now(), words=_words(user_words), about="leaves the decisions to the client"))
    elif user_words and user_words.strip():
        words.append(dict(time=_now(), words=_words(user_words), about="request"))
    old = {r["name"]: r for r in before["parts"]} if before else {}
    if before and before["involvement"] == "ai" and involvement == "confirm":
        old = {n: r | dict(by=None if r["by"] == "client" else r["by"]) for n, r in old.items()}
    for row in rows:
        kept = old.get(row["name"])
        row["by"] = kept["by"] if _same(row, kept) else "client" if involvement == "ai" else None
    gone = set(old) - {r["name"] for r in rows}
    ears = before and before["humanEars"] != human_ears
    open_ = any(r["by"] is None for r in rows) or gone or ears or (before and before["status"] == WAITING)
    item = dict(
        id=before["id"] if before else uuid.uuid4().hex[:12],
        name=name.strip()[:80] or "character",
        involvement=involvement,
        status=WAITING if involvement == "confirm" and (open_ or not before) else SETTLED,
        humanEars=human_ears,
        triangles=before["triangles"] if before and triangles is None else triangles,
        parts=rows,
        userWords=words,
        changed=_now(),
    )
    _write(item)
    return _shown(item)


def confirm_plan(plan, user_words, changed=None, removed=None, human_ears=None, triangles=None, rest_to_ai=False):
    """Record the answer of the user, with the rows they changed."""
    item, words = load(plan), _words(user_words)
    rows = {r["name"]: r for r in item["parts"]}
    unknown = [n for n in removed or [] if n not in rows]
    if unknown:
        raise ValueError(f"The plan has no part named {', '.join(unknown)}")
    for name in removed or []:
        rows.pop(name)
    for row in _rows(changed) if changed else []:
        if row["question"] and row["sure"] != "low":
            row["question"] = None
        rows[row["name"]] = row | dict(by="user")
    if not rows:
        raise ValueError("The plan needs at least one part")
    for row in rows.values():
        row["by"] = row.get("by") or ("client" if rest_to_ai else "accepted")
    item |= dict(parts=list(rows.values()), status=SETTLED, changed=_now())
    item["involvement"] = "ai" if rest_to_ai else item["involvement"]
    item["humanEars"] = human_ears or item["humanEars"]
    item["triangles"] = item["triangles"] if triangles is None else triangles
    item["userWords"].append(dict(time=_now(), words=words, about="answer to the plan"))
    _write(item)
    return _shown(item)


def _shown(item):
    """The table for the client, with what to do next."""
    most = limit(item)
    result = dict(
        plan=item["id"], status=item["status"], involvement=item["involvement"], parts=item["parts"],
        humanEars=item["humanEars"], triangleLimit=most,
    )  # fmt: skip
    if item["status"] == SETTLED:
        return result | dict(next="Build it like this, starting with choose_body and this plan. " + LATER)
    new = [r for r in item["parts"] if r["by"] is None]
    return result | dict(
        questions=[dict(part=r["name"], question=r["question"]) for r in new if r["question"]],
        next="Now show the user the whole table in their language: part, what it is, where it starts, how it "
        "moves, how sure you are and why, and whether human ears are seen. Put the questions first, each with "
        "your suggestion. Say that everything they do not mention stays as in the table, and that they can also "
        "leave it all to you. Then end your turn and wait. Pass their answer to confirm_plan. Until then "
        "nothing can be built",
    )


LATER = (
    "If a part has to become something else, start elsewhere or move differently, change the plan first with "
    "plan_character and its id. Remember every choice that you make on your own, for the final report"
)


# Which character belongs to which plan. One small file for each character, so that calls that run
# at the same time do not get in each other's way.


def _link(character):
    return plans_root() / "characters" / f"{character}.txt"


def of(character):
    """The plan of a character, or None for characters from before there were plans."""
    try:
        return load(_link(character).read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return None


def follow(character, item):
    path = _link(character)
    if item is None:
        path.unlink(missing_ok=True)  # Left over from a deleted character of the same name
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(item["id"], encoding="utf-8")


def _ready(item):
    if item["status"] != SETTLED:
        raise ValueError(
            f"The user has not confirmed plan {item['id']} yet, so nothing was built. Show them the table, wait "
            "for their answer and pass it to confirm_plan. If they leave the decisions to you, say so there"
        )
    return item


def start(plan, build, body, name, visible):
    """Run build for a settled plan and tie the new character to it."""
    if not plan:
        raise ValueError(
            "Write down the parts first with plan_character, then pass its plan here. By default the user "
            "confirms the table before anything is built"
        )
    item = _ready(load(plan))
    result = build()
    follow(name, item)
    note = _ears(item["humanEars"], body, visible)
    return result | dict(plan=item["id"], triangleLimit=limit(item)) | (dict(ears=note) if note else {})


def _ears(wanted, body, visible):
    if not visible:
        return "The body is unseen, so make human ears yourself" if wanted == "shown" else None
    if body in quadruped.KINDS:
        return None if wanted != "shown" else "An animal body has no human ears. The plan wants them, so make them"
    if body == "chibi":
        return "The chibi body has no human ears. The plan wants them, so make them" if wanted == "shown" else None
    if wanted == "none":
        return (
            "This body has human ears that cannot be removed, and the plan wants none. Cover them with hair and "
            "look at the result, or start again with visible false. Tell the user if they still show"
        )
    return None


def going_on(character, build, save_as):
    """Run build on a character whose plan is settled. What it makes belongs to the same plan."""
    starter._character(character, new=False)
    item = of(character)
    if item:
        _ready(item)
    result = build()
    if save_as:
        follow(save_as, item)
    return result


def shaped(character, build, save_as):
    """The same for free shapes, which report their triangles right away."""
    result = going_on(character, build, save_as)
    most = limit(of(character))
    if most and result.get("triangles", 0) > most:
        result["notes"] = [*result["notes"], over(result["triangles"], most)]
    return result | dict(triangleLimit=most) if "triangles" in result else result


def report(character, result):
    """Add what was agreed and what the client decided to a check or an export."""
    item = of(character)
    most, count = limit(item), result.get("triangles")
    result |= dict(triangleLimit=most)
    if most and count and count > most:
        result["warnings"] = [*result["warnings"], over(count, most)]
    if not item:
        return result
    # A row that was sure needs no mention. The others were a choice.
    chosen = [r for r in item["parts"] if r["by"] == "client" and r["sure"] != "high"]
    agreed = [{k: r[k] for k in ("name", "kind", "attach", "moves", "by")} for r in item["parts"]]
    tell = (
        "The user left the decisions to you. End with a list of the decisions you made on your own: those in "
        "decidedByClient, and those you made while building, such as parts left out, shortened or guessed. Give "
        "a reason for each and say that they can be changed"
        if item["involvement"] == "ai"
        else "Tell the user about everything that differs from the agreed parts, and about choices you made while "
        "building that the table does not hold"
    )
    decided = [{k: r[k] for k in ("name", "kind", "attach", "moves", "sure", "why")} | dict(other=r["question"]) for r in chosen]
    plan = dict(id=item["id"], involvement=item["involvement"], agreed=agreed, humanEars=item["humanEars"], tellUser=tell)
    return result | dict(plan=plan | (dict(decidedByClient=decided) if decided else {}))


def over(count, most):
    return (
        f"{count} triangles, and the user set a limit of {most}. Use fewer sides and steps in free shapes, fewer "
        "locks and layers in hair, and no outline on parts that nobody sees"
    )
