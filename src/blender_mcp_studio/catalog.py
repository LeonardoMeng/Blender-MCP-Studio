"""Read-only search over stored analyses. Never scans, migrates or opens asset files."""

from contextlib import contextmanager
import json
from pathlib import Path, PurePath
import sqlite3

from .core import command, library_path
from .ledger import Scope
from .naming import Names, words
from .schema import APPLICATION_ID, MIGRATIONS
from .taxonomy import Taxonomy

MARK, NAME, DETAIL, ASSET = 3, 2, 1, 0
SOURCES = {MARK: "human_mark", NAME: "name", DETAIL: "detail_name", ASSET: "asset_name"}


@contextmanager
def reading(path=None):
    path = Path(path) if path is not None else library_path()
    if not path.is_file():
        raise ValueError(f"No local library yet. Add assets with {command('studio-scan')} first.")
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        if db.execute("PRAGMA application_id").fetchone()[0] != APPLICATION_ID:
            raise ValueError("Not a Studio library")
        if db.execute("PRAGMA user_version").fetchone()[0] != len(MIGRATIONS):
            raise ValueError(f"Library version differs. Run {command('studio-library')} to upgrade.")
        # One snapshot for every query of a request.
        db.execute("BEGIN")
        yield db
    finally:
        db.close()


def _label(taxonomy, uid):
    term = taxonomy.terms.get(uid)
    if not term:
        return dict(id=uid)
    return dict(id=uid, dimension=term.dimension, zh=term.zh, en=term.en)


class Scene:
    """All captures of identical file content. A live capture stands alone."""

    kind = "scene"

    def __init__(self, db, row):
        self.row = row
        self.db = db
        self.id = "scene:" + row["id"]
        self.file = PurePath(row["source_path"]).name if row["source_path"] else None
        stem = PurePath(row["source_path"]).stem if row["source_path"] else ""
        self.name = " / ".join(dict.fromkeys(v for v in (stem, row["scene"]) if v))
        self.siblings = [row["id"]]
        self.outdated = []
        if row["source_path"]:
            same = db.execute(
                "SELECT id,source_sha256 FROM scene_snapshots WHERE source_path=? AND scene IS ? ORDER BY rowid",
                (row["source_path"], row["scene"]),
            ).fetchall()
            self.siblings = [
                r[0] for r in same if r["source_sha256"] == row["source_sha256"]
            ]
            self.outdated = [
                r[0] for r in same if r["source_sha256"] != row["source_sha256"]
            ]

    def marks(self, outdated=False):
        ids = self.outdated if outdated else self.siblings
        return _marks(self.db, "snapshot", ids)

    def components(self):
        graph = json.loads(
            self.db.execute(
                "SELECT json_extract(report,'$.graph') FROM scene_snapshots WHERE id=?",
                (self.row["id"],),
            ).fetchone()[0]
        )
        nodes = graph["nodes"]
        result = {
            uid: dict(
                id=uid,
                name=n["name"],
                type=n["objectType"],
                parent=None,
                children=[],
                data=None,
                materials=[],
            )
            for uid, n in nodes.items()
            if n["kind"] == "OBJECT"
        }
        for e in graph["edges"]:
            item = result.get(e["source"])
            if not item:
                continue
            target = nodes[e["target"]]
            if e["relation"] == "parent":
                item["parent"] = dict(id=e["target"], name=target["name"])
                if e.get("bone"):
                    item["parent"]["bone"] = e["bone"]
                if e["target"] in result:
                    result[e["target"]]["children"].append(
                        dict(id=item["id"], name=item["name"])
                    )
            elif e["relation"] == "data":
                item["data"] = target["name"]
            elif e["relation"] == "material":
                item["materials"].append(target["name"])
        return result

    def geometry(self, uid):
        for sid in reversed(self.siblings):
            row = self.db.execute(
                """SELECT json_extract(report,'$.geometry') FROM scene_snapshots
                WHERE id=? AND level='geometry'
                AND json_extract(report,'$.geometry.objectId')=?""",
                (sid, uid),
            ).fetchone()
            if row:
                g = json.loads(row[0])
                source = g["source"]
                return dict(
                    snapshot=sid,
                    space="object local, " + g["coordinates"],
                    metersPerUnit=g["metersPerUnit"],
                    **{k: source[k] for k in ("vertices", "faces", "triangles")},
                    bounds=source["localBounds"],
                    worldBounds=g["evaluated"]["worldBounds"],
                    regions=source.get("regions"),
                )
        return None

    def source(self):
        r = self.row
        return dict(
            file=self.file,
            scene=r["scene"],
            sha256=r["source_sha256"],
            capturedAt=r["captured"],
            route=r["route"],
        )


