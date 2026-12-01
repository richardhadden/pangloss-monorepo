"""What the second graph part, `"actual"`, makes of a document's stored path: the weight it joins at
(implementation_docs/spaces-and-comparison-plan.md, steps 5.3 and 5.4, the rule "by-walk"; implementation_docs/fastrp.md,
"The actual network").

For every stop that is a document (`GraphMaps.documents`), nested or a head, the walk
(`pangloss_models.spaces.signature`) of its stored path (`meta.path`; for a head, whose path is empty, of its class, so
that the ground of its class counts) gives

    asserted (1)                       weight 1, as in the structural network
    denied (-1)                        weight 0: out of the graph
    neither, leaning for               the weight of its degree (`FASTRP_DEGREE_WEIGHTS`; "none" where none is said)
    neither, leaning against or not    weight 0: out of the graph

and every other node (an entity, a wrapper, a citation) weight 1. A path with no space in it under a head whose
class's ground is asserted is weight 1 without a walk. The walk is asked once for each *shape* of path (the path
without its ids), so a rebuild walks a handful of shapes, not every document.

**A person's judgement** (step 8.4; the newest `Expectation` of `pangloss-library` that cites the statement, read by
the reader, `pangloss_fastrp.judged`) is given to `weight` as `judged`, the step:

- in the second part, of what is prescribed and leans for, the judged step takes the place of the space's degree
  (`FASTRP_DEGREE_WEIGHTS`: a prescription's judgement is its degree); what is denied stays out whatever is judged;
- in the graph part (a `Walk` with `structural=True`), a statement that is denied or leans against, and is not
  prescribed (what an `Expectation` takes as denied: `pangloss_library.absences.denied`), joins at the weight of the
  judged step (`FASTRP_LIVENESS_WEIGHTS`; "impossible", 0, is out of the graph). Everything else, and everything no
  one has judged, weighs 1 there, unwalked.

No database here; `maths` (numpy) is imported with it."""

import json
from collections.abc import Iterable, Mapping
from dataclasses import replace
from typing import Any

from pangloss_fastrp.maths import STOP, GraphMaps, Node

# (the kind of a space's entry in a path: `pangloss_models.context.SPACE`)
SPACE = "space"


def weight_of(
    said: Any, weights: Mapping[str, float], judged: str | None = None
) -> float:
    """The weight of a node of the second part by what the walk says of it (`spaces.Signature`) and the degree weights
    (`settings.degree_weights`). `judged`: the step a person judged it at, which, of what is prescribed and leans for,
    takes the place of its degree"""
    from pangloss_models.spaces import PRESCRIBES

    from pangloss_fastrp.settings import NO_DEGREE

    if said.veridical == 1:
        return 1.0
    if said.veridical == -1 or said.lean != "for":
        return 0.0
    if judged is not None and said.fit == PRESCRIBES:
        return float(weights[judged])
    return float(weights[said.degree or NO_DEGREE])


def denied(said: Any) -> bool:
    """Whether what the walk says of a statement (`spaces.Signature`) is what an `Expectation` takes as denied: its
    path denies it, or leans against it ("perhaps not"), and it is not prescribed (as
    `pangloss_library.absences.denied`)"""
    from pangloss_models.spaces import PRESCRIBES

    if said.fit == PRESCRIBES:
        return False
    return said.veridical == -1 or (said.veridical == 0 and said.lean == "against")


def liveness_of(said: Any, judged: str | None, liveness: Mapping[str, float]) -> float:
    """The weight of a node of the graph part: of a denied statement (`denied`) a person has judged, the weight of the
    judged step (`settings.liveness_weights`); of anything else, 1"""
    if judged is None or not denied(said):
        return 1.0
    return float(liveness[judged])


def stored_path(value: Any) -> list[Any]:
    """A path as a query gives it: a list, or (on a database that cannot hold one, Neo4j) its JSON text; none is
    empty"""
    if value is None:
        return []
    if isinstance(value, str):
        return json.loads(value)
    return list(value)


