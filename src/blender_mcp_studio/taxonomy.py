"""Offline vocabulary snapshots and explicit version labels. No inference or I/O on assets."""

from dataclasses import dataclass
from importlib.resources import files
import json
import re
from types import MappingProxyType
import unicodedata


def _token(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-z][a-z0-9_.-]{0,63}", value):
        raise ValueError(f"Invalid vocabulary identifier: {value!r}")
    return value


def _key(text):
    if (
        not isinstance(text, str)
        or len(text) > 256
        or not text.strip()
        or any(unicodedata.category(c) in ("Cc", "Cs", "Cf") for c in text)
    ):
        raise ValueError("Expected nonempty vocabulary text, at most 256 characters")
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def _unique(pairs):
    obj = {}
    for name, value in pairs:
        if name in obj:
            raise ValueError(f"Duplicate JSON key: {name}")
        obj[name] = value
    return obj


@dataclass(frozen=True)
class Term:
    id: str
    version: str
    dimension: str
    zh: str
    en: str
    aliases: tuple[str, ...]
    parent: str | None


def _parse(raw):
    if not isinstance(raw, str) or len(raw) > 1_000_000:
        raise ValueError("Expected a JSON vocabulary up to 1,000,000 characters")
    try:
        pack = json.loads(raw, object_pairs_hook=_unique)
    except RecursionError as exc:
        raise ValueError("Vocabulary nested too deeply") from exc
    if not isinstance(pack, dict) or set(pack) != {"namespace", "version", "terms"}:
        raise ValueError("Expected namespace, version and terms")
    namespace = _token(pack["namespace"])
    version = pack["version"]
    if not isinstance(version, str) or not re.fullmatch(
        r"[0-9]{1,9}(?:\.[0-9]{1,9}){2}", version
    ):
        raise ValueError(f"Invalid version for {namespace}")
    rows = pack["terms"]
    if not isinstance(rows, list) or not 1 <= len(rows) <= 4096:
        raise ValueError("Expected 1 to 4096 terms")
    required = {"id", "dimension", "zh", "en"}
    for index, row in enumerate(rows):
        if not isinstance(row, dict) or not required <= row.keys() <= required | {
            "aliases",
            "parent",
        }:
            raise ValueError(f"Invalid fields at {namespace}.terms[{index}]")
        uid = namespace + ":" + _token(row["id"])
        parent = row.get("parent")
        if parent is not None and not isinstance(parent, str):
            raise ValueError(f"Invalid parent of {uid}")
        aliases = row.get("aliases", [])
        if not isinstance(aliases, list) or len(aliases) > 64:
            raise ValueError(f"Invalid aliases for {uid}")
        for text in (row["zh"], row["en"], *aliases):
            _key(text)
        yield Term(
            uid,
            version,
            _token(row["dimension"]),
            row["zh"],
            row["en"],
            tuple(aliases),
            parent,
        )


def _validate_tree(terms):
    checked = set()
    for uid in terms:
        path = {}
        while uid is not None and uid not in checked:
            if uid in path:
                raise ValueError("Parent cycle: " + " -> ".join([*path, uid]))
            path[uid] = None
            term = terms[uid]
            uid = term.parent
            if uid is not None and (
                uid not in terms or terms[uid].dimension != term.dimension
            ):
                raise ValueError(
                    f"Missing or cross-dimension parent: {term.id} -> {uid}"
                )
        checked.update(path)


class Taxonomy:
    """Each extension builds a new snapshot. Parents can reference earlier packs."""

    def __init__(self):
        builtin = (
            files(__package__).joinpath("vocabulary.json").read_text(encoding="utf-8")
        )
        self._build(builtin, {}, {})

    def _build(self, raw, terms, versions):
        batch = list(_parse(raw))
        ns = batch[0].id.split(":")[0]
        if ns in versions:
            raise ValueError(f"Namespace conflict: {ns} already at {versions[ns]}")
        versions[ns] = batch[0].version
        for term in batch:
            if term.id in terms:
                raise ValueError(f"Duplicate term: {term.id}")
            terms[term.id] = term
        _validate_tree(terms)
        names = {}
        for term in terms.values():
            for name in (term.zh, term.en, *term.aliases):
                names.setdefault(_key(name), set()).add(term.id)
        self.terms = MappingProxyType(terms)
        self.versions = MappingProxyType(versions)
        self._names = {key: tuple(sorted(ids)) for key, ids in names.items()}

    def extend(self, raw: str):
        result = Taxonomy.__new__(Taxonomy)
        result._build(raw, dict(self.terms), dict(self.versions))
        return result

    def lookup(self, text: str, *, dimension=None):
        """Return all matching terms. Never choose a meaning for the caller."""
        return tuple(
            self.terms[uid]
            for uid in self._names.get(_key(text), ())
            if dimension is None or self.terms[uid].dimension == dimension
        )

    def lineage(self, uid: str):
        if uid not in self.terms:
            raise ValueError(f"Unknown term: {uid}")
        result = []
        while uid is not None:
            result.append(uid)
            uid = self.terms[uid].parent
        return tuple(reversed(result))


@dataclass(frozen=True)
class Labels:
    version_id: str
    terms: tuple[Term, ...]
    unresolved: tuple[str, ...]

    @property
    def category_unknown(self):
        return not any(t.dimension == "category" for t in self.terms)


class VersionLabels:
    """In-memory projection of supplied labels for existing asset version IDs."""

    def __init__(self, taxonomy: Taxonomy):
        self.taxonomy = taxonomy
        self._rows = {}

    def register(self, version_id: str, term_ids=(), *, unresolved=()):
        if not isinstance(version_id, str) or not version_id.strip():
            raise ValueError("Expected a version ID")
        if isinstance(term_ids, str) or isinstance(unresolved, str):
            raise ValueError("Expected collections of IDs and unresolved labels")
        ids = sorted(set(term_ids))
        unknown = tuple(unresolved)
        for name in unknown:
            _key(name)
        for uid in ids:
            if uid not in self.taxonomy.terms:
                raise ValueError(f"Unknown term: {uid}")
        row = Labels(version_id, tuple(self.taxonomy.terms[i] for i in ids), unknown)
        self._rows[version_id] = row
        return row

    def get(self, version_id: str):
        return self._rows[version_id]

    def versions_for(self, uid: str, *, descendants=True):
        if uid not in self.taxonomy.terms:
            raise ValueError(f"Unknown term: {uid}")
        return tuple(
            sorted(
                row.version_id
                for row in self._rows.values()
                if any(
                    t.id == uid or (descendants and uid in self.taxonomy.lineage(t.id))
                    for t in row.terms
                )
            )
        )