class Glb:
    """One analyzed content digest. Component IDs are derived from that digest."""

    kind = "glb"

    def __init__(self, db, row):
        self.db = db
        self.row = row
        self.id = "glb:" + row["id"]
        self.name = str(PurePath(row["relative_path"]).with_suffix(""))
        self._report = None

    def marks(self, outdated=False):
        runs = self.db.execute(
            (
                """SELECT id FROM analysis_history WHERE sha256<>? AND root_id=? AND relative_path=?"""
                if outdated
                else "SELECT id FROM analysis_history WHERE sha256=?"
            ),
            (
                (self.row["sha256"], self.row["root_id"], self.row["relative_path"])
                if outdated
                else (self.row["sha256"],)
            ),
        )
        return _marks(self.db, "run", [r[0] for r in runs])

    def fact(self, name):
        raw = self.db.execute(
            "SELECT json_extract(report,'$.facts.'||?) FROM analysis_results WHERE id=?",
            (name, self.row["result_id"]),
        ).fetchone()[0]
        return json.loads(raw) if raw else None

    def components(self):
        graph = self.fact("graph")
        items = {c["id"]: c for c in graph["components"]}
        result = {
            uid: dict(
                id=uid,
                name=c["name"] or "",
                type=c["kind"],
                locator=c["locator"],
                parent=None,
                children=[],
                data=None,
                materials=[],
            )
            for uid, c in items.items()
            if c["kind"] in ("node", "animation")
        }
        primitives, materials, self.meshes, self.parts = {}, {}, {}, {}
        for e in graph["links"]:
            a, b, rel = e["source"], e["target"], e["relation"]
            if rel == "parent_of":
                result[b]["parent"] = dict(id=a, name=result[a]["name"])
                result[a]["children"].append(dict(id=b, name=result[b]["name"]))
            elif rel == "uses_mesh":
                self.meshes[a] = b
                result[a]["data"] = items[b]["name"]
            elif rel == "has_primitive":
                primitives.setdefault(a, []).append(b)
            elif rel == "uses_material":
                materials[b if e["source_kind"] == "material" else a] = items[b]["name"]
        for node, mesh in self.meshes.items():
            self.parts[node] = [
                dict(id=p, material=materials.get(p)) for p in primitives.get(mesh, [])
            ]
            result[node]["materials"] = list(
                dict.fromkeys(p["material"] for p in self.parts[node] if p["material"])
            )
        return result

    def geometry(self, uid):
        facts = self.fact("geometry")
        if uid not in self.meshes or not facts or "meshes" not in facts:
            return None
        mesh = next(m for m in facts["meshes"] if m["id"] == self.meshes[uid])
        world = next((i for i in facts["instances"] if i["node"] == uid), {})
        measured = {p["id"]: p for p in mesh["parts"]}
        return dict(
            space="mesh local, " + facts["coordinates"],
            metersPerUnit=1.0,
            vertices=mesh["counts"]["vertices"],
            triangles=mesh["counts"]["triangles"],
            bounds=mesh["local_bounds"],
            worldBounds=world.get("world_bounds"),
            regions=[
                dict(
                    primitive=p["id"],
                    material=p["material"],
                    triangles=measured[p["id"]]["triangles"],
                    bounds=measured[p["id"]]["local_bounds"],
                )
                for p in self.parts[uid]
            ],
        )

    def source(self):
        r = self.row
        return dict(
            file=r["relative_path"],
            root=r["root_id"],
            sha256=r["sha256"],
            analyzedAt=r["ended_at"],
            quality=r["quality"],
            current=r["valid_until"] is None,
        )


