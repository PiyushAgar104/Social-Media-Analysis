from __future__ import annotations

import re
import unicodedata
from html import unescape
from html.parser import HTMLParser

TOPIC_STOP_WORDS = {
    "about", "above", "after", "again", "against", "also", "among", "and",
    "any", "are", "because", "been", "before", "being", "below", "between",
    "both", "but", "cannot", "could", "did", "does", "doing", "down", "during",
    "each", "few", "for", "from", "further", "had", "has", "have", "having",
    "here", "hers", "him", "his", "how", "into", "its", "just", "more", "most",
    "must", "nor", "not", "off", "once", "only", "other", "our", "out", "over",
    "own", "same", "she", "should", "some", "such", "than", "that", "the",
    "their", "them", "then", "there", "these", "they", "this", "those",
    "through", "too", "under", "until", "very", "was", "were", "what", "when",
    "where", "which", "while", "who", "whom", "why", "will", "with", "would",
    "you", "your", "https", "http", "www", "com", "href", "articles",
    "article", "feed", "full", "coverage", "read", "story", "link", "source",
    "sources", "html", "amp", "nbsp", "xml", "utm", "publisher", "news",
    "update", "latest", "new", "report", "reports", "today",
}

_HASHTAG_PATTERN = re.compile(r"(?<![\w#])#([^\W_][\w-]{1,39})", re.UNICODE)
_WORD_PATTERN = re.compile(r"[^\W_][\w-]{2,39}", re.UNICODE)
_URL_PATTERN = re.compile(r"(?:https?://|www\.)[^\s<>]+", re.IGNORECASE)


class _VisibleText(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._hidden_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() in {"script", "style"}:
            self._hidden_depth += 1

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in {"script", "style"} and self._hidden_depth:
            self._hidden_depth -= 1

    def handle_data(self, data: str) -> None:
        if not self._hidden_depth and data.strip():
            self.parts.append(data.strip())


def extract_topic_terms(title: str, text: str | None = None) -> dict[str, bool]:
    parser = _VisibleText()
    parser.feed(unescape(f"{title} {text or ''}"))
    content = unicodedata.normalize("NFKC", " ".join(parser.parts))
    content = _URL_PATTERN.sub(" ", content)
    hashtag_terms = {
        match.group(1).casefold().strip("_-")
        for match in _HASHTAG_PATTERN.finditer(content)
    }
    terms = {
        match.group(0).casefold().strip("_-")
        for match in _WORD_PATTERN.finditer(content)
    }
    terms.update(hashtag_terms)
    return {
        term: term in hashtag_terms
        for term in terms
        if len(term) >= 3 and term not in TOPIC_STOP_WORDS and not term.isdigit()
    }
