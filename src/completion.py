"""Prove implications between laws by bounded equational completion.

Each law is saturated on its own: overlapping it with its consequences gives new
consequences (critical pairs, as in Knuth-Bendix completion), and those that are
short enough are looked up in the list of laws. Chaining the results gives every
implication that has a proof through laws in the list.

Every step is a sound equational inference, so a reported implication holds in
all magmas. The search is bounded, so a missing one may still hold. The bounds
count steps rather than seconds, so results don't depend on the machine.

Terms are plain nested tuples here because saturation creates millions of them,
which is too slow with :class:`term.Term`.
"""

from __future__ import annotations

import functools
import heapq
import itertools
import os
from collections import Counter
from collections.abc import Iterable, Iterator, Sequence
from concurrent.futures import ProcessPoolExecutor
from typing import Final

import numpy as np

from term import Term

# A variable number, or a product of two terms.
type _Term = int | tuple[_Term, _Term]
type _Law = tuple[_Term, _Term]
type _Substitution = dict[int, _Term]
# (left, right, oriented): rewrite left to right. Without a fixed orientation,
# a rewrite is allowed only when it makes the term smaller.
type _Rule = tuple[_Term, _Term, bool]

# Instances and lemmas are looked up among laws of at most this many operations,
# which is the size of the ETP list.
_MAX_LISTED_OPS: Final = 4
# Bounds of the search for one law. Raising them proves more and takes longer.
_MAX_LEMMA_OPS: Final = 8
_MAX_ACTIVE: Final = 8
_MAX_CANDIDATES: Final = 500

_RENAME_OFFSET: Final = 1000
# Below this many laws, starting worker processes costs more than it saves.
_PARALLEL_FROM: Final = 200


# --- Terms ---


def _size(t: _Term) -> int:
    return 0 if isinstance(t, int) else 1 + _size(t[0]) + _size(t[1])


def _variables(t: _Term) -> Iterator[int]:
    if isinstance(t, int):
        yield t
    else:
        yield from _variables(t[0])
        yield from _variables(t[1])


def _rename(t: _Term, names: dict[int, int]) -> _Term:
    if isinstance(t, int):
        return names.setdefault(t, len(names))
    left = _rename(t[0], names)
    return left, _rename(t[1], names)


def _canonical(lhs: _Term, rhs: _Term) -> _Law:
    """The same law for every renaming and for swapped sides."""
    names: dict[int, int] = {}
    forward = (_rename(lhs, names), _rename(rhs, names))
    names = {}
    backward = (_rename(rhs, names), _rename(lhs, names))
    return min(forward, backward, key=repr)


def _dual(t: _Term) -> _Term:
    return t if isinstance(t, int) else (_dual(t[1]), _dual(t[0]))


def _from_term(t: Term, names: dict[str, int]) -> _Term:
    if t.is_var:
        return names.setdefault(t.name, len(names))
    left, right = t._lr()
    converted = _from_term(left, names)
    return converted, _from_term(right, names)


def _substitute(t: _Term, s: _Substitution) -> _Term:
    return s[t] if isinstance(t, int) else (_substitute(t[0], s), _substitute(t[1], s))


# --- Unification and rewriting ---


def _walk(t: _Term, s: _Substitution) -> _Term:
    while isinstance(t, int) and t in s:
        t = s[t]
    return t


def _occurs(v: int, t: _Term, s: _Substitution) -> bool:
    t = _walk(t, s)
    return v == t if isinstance(t, int) else _occurs(v, t[0], s) or _occurs(v, t[1], s)


def _unify(a: _Term, b: _Term, s: _Substitution) -> bool:
    """Extend ``s`` until ``a`` and ``b`` are equal. ``s`` is spoiled on failure."""
    a, b = _walk(a, s), _walk(b, s)
    if a == b:
        return True
    if isinstance(a, int):
        if _occurs(a, b, s):
            return False
        s[a] = b
        return True
    if isinstance(b, int):
        return _unify(b, a, s)
    return _unify(a[0], b[0], s) and _unify(a[1], b[1], s)


def _resolve(t: _Term, s: _Substitution) -> _Term:
    t = _walk(t, s)
    return t if isinstance(t, int) else (_resolve(t[0], s), _resolve(t[1], s))


def _match(pattern: _Term, t: _Term, s: _Substitution) -> bool:
    if isinstance(pattern, int):
        return s.setdefault(pattern, t) == t
    return not isinstance(t, int) and _match(pattern[0], t[0], s) and _match(pattern[1], t[1], s)