def _marks(db, column, ids):
    rows = db.execute(
        f"""SELECT * FROM part_marks WHERE revoked IS NULL
        AND {column} IN (SELECT value FROM json_each(?)) ORDER BY rowid""",
        (json.dumps(ids),),
    )
    return [
        dict(r, terms=json.loads(r["terms"]), regions=json.loads(r["regions"]))
        for r in rows
    ]


GLB = """SELECT h.*,l.valid_until,a.scope FROM analysis_history h
    JOIN locations l ON l.id=h.location_id
    JOIN roots r ON r.id=h.root_id AND r.archived_at IS NULL
    JOIN root_authorizations a ON a.root_id=r.id AND a.revoked_at IS NULL
    WHERE h.result_id IS NOT NULL AND h.status IN ('completed','partial')"""
GRAPH = """ AND EXISTS(SELECT 1 FROM analysis_results x WHERE x.id=h.result_id
    AND json_type(x.report,'$.facts.graph')='object')"""
SCENE = """SELECT id,scene,source_path,source_sha256,route,captured,session
    FROM scene_snapshots WHERE json_type(report,'$.graph')='object'"""


def _permitted(row):
    return Scope(**json.loads(row["scope"])).includes(row["relative_path"])


def assets(db):
    """Latest observation of each file, one entry per distinct content."""
    seen, contents = set(), set()
    for row in db.execute(GLB + GRAPH + " ORDER BY h.started_at DESC,h.id"):
        place = (row["root_id"], row["relative_path"])
        if place in seen or not _permitted(row):
            continue
        seen.add(place)
        if row["sha256"] not in contents:
            contents.add(row["sha256"])
            yield Glb(db, row)
    seen = set()
    for row in db.execute(SCENE + " ORDER BY captured DESC,rowid DESC"):
        place = (row["source_path"] or row["session"], row["scene"])
        if place not in seen:
            seen.add(place)
            yield Scene(db, row)


def _open(db, uid):
    kind, _, key = uid.partition(":")
    if kind == "scene":
        row = db.execute(SCENE + " AND id=?", (key,)).fetchone()
        if row:
            return Scene(db, row)
    elif kind == "glb":
        row = db.execute(GLB + GRAPH + " AND h.id=?", (key,)).fetchone()
        if row and _permitted(row):
            return Glb(db, row)
    raise ValueError("Unknown or unauthorized asset ID. Use an ID from search_assets.")


def _subject(asset, mark, components):
    """A marked GLB primitive appears on every node that instances its mesh."""
    if mark["subject"] in components:
        return [mark["subject"]]
    return [
        node
        for node, parts in getattr(asset, "parts", {}).items()
        if any(p["id"] == mark["subject"] for p in parts)
    ]


def _attached(asset, components):
    result = {}
    for mark in asset.marks():
        for uid in _subject(asset, mark, components):
            result.setdefault(uid, []).append(mark)
    return result


def _partial(mark, uid):
    return bool(mark["regions"]) or mark["subject"] != uid


