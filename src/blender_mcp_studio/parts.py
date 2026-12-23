"""Human part marks: body part, shape origin and form, on objects or mesh regions."""

import json
import time

from . import archive, snapshots
from .ledger import _stamp, _uid
from .library import transaction
from .taxonomy import Taxonomy

DIMENSIONS = ("part", "origin", "form")


def resolve(taxonomy, dimension, text):
    """Accept an ID or any display name, but never guess between meanings."""
    if text in taxonomy.terms and taxonomy.terms[text].dimension == dimension:
        return text
    found = taxonomy.lookup(text, dimension=dimension)
    if len(found) != 1:
        known = ", ".join(
            t.en for t in taxonomy.terms.values() if t.dimension == dimension
        )
        raise ValueError(f"Unknown or ambiguous {dimension}: {text!r}. Known: {known}")
    return found[0].id


def _regions(report, subject, materials):
    geometry = report.get("geometry")
    if not geometry or geometry["objectId"] != subject:
        raise ValueError("Region marks need a geometry snapshot of this object")
    available = geometry["source"].get("regions")
    if available is None:
        raise ValueError("Snapshot predates region capture. Capture geometry again.")
    result = []
    for name in dict.fromkeys(materials):
        rows = [r for r in available if r["material"] == name and r["faces"]]
        if not rows:
            raise ValueError(f"No faces use material {name!r} on this object")
        result.extend(dict(slot=r["slot"], material=name) for r in rows)
    return result


def mark(
    db,
    subject,
    *,
    snapshot=None,
    run=None,
    part,
    origins=(),
    forms=(),
    materials=(),
    author,
    reason,
    taxonomy=None,
):
    """Record a human statement about one observed component. Names never select it."""
    if (snapshot is None) == (run is None):
        raise ValueError("Select exactly one snapshot or analysis")
    if not all(isinstance(v, str) and v.strip() for v in (author, reason)):
        raise ValueError("Author and reason required")
    taxonomy = taxonomy or Taxonomy()
    terms = [resolve(taxonomy, "part", part)]
    terms += [resolve(taxonomy, "origin", v) for v in origins]
    terms += [resolve(taxonomy, "form", v) for v in forms]
    terms = list(dict.fromkeys(terms))
    regions = []
    if snapshot is not None:
        report = snapshots.report(db, snapshot)["report"]
        node = report.get("graph", {}).get("nodes", {}).get(subject)
        if not node or node["kind"] != "OBJECT":
            raise ValueError("Unknown scene object")
        if materials:
            regions = _regions(report, subject, materials)
    else:
        if materials:
            raise ValueError("Mark the GLB primitive itself instead of a material")
        item = archive.report(db, run)
        graph = item.get("report", {}).get("facts", {}).get("graph", {})
        if not any(
            c["id"] == subject and c["kind"] in ("node", "primitive")
            for c in graph.get("components", ())
        ):
            raise ValueError("Unknown GLB node or primitive")
    uid = _uid()
    with transaction(db):
        db.execute(
            """INSERT INTO part_marks
            (id,snapshot,run,subject,terms,regions,author,reason,created)
            VALUES(?,?,?,?,?,?,?,?,?)""",
            (
                uid,
                snapshot,
                run,
                subject,
                json.dumps(terms),
                json.dumps(regions, ensure_ascii=False),
                author,
                reason,
                _stamp(time.time()),
            ),
        )
    return get(db, uid)


def _row(row):
    return dict(row, terms=json.loads(row["terms"]), regions=json.loads(row["regions"]))


def get(db, uid):
    row = db.execute("SELECT * FROM part_marks WHERE id=?", (uid,)).fetchone()
    if not row:
        raise ValueError("Unknown mark")
    return _row(row)


def history(db):
    return [_row(r) for r in db.execute("SELECT * FROM part_marks ORDER BY rowid")]


def revoke(db, uid, author, reason):
    if not all(isinstance(v, str) and v.strip() for v in (author, reason)):
        raise ValueError("Author and reason required")
    with transaction(db):
        if get(db, uid)["revoked"]:
            raise ValueError("Mark already revoked")
        db.execute(
            "UPDATE part_marks SET revoked=?,revoked_by=?,revoke_reason=? WHERE id=?",
            (_stamp(time.time()), author, reason, uid),
        )
    return get(db, uid)