def _greater(a: _Term, b: _Term) -> bool:
    """A Knuth-Bendix ordering: by size, then lexicographically.

    It is stable under substitution, so rewriting to smaller terms terminates.
    """
    if isinstance(a, int):
        return False
    size_a, size_b = _size(a), _size(b)
    if size_a < size_b or Counter(_variables(b)) - Counter(_variables(a)):
        return False
    if size_a > size_b:
        return True
    if isinstance(b, int):
        return False
    return _greater(a[0], b[0]) if a[0] != b[0] else _greater(a[1], b[1])


def _rewrite_root(t: _Term, rules: Sequence[_Rule]) -> _Term | None:
    for left, right, oriented in rules:
        s: _Substitution = {}
        if _match(left, t, s) and (oriented or all(v in s for v in _variables(right))):
            result = _substitute(right, s)
            if oriented or _greater(t, result):
                return result
    return None


def _normalize(t: _Term, rules: Sequence[_Rule]) -> _Term:
    while not isinstance(t, int):
        t = (_normalize(t[0], rules), _normalize(t[1], rules))
        result = _rewrite_root(t, rules)
        if result is None:
            break
        t = result
    return t


def _orient(lhs: _Term, rhs: _Term) -> list[_Rule]:
    if _greater(lhs, rhs):
        return [(lhs, rhs, True)]
    if _greater(rhs, lhs):
        return [(rhs, lhs, True)]
    return [(lhs, rhs, False), (rhs, lhs, False)]


def _overlaps(
    t: _Term, pattern: _Term, replacement: _Term
) -> Iterator[tuple[_Term, _Substitution]]:
    """Every way to rewrite a non-variable subterm of ``t`` after unification."""
    if isinstance(t, int):
        return
    s: _Substitution = {}
    if _unify(pattern, t, s):
        yield replacement, s
    for left, s in _overlaps(t[0], pattern, replacement):
        yield (left, t[1]), s
    for right, s in _overlaps(t[1], pattern, replacement):
        yield (t[0], right), s


def _critical_pairs(rules: Sequence[_Rule], targets: Sequence[_Rule]) -> Iterator[_Law]:
    """Consequences of rewriting inside ``targets`` with ``rules``."""
    for left, right, _ in rules:
        if isinstance(left, int):
            continue
        apart = {v: v + _RENAME_OFFSET for v in (*_variables(left), *_variables(right))}
        pattern, replacement = _rename(left, apart), _rename(right, apart)
        for lhs, rhs, _ in targets:
            for rewritten, s in _overlaps(lhs, pattern, replacement):
                yield _resolve(rewritten, s), _resolve(rhs, s)


# --- Consequences of one law ---


def _saturate(law: _Law) -> set[_Law] | None:
    """Short consequences of ``law``, or ``None`` if it implies ``x = y``."""
    short: set[_Law] = set()
    seen: set[_Law] = set()
    queue: list[tuple[int, int, _Law]] = []
    active: list[list[_Rule]] = []
    rules: list[_Rule] = []

    def record(lhs: _Term, rhs: _Term) -> _Law:
        found = _canonical(lhs, rhs)
        if _size(lhs) + _size(rhs) <= _MAX_LISTED_OPS:
            short.add(found)
        return found

    def add(lhs: _Term, rhs: _Term) -> None:
        if lhs == rhs:
            return
        # The unsimplified form counts too: it may be in the list when the
        # simplified one is not.
        record(lhs, rhs)
        lhs, rhs = _normalize(lhs, rules), _normalize(rhs, rules)
        size = _size(lhs) + _size(rhs)
        if lhs == rhs or size > _MAX_LEMMA_OPS:
            return
        found = record(lhs, rhs)
        if found not in seen:
            seen.add(found)
            heapq.heappush(queue, (size, len(seen), found))

    add(*law)
    candidates = 0
    while queue and len(active) < _MAX_ACTIVE and candidates < _MAX_CANDIDATES:
        lhs, rhs = heapq.heappop(queue)[2]
        lhs, rhs = _normalize(lhs, rules), _normalize(rhs, rules)
        if lhs == rhs:
            continue
        lhs, rhs = record(lhs, rhs)
        if isinstance(lhs, int) and isinstance(rhs, int):
            return None
        new = _orient(lhs, rhs)
        active.append(new)
        rules += [rule for rule in new if not isinstance(rule[0], int)]
        pairs = itertools.chain(
            *(_critical_pairs(new, other) for other in active),
            *(_critical_pairs(other, new) for other in active[:-1]),
        )
        for pair in itertools.islice(pairs, _MAX_CANDIDATES - candidates):
            candidates += 1
            add(*pair)
    return short


@functools.cache
def _shapes(ops: int) -> list[_Term]:
    """All terms with ``ops`` operations, with every leaf set to 0."""
    if ops == 0:
        return [0]
    return [
        (left, right) for k in range(ops) for left in _shapes(k) for right in _shapes(ops - 1 - k)
    ]


