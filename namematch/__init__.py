"""Cross-script matching of personal and organisation names, using only the Python standard library.

>>> import namematch
>>> namematch.match("陈大文", "Chan Tai Man").decision
'match'

``match`` and ``score`` use a shared matcher with default settings.  Create a :class:`NameMatcher` for other settings,
and use :meth:`NameMatcher.index` to search in a list of names.
"""
from functools import lru_cache

__version__ = "1.4.0"

from .adjudication import LLMAdjudicator, RuleAdjudicator, adjudicate
from .classifier import MetaClassifier
from .config import Config
from .embedding import EmbeddingClient
from .endpoints import EndpointError
from .evaluation import Evaluation, LabelledPair, load_pairs
from .index import NameIndex
from .matcher import MatchResult, NameMatcher, ParsedName

__all__ = ["Config", "EmbeddingClient", "EndpointError", "Evaluation", "LLMAdjudicator", "LabelledPair", "MatchResult",
           "MetaClassifier", "NameIndex", "NameMatcher", "ParsedName", "RuleAdjudicator", "adjudicate", "load_pairs", "match",
           "score"]


@lru_cache(maxsize=1)
def _default_matcher():
    return NameMatcher()


def match(a, b, order_a="auto", order_b="auto"):
    """Compare two names with the default settings and return a :class:`MatchResult`."""
    return _default_matcher().match(a, b, order_a, order_b)


def score(a, b):
    """Similarity of two names between 0 and 1, with the default settings."""
    return _default_matcher().score(a, b)