class Search:
    def __init__(self, query, taxonomy):
        self.names = Names(taxonomy)
        self.taxonomy = taxonomy
        self.concepts = self.names.concepts(query)
        self.cache = {}

    def _text(self, text):
        if text not in self.cache:
            split = words(text)
            self.cache[text] = (self.names.terms(text), set(split), "".join(split))
        return self.cache[text]

    def _named(self, concept, text):
        word, ids = concept
        terms, split, joined = self._text(text)
        if ids:
            return self.names.covers(ids, terms)
        return word in split or (
            (len(word) > 2 or not word.isascii()) and word in joined
        )

    def match(self, asset, component=None, marks=()):
        """Best evidence per concept, or None when any concept has none."""
        best = None
        views = [None] if component else []
        for mark in [*views, *marks]:
            texts = [(ASSET, asset.name)]
            terms = mark["terms"] if mark else []
            if mark is None or not _partial(mark, component["id"]):
                # Region marks describe a part, so the owner's own name must not leak in.
                texts.append((NAME, component["name"]))
                details = [component["data"], *component["materials"]]
                texts.extend((DETAIL, t) for t in details if t)
            rows = []
            for concept in self.concepts:
                levels = [n for n, t in texts if self._named(concept, t)]
                if concept[1] and self.names.covers(concept[1], terms):
                    levels.append(MARK)
                if not levels:
                    break
                rows.append((concept[0], max(levels)))
            else:
                own = [n for _, n in rows if n != ASSET]
                rank = (min(own, default=0), sum(own))
                if best is None or rank > best[0]:
                    best = rank, rows, mark
        return best


def _summary(taxonomy, mark):
    return dict(
        id=mark["id"],
        terms=[_label(taxonomy, t) for t in mark["terms"]],
        regions=[r["material"] for r in mark["regions"]],
        reason=mark["reason"],
    )


def _page(items, limit, offset):
    if type(limit) is not int or type(offset) is not int:
        raise ValueError("Expected integer paging")
    if not 1 <= limit <= 50 or offset < 0:
        raise ValueError("Expected limit 1 to 50 and a nonnegative offset")
    more = offset + limit
    return dict(
        total=len(items),
        items=items[offset:more],
        nextOffset=more if more < len(items) else None,
    )


def search(db, query="", *, asset=None, limit=20, offset=0, taxonomy=None):
    """Rank assets by their components, or page through one asset's components."""
    if not isinstance(query, str) or len(query) > 256:
        raise ValueError("Expected a query up to 256 characters")
    taxonomy = taxonomy or Taxonomy()
    find = Search(query, taxonomy)
    if query.strip() and not find.concepts:
        raise ValueError("Query has no searchable words")
    results = []
    for item in [_open(db, asset)] if asset else assets(db):
        components = item.components()
        attached = _attached(item, components)
        whole = find.concepts and all(find._named(c, item.name) for c in find.concepts)
        hits = []
        for uid, c in components.items():
            found = find.match(item, c, attached.get(uid, ()))
            if not found or (find.concepts and found[0][0] == 0):
                continue
            rank, rows, mark = found
            hit = dict(id=uid, name=c["name"], type=c["type"])
            if rows:
                hit["matched"] = [
                    dict(concept=t, evidence=SOURCES[level]) for t, level in rows
                ]
            if mark:
                hit["mark"] = _summary(taxonomy, mark)
            hits.append((rank, hit))
        hits.sort(key=lambda h: ([-n for n in h[0]], len(h[1]["name"]), h[1]["name"]))
        if find.concepts and not (hits or whole or asset):
            continue
        rank = max(hits[0][0] if hits else (0, 0), (NAME, NAME) if whole else (0, 0))
        row = dict(
            id=item.id,
            kind=item.kind,
            name=item.name,
            source=item.source(),
            componentCount=len(components),
        )
        outdated = len(item.marks(outdated=True))
        if outdated:
            row["outdatedMarks"] = outdated
        if asset:
            page = _page([h for _, h in hits], limit, offset)
            return dict(asset=row, concepts=_concepts(find), **page)
        if find.concepts:
            row.update(
                nameMatched=bool(whole),
                hitCount=len(hits),
                hits=[h for _, h in hits[:5]],
            )
        closest = len(hits[0][1]["name"]) if hits else 0
        results.append((rank, closest, row))
    # On equal evidence, "Sword" is a closer answer than "Idle_Sword".
    results.sort(key=lambda r: ([-n for n in r[0]], r[1]))
    return dict(
        concepts=_concepts(find), **_page([r for *_, r in results], limit, offset)
    )