def _has_space(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        # (JSON text, read without parsing it: a false "yes" only costs the walk)
        return f'"{SPACE}"' in value
    return any(entry.get("kind") == SPACE for entry in value)


def shape_of(path: list[Any]) -> tuple[Any, ...]:
    """A path without its ids: what the walk's answer depends on"""
    return tuple(
        tuple(sorted((key, value) for key, value in entry.items() if key != "id"))
        for entry in path
    )


class Walk:
    """The weight of each node of the second part by its stored path, for one rebuild, refresh or overlay. `spaces`
    and `grounds` are read from the models where they are not given (`spaces.registered_spaces`,
    `registered_grounds`).

    `structural`: the graph part's instead (`liveness_of`), where only a judged node is walked. `liveness`: the weights
    of a judged denial (`settings.liveness_weights`; the defaults where not given). `judgeable`: the classes some
    class of `Expectation` may cite, whose nodes the reader looks a judgement up for (`pangloss_fastrp.judged`; none:
    nothing is looked up)"""

    def __init__(
        self,
        maps: GraphMaps,
        weights: Mapping[str, float],
        spaces: Mapping[str, Any] | None = None,
        grounds: Mapping[str, Any] | None = None,
        *,
        structural: bool = False,
        liveness: Mapping[str, float] | None = None,
        judgeable: Iterable[str] = (),
    ):
        from pangloss_models import spaces as walking

        from pangloss_fastrp.settings import DEFAULT_LIVENESS_WEIGHTS

        self.structural = structural
        self.liveness = dict(DEFAULT_LIVENESS_WEIGHTS if liveness is None else liveness)
        self.judgeable = frozenset(judgeable)

        self.documents = frozenset(
            name
            for name, kind in maps.kinds.items()
            if kind == STOP and maps.documents.get(name)
        )
        self.weights = dict(weights)
        self.spaces = walking.registered_spaces() if spaces is None else spaces
        self.grounds = walking.registered_grounds() if grounds is None else grounds
        # (the head classes whose ground does not assert what they hold: a path under one is walked, space or none)
        self.unasserted = frozenset(
            name for name, ground in self.grounds.items() if ground["veridical"] != 1
        )
        # (what the walk says of each shape of path)
        self.shapes: dict[tuple[Any, ...], Any] = {}

    def weight(
        self,
        type_name: str,
        path: Any,
        head_type: str | None = None,
        judged: str | None = None,
    ) -> float:
        """The weight of a node of the class `type_name`, by its stored path (a list, JSON text, or None for a head),
        the class of its head (None if not known: then the path's first entry says) and the step a person judged it
        at (`judged`, None where no one has)"""
        if type_name not in self.documents:
            return 1.0
        if self.structural:
            if judged is None:
                return 1.0
            return liveness_of(
                self._said(type_name, path, head_type, always=True),
                judged,
                self.liveness,
            )
        said = self._said(type_name, path, head_type)
        return 1.0 if said is None else weight_of(said, self.weights, judged)

    def _said(
        self, type_name: str, path: Any, head_type: str | None, always: bool = False
    ) -> Any:
        """What the walk says of the node's path (`spaces.Signature`), or None where it asserts what it holds without a
        walk (no space in it, under a head whose ground asserts), unless `always`"""
        if path is None or path == [] or path == "[]":
            # (a head: what its class's ground says of what it holds itself)
            if type_name not in self.unasserted and not always:
                return None
            return self._walked(("head", type_name), [], type_name)
        has_space = _has_space(path)
        if (
            not always
            and not has_space
            and head_type is not None
            and head_type not in self.unasserted
        ):
            return None
        entries = stored_path(path)
        if (
            not always
            and not has_space
            and entries
            and entries[0].get("type") not in self.unasserted
        ):
            return None
        return self._walked(shape_of(entries), entries, None)

    def _walked(self, shape: tuple[Any, ...], path: list[Any], head: str | None) -> Any:
        found = self.shapes.get(shape)
        if found is None:
            from pangloss_models.spaces import signature

            found = self.shapes[shape] = signature(
                path, self.spaces, self.grounds, head=head
            )
        return found

    def weighed(
        self,
        node: Node,
        path: Any,
        head_type: str | None = None,
        judged: str | None = None,
    ) -> Node:
        """The node with its weight (`weight`)"""
        weight = self.weight(node.type, path, head_type, judged)
        return node if weight == node.weight else replace(node, weight=weight)
