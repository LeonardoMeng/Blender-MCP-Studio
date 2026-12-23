"""Split asset names and queries into vocabulary concepts. Matches are clues, never verdicts."""

import re
import unicodedata

CJK = r"\u3400-\u9fff"
WORD = re.compile(rf"[{CJK}]+|[^\W\d_{CJK}]+|\d+")
CAMEL = re.compile(r"(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
FILLER = {"的", "和", "与", "a", "an", "the", "of", "with", "and"}


def words(text):
    """WhaleTail, whale_tail.001 and 1H_Sword share plain lowercase words."""
    text = CAMEL.sub(" ", unicodedata.normalize("NFKC", text))
    result = []
    for word in WORD.findall(text.replace("'", "")):
        word = word.casefold()
        if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
            word = word[:-1]
        result.append(word)
    return result


def _is_cjk(word):
    return bool(re.match(f"[{CJK}]", word))


class Names:
    """Phrase index over one vocabulary snapshot."""

    def __init__(self, taxonomy):
        self.taxonomy = taxonomy
        self.phrases = {}
        for term in taxonomy.terms.values():
            for name in (term.zh, term.en, *term.aliases):
                key = tuple(words(name))
                if key:
                    self.phrases.setdefault(key, set()).add(term.id)
        self.longest = max(map(len, self.phrases), default=0)

    def _cjk(self, run):
        """Longest match first. Unknown characters stay as literal text."""
        rest = ""
        while run:
            for size in range(len(run), 0, -1):
                ids = self.phrases.get((run[:size],))
                if ids:
                    if rest:
                        yield rest, set()
                        rest = ""
                    yield run[:size], ids
                    run = run[size:]
                    break
            else:
                rest += run[0]
                run = run[1:]
        if rest:
            yield rest, set()

    def concepts(self, text):
        """Every concept of a query is required. Returns (text, term IDs) pairs."""
        items = words(text)
        result = []
        while items:
            for size in range(min(self.longest, len(items)), 0, -1):
                ids = self.phrases.get(tuple(items[:size]))
                if ids:
                    result.append((" ".join(items[:size]), set(ids)))
                    items = items[size:]
                    break
            else:
                word = items.pop(0)
                result.extend(self._cjk(word) if _is_cjk(word) else [(word, set())])
        return [(text, ids) for text, ids in result if ids or text not in FILLER]

    def terms(self, name):
        """All terms named by any contiguous words, so overlapping phrases all count."""
        items = words(name)
        found = set()
        for i, word in enumerate(items):
            for size in range(1, min(self.longest, len(items) - i) + 1):
                found |= self.phrases.get(tuple(items[i : i + size]), set())
            if _is_cjk(word):
                for _, ids in self._cjk(word):
                    found |= ids
        return found

    def covers(self, wanted, found):
        """A specific term answers a query for any of its ancestors."""
        return any(wanted & set(self.taxonomy.lineage(uid)) for uid in found)