def _concepts(find):
    return [
        dict(text=text, terms=[_label(find.taxonomy, t) for t in sorted(ids)])
        for text, ids in find.concepts
    ]


def _merged(boxes):
    if not boxes or any(b is None for b in boxes):
        return None
    low = [min(b["min"][i] for b in boxes) for i in range(3)]
    high = [max(b["max"][i] for b in boxes) for i in range(3)]
    return dict(min=low, max=high, size=[b - a for a, b in zip(low, high)])


def _pieces(boxes):
    """Join islands whose boxes touch, so each ear of a pair is measured on its own."""
    groups = []
    for box in boxes:
        near = [
            g
            for g in groups
            if all(
                g["min"][i] <= box["max"][i] and box["min"][i] <= g["max"][i]
                for i in range(3)
            )
        ]
        groups = [g for g in groups if g not in near] + [_merged([box, *near])]
    return sorted(groups, key=lambda g: g["min"])


def _ratio(box, owner):
    if not box or not owner:
        return None
    return [round(a / b, 4) if b else None for a, b in zip(box["size"], owner["size"])]


def _measured(mark, uid, geometry):
    """Size of the marked part relative to its owner, as a regeneration reference."""
    if not geometry:
        return None
    pieces = []
    if not _partial(mark, uid):
        bounds = geometry["bounds"]
    elif mark["regions"]:
        slots = {r["slot"] for r in mark["regions"]}
        rows = [r for r in geometry["regions"] or () if r["slot"] in slots]
        # Islands are sorted by size, so truncated ones only affect loose fragments.
        boxes = [i["bounds"] for r in rows for i in r["islands"]]
        bounds = _merged(boxes)
        pieces = _pieces(boxes)
    else:
        bounds = next(
            r["bounds"]
            for r in geometry["regions"]
            if r["primitive"] == mark["subject"]
        )
    owner = geometry["bounds"]
    return dict(
        space=geometry["space"],
        bounds=bounds,
        sizeRatioToObject=_ratio(bounds, owner),
        pieceCount=len(pieces),
        pieces=[dict(bounds=p, sizeRatioToObject=_ratio(p, owner)) for p in pieces[:8]],
    )


def component(db, asset, uid, *, taxonomy=None):
    """Everything stored about one component, with its marks and measured regions."""
    taxonomy = taxonomy or Taxonomy()
    item = _open(db, asset)
    components = item.components()
    if uid not in components:
        raise ValueError("Unknown component of this asset")
    data = components[uid]
    children = data.pop("children")
    names = Names(taxonomy)
    clues = {}
    for text in (data["name"], data["data"], *data["materials"]):
        for term in names.terms(text or ""):
            clues.setdefault(term, []).append(text)
    geometry = item.geometry(uid)
    marks = []
    for mark in _attached(item, components).get(uid, ()):
        marks.append(
            dict(
                _summary(taxonomy, mark),
                wholeComponent=not _partial(mark, uid),
                measured=_measured(mark, uid, geometry),
            )
        )
    if geometry and geometry["regions"]:
        geometry["regionCount"] = len(geometry["regions"])
        geometry["regions"] = [
            dict(r, islands=r["islands"][:8]) if "islands" in r else r
            for r in geometry["regions"][:32]
        ]
    return dict(
        asset=dict(id=item.id, kind=item.kind, name=item.name, source=item.source()),
        component=dict(data, childCount=len(children), children=children[:50]),
        marks=marks,
        nameClues=[
            dict(_label(taxonomy, t), foundIn=list(dict.fromkeys(texts)))
            for t, texts in sorted(clues.items())
        ],
        geometry=geometry,
        missing=[] if geometry else ["geometry_not_captured"],
        outdatedMarks=[
            _summary(taxonomy, m)
            for m in item.marks(outdated=True)
            if item.kind == "glb" or m["subject"] == uid
        ],
    )