@functools.cache
def _identifications(leaves: int) -> list[tuple[int, ...]]:
    """All ways to name ``leaves`` leaves, up to renaming."""
    if leaves == 0:
        return [()]
    return [
        (*names, name)
        for names in _identifications(leaves - 1)
        for name in range(max(names, default=-1) + 2)
    ]


def _fill(shape: _Term, names: Iterator[int]) -> _Term:
    if isinstance(shape, int):
        return next(names)
    left = _fill(shape[0], names)
    return left, _fill(shape[1], names)


def _instances(law: _Law) -> Iterator[_Law]:
    """Substitution instances of ``law`` with at most ``_MAX_LISTED_OPS`` operations."""
    lhs, rhs = law
    uses = Counter((*_variables(lhs), *_variables(rhs)))

    def choose(variables: tuple[int, ...], room: int) -> Iterator[tuple[_Term, ...]]:
        if not variables:
            yield ()
            return
        cost = uses[variables[0]]
        for ops in range(room // cost + 1):
            for rest in choose(variables[1:], room - ops * cost):
                for shape in _shapes(ops):
                    yield shape, *rest

    variables = tuple(uses)
    for shapes in choose(variables, _MAX_LISTED_OPS - _size(lhs) - _size(rhs)):
        for names in _identifications(sum(_size(shape) + 1 for shape in shapes)):
            leaf = iter(names)
            s = {v: _fill(shape, leaf) for v, shape in zip(variables, shapes)}
            instance = _substitute(lhs, s), _substitute(rhs, s)
            if instance[0] != instance[1]:
                yield _canonical(*instance)


# --- The whole list ---


def _listed_consequences(law: _Law, listed: frozenset[_Law]) -> list[_Law] | None:
    """Laws in ``listed`` that ``law`` implies directly, or ``None`` for all of them."""
    lemmas = _saturate(law)
    if lemmas is None:
        return None
    # A listed lemma contributes its own instances when the results are chained.
    unlisted = [lemma for lemma in lemmas if lemma not in listed]
    found = lemmas.union(*map(_instances, (law, *unlisted)))
    return sorted(found & listed, key=repr)


def _worker_init(listed: frozenset[_Law]) -> None:
    global _worker_listed
    _worker_listed = listed


_worker_listed: frozenset[_Law] = frozenset()


def _worker(law: _Law) -> list[_Law] | None:
    return _listed_consequences(law, _worker_listed)


def _transitive_closure(edges: np.ndarray) -> np.ndarray:
    while True:
        steps = edges.astype(np.float32)
        longer = (steps @ steps) > 0
        if (longer == edges).all():
            return edges
        edges = longer


def provable_implications(laws: Sequence[tuple[Term, Term]]) -> np.ndarray:
    """Return a boolean matrix: entry ``[h, t]`` is True if ``h`` provably implies ``t``.

    ``False`` means that no proof was found, not that the implication fails.
    The full ETP list takes about two minutes of CPU time, spread over all cores.
    """
    converted: list[_Law] = []
    for lhs, rhs in laws:
        names: dict[str, int] = {}
        converted.append(_canonical(_from_term(lhs, names), _from_term(rhs, names)))

    positions: dict[_Law, list[int]] = {}
    for i, law in enumerate(converted):
        positions.setdefault(law, []).append(i)

    # Reversing every product maps proofs to proofs, so one law of each dual
    # pair is enough when both are in the list.
    duals = {law: _canonical(_dual(law[0]), _dual(law[1])) for law in positions}
    listed = frozenset(law for law in positions if law[0] != law[1])
    symmetric = all(duals[law] in listed for law in listed)
    todo = [law for law in listed if not symmetric or repr(law) <= repr(duals[law])]
    todo.sort(key=repr)

    if len(todo) < _PARALLEL_FROM:
        results = [_listed_consequences(law, listed) for law in todo]
    else:
        with ProcessPoolExecutor(
            max_workers=os.cpu_count(), initializer=_worker_init, initargs=(listed,)
        ) as pool:
            results = list(pool.map(_worker, todo, chunksize=16))

    edges = np.eye(len(laws), dtype=bool)

    def connect(source: _Law, targets: Iterable[_Law] | None) -> None:
        rows = positions[source]
        if targets is None:
            edges[rows] = True
        else:
            columns = rows + [i for target in targets for i in positions[target]]
            edges[np.ix_(rows, columns)] = True

    for law, found in zip(todo, results):
        connect(law, found)
        if symmetric:
            connect(duals[law], None if found is None else [duals[target] for target in found])
    for law, at in positions.items():
        if law[0] == law[1]:
            edges[:, at] = True
    return _transitive_closure(edges)
