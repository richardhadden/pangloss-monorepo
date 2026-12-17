"""The Cypher of a `WritePlan` (`write_plan`), for the backend in use (its `dialect()` encodes the properties).

How the plan is stored is said here:

- a head node has the labels `HeadNode` and `PGIndexableNode`, and a record of its creation (`PGCreation`, with an edge
  to the user), or, for an update, of the update (`PGUpdate`);
- a node of a document has `PGIndexableNode`, and is `MERGE`d by its id;
- a relation is a pair of edges for each name it has: forward, and backward marked `{reverse: true}`, with the edge
  properties on both; the forward edges have the place of the value in the field's list, from 0 (`pg_position`), so
  that a list is read in the order it was written;
- a URL of an entity is a node of its own (`PGUrl`, unique), that the entity `has_url`;
- an existing node is matched by its id (or by a URL it has), and must have one of the allowed labels.

A plan is written as **a few statements, each over a list of rows** (`UNWIND $rows`), run one after another in the
write's transaction: the head; the nodes of the document; the entities it names to be made; their URLs; the edges. Usually
three. What differs from one write to the next is in the parameters: the classes of the nodes are a list in each row,
and the text of the statement for the edges depends only on which relations the write has (a part for each pair of
names: a database cannot take the type of an edge from a row), so the database plans a text once (Memgraph keeps the
plan of a query by its text).

(Until 2026-11-06 a plan was one statement, with a clause for every node and edge. The database's time for such a
statement grows much faster than its length: a document of 160 small nested documents, 2,985 clauses, took 27 seconds
to write, nearly all of it in the database, and one of 200 took 134. As rows, the time is in proportion to the size:
1,000 in a second, and an ordinary document as before. A statement for each set of labels and each pair of names was
tried first, 17 for an ordinary document: as fast for the large ones, but a round trip each, about 0.4 ms.)"""

import dataclasses
import datetime
import typing
import uuid
from collections.abc import Mapping

from pangloss_models.creators import (
    Creator,
    contributors_beside,
    requested_creators,
)
from pangloss_users import current_request_username

from pangloss_cypher.build_tree import POSITION
from pangloss_cypher.params import QueryParams
from pangloss_cypher.transactions import dialect
from pangloss_cypher.values import convert_type_for_writing
from pangloss_cypher.write_plan import (
    ExistingEntity,
    EntityOnReference,
    EntityOnReferenceKey,
    PlannedNode,
    ReferenceToExisting,
    Relation,
    WritePlan,
    plan_create,
)

HEAD_LABELS = ["HeadNode", "PGIndexableNode"]
TREE_LABELS = ["PGIndexableNode"]


class PropertyAssignments:
    """The properties to set on a node or edge, from a single parameter"""

    def __init__(
        self,
        params: QueryParams,
        properties: dict[str, typing.Any],
        *,
        node: bool = True,
    ):
        # (as the backend writes them: Neo4j cannot store a map as a property, and flattens `meta` and annotated values;
        # Memgraph adds the folded label of a node)
        self.identifier = params.add(dialect().encode_properties(properties, node=node))

    def set_items(self, variable: str, replace: bool = False) -> str:
        """What to put after `SET` to give `variable` the properties: replacing
        its properties (`=`), or adding to them (`+=`)"""
        return f"{variable} {'=' if replace else '+='} ${self.identifier}"


def labels_of(node: PlannedNode, extra_labels: list[str]) -> str:
    return ":".join([*node.labels, *extra_labels])


@dataclasses.dataclass
class Statement:
    """One statement of a write. It answers with how many rows it wrote (`written`), which must be `rows`, the number
    it was given: fewer is a node that it was to write to and did not find"""

    text: typing.LiteralString
    params: dict[str, typing.Any]
    rows: int = 1


def encoded(properties: dict[str, typing.Any], *, node: bool = True) -> typing.Any:
    """Properties as they are sent: as the backend stores them, each value of a type the driver takes"""
    return convert_type_for_writing(dialect().encode_properties(properties, node=node))


def new_record(when: str, at: datetime.datetime | None = None) -> dict[str, typing.Any]:
    """The properties of a record of a creation or an update (`when`: the name of its time; `at`: the time, by default
    now)"""
    return convert_type_for_writing(
        {"id": str(uuid.uuid7()), when: at or datetime.datetime.now(datetime.UTC)}
    )


WRITTEN = "RETURN count(*) AS written"


def creation_creators(username: str) -> list[dict[str, typing.Any]]:
    """Those a creation is recorded as made by, as rows `{username, properties}` (the properties of the `created_by`
    edge): the user of the write, or those the write names (`pangloss_models.creators`), each with its place and, for
    a toolchain, its version and date"""
    asked = requested_creators.get()
    if asked is None:
        return [{"username": username, "properties": {}}]
    rows = []
    for position, creator in enumerate(asked):
        properties: dict[str, typing.Any] = {"position": position}
        if creator.version is not None:
            properties["version"] = creator.version
        if creator.date is not None:
            properties["date"] = creator.date.isoformat()
        rows.append({"username": creator.username, "properties": properties})
    return rows


def update_record(username: str, made_by: Creator) -> dict[str, typing.Any]:
    """The properties of the record of an update: when, and, if it is made by a toolchain the write names
    (`creators.update_made_by`), which user wrote it (`uploaded_by`, as a creation's)"""
    record = new_record("updated_when")
    if made_by.username != username:
        record["uploaded_by"] = username
    return record


def update_maker_properties(made_by: Creator) -> dict[str, typing.Any]:
    """The properties of the `updated_by` edge: a toolchain's version and date, as on a `created_by` edge"""
    properties: dict[str, typing.Any] = {}
    if made_by.version is not None:
        properties["version"] = made_by.version
    if made_by.date is not None:
        properties["date"] = made_by.date.isoformat()
    return properties


def creation_record(
    username: str, at: datetime.datetime | None = None
) -> dict[str, typing.Any]:
    """The properties of the record of a creation: when (`at`, by default now), and, if it is made in the name of
    others, who wrote it"""
    record = new_record("created_when", at)
    if requested_creators.get() is not None:
        record["uploaded_by"] = username
    return record


# (after the creation is made: an edge to each creator, a row each, so the statement answers with their number)
CREATED_BY = """
            WITH creation
            UNWIND $creators AS creator
            MATCH (user:PGUser {username: creator.username})
            CREATE (creation)-[made_by:created_by]->(user)
            SET made_by = creator.properties
"""


def head_create_statement(
    head: PlannedNode, username: str, created_when: datetime.datetime | None = None
) -> Statement:
    creators = creation_creators(username)
    return Statement(
        typing.cast(
            typing.LiteralString,
            f"""
            CREATE (head:{labels_of(head, HEAD_LABELS)})
            SET head = $properties
            CREATE (creation:PGCreation)
            SET creation = $creation
            CREATE (creation)-[:is_creation_of]->(head)
            {CREATED_BY}
            {WRITTEN}
            """,
        ),
        {
            "creators": creators,
            "properties": encoded(head.properties),
            "creation": creation_record(username, created_when),
        },
        len(creators),
    )


# ($username: who the update is made by, the user of the write or a toolchain it names; $made_by: the properties of
# that edge, a toolchain's version and date)
HEAD_UPDATE = f"""
    MATCH (user:PGUser {{username: $username}})
    MATCH (head:HeadNode {{id: $id}})
    CREATE (update:PGUpdate)
    SET update = $update
    CREATE (update)-[:is_update_of]->(head)
    CREATE (update)-[made_by:updated_by]->(user)
    SET made_by = $made_by
    {WRITTEN}
"""

# (an update that names the others whose changes it writes, `creators.writing_with`: an edge to each, a row each)
HEAD_UPDATE_WITH = f"""
    MATCH (user:PGUser {{username: $username}})
    MATCH (head:HeadNode {{id: $id}})
    CREATE (update:PGUpdate)
    SET update = $update
    CREATE (update)-[:is_update_of]->(head)
    CREATE (update)-[made_by:updated_by]->(user)
    SET made_by = $made_by
    WITH update
    UNWIND $contributors AS contributor
    MATCH (other:PGUser {{username: contributor.username}})
    CREATE (update)-[:updated_with {{position: contributor.position}}]->(other)
    {WRITTEN}
"""

# $rows: {id, url}
URLS = f"""
    UNWIND $rows AS row
    MATCH (entity:PGIndexableNode {{id: row.id}})
    CREATE (url:PGUrl {{url: row.url}})
    CREATE (entity)-[:has_url]->(url)
    {WRITTEN}
"""


# $rows: {id, labels, properties}: the nodes of the document, of any classes
def tree_nodes_statement(rows: list[dict]) -> Statement:
    return Statement(
        typing.cast(
            typing.LiteralString,
            f"""
            UNWIND $rows AS row
            MERGE (node:{":".join(TREE_LABELS)} {{id: row.id}})
            ON CREATE SET node = row.properties, {dialect().labels_from("node", "row.labels")}
            {WRITTEN}
            """,
        ),
        {"rows": rows},
        len(rows),
    )


# $rows: {labels, properties, creation}. The entities the document names to be made that were not there: head nodes of
# their own, made by the user who makes the write
def entities_statement(rows: list[dict], username: str) -> Statement:
    creators = creation_creators(username)
    return Statement(
        typing.cast(
            typing.LiteralString,
            f"""
            UNWIND $rows AS row
            CREATE (entity:{":".join(HEAD_LABELS)})
            SET entity = row.properties, {dialect().labels_from("entity", "row.labels")}
            CREATE (creation:PGCreation)
            SET creation = row.creation
            CREATE (creation)-[:is_creation_of]->(entity)
            {CREATED_BY}
            {WRITTEN}
            """,
        ),
        {"rows": rows, "creators": creators},
        len(rows) * len(creators),
    )


def edge_names(forward: str, backward: str) -> str:
    """What a row of the edges says its edges are called"""
    return f"{forward}/{backward}"


# $rows: {source, target, names, position, properties, allowed}. The forward and reverse edges between two nodes, with any
# edge properties on both (`+=`: `=` would take the `reverse` and the position off them), and the place of the value in
# its list on the forward one. `target` is the id of a node, or (`by_url`) a URL of an entity; `allowed` is the labels
# one of which an existing node must have, or null for a node that this write makes. `names` is the pair of names of
# the row's edges (`edge_names`): the type of an edge cannot come from a row, so there is a part for each pair the write
# has, which makes the edges of the rows that are of it
def edges_statement(
    pairs: list[tuple[str, str]], by_url: bool, rows: list[dict]
) -> Statement:
    target = (
        "(:PGUrl {url: row.target})<-[:has_url]-(target:PGIndexableNode)"
        if by_url
        else "(target:PGIndexableNode {id: row.target})"
    )
    each = "\n".join(
        f"""
            FOREACH (_ IN CASE WHEN row.names = '{edge_names(forward, backward)}' THEN [1] ELSE [] END |
                CREATE (source)-[forward:{forward} {{{POSITION}: row.position}}]->(target)
                CREATE (source)<-[backward:{backward} {{reverse: true}}]-(target)
                SET forward += row.properties
                SET backward += row.properties
            )"""
        for forward, backward in pairs
    )
    return Statement(
        typing.cast(
            typing.LiteralString,
            f"""
            UNWIND $rows AS row
            MATCH (source:PGIndexableNode {{id: row.source}})
            MATCH {target}
            WHERE row.allowed IS NULL OR any(label IN labels(target) WHERE label IN row.allowed)
            {each}
            {WRITTEN}
            """,
        ),
        {"rows": rows},
        len(rows),
    )


class _Renderer:
    """Walks a plan, gathering the rows of each statement"""

    def __init__(self, existing: Mapping[EntityOnReferenceKey, ExistingEntity] | None):
        self.existing = existing or {}
        # The rows of the nodes of the document, of the new entities, and of their URLs
        self.tree_nodes: list[dict] = []
        self.entities: list[dict] = []
        self.url_rows: list[dict] = []
        # The rows of the edges, and the pairs of names among them: those to a node by its id, and those to one found
        # by a URL
        self.edge_rows: dict[bool, list[dict]] = {False: [], True: []}
        self.edge_pairs: dict[bool, set[tuple[str, str]]] = {False: set(), True: set()}
        # The ids of the entities the document names to be made, so that one that is written twice is one
        self.entity_on_reference_ids: dict[EntityOnReferenceKey, str] = {}

    def relations(self, node: PlannedNode) -> None:
        # (the values of a field are in the plan in the order of its list: each has its place in it)
        positions: dict[str, int] = {}
        for relation in node.relations:
            field = relation.edges[0][0]
            position = positions.get(field, 0)
            positions[field] = position + 1
            target = relation.target
            if isinstance(target, EntityOnReference):
                self.edges(
                    relation, node.id, self.entity_on_reference(target), position
                )
            elif isinstance(target, ReferenceToExisting):
                # (an entity can be referred to by a URL, as well as by its id)
                self.edges(
                    relation,
                    node.id,
                    target.value,
                    position,
                    by_url=target.is_url,
                    allowed=list(target.allowed_types),
                )
            else:
                self.tree_nodes.append(
                    {
                        "id": target.id,
                        "labels": list(target.labels),
                        "properties": encoded(target.properties),
                    }
                )
                self.edges(relation, node.id, target.id, position)
                self.relations(target)

    def urls(self, node: PlannedNode) -> None:
        """The URLs of a new entity, as nodes (`PGUrl`) that it has, rather than as a
        property: a URL is unique, so that two entities cannot have it, even if they are
        made at the same time (a uniqueness constraint)."""
        self.url_rows.extend({"id": node.id, "url": url} for url in node.urls)

    def edges(
        self,
        relation: Relation,
        source: str,
        target: str,
        position: int,
        by_url: bool = False,
        allowed: list[str] | None = None,
    ) -> None:
        """A row for the pair of edges of the field, and for the same pair of each parent field that the field
        subclasses"""
        properties = (
            encoded(relation.edge_properties, node=False)
            if relation.edge_properties
            else {}
        )
        for forward, backward in relation.edges:
            self.edge_pairs[by_url].add((forward, backward))
            self.edge_rows[by_url].append(
                {
                    "source": source,
                    "target": target,
                    "names": edge_names(forward, backward),
                    "position": position,
                    "properties": properties,
                    "allowed": allowed,
                }
            )

    def entity_on_reference(self, entity: EntityOnReference) -> str:
        """The id of an entity the document names to be made: the one there is, or a new head node of its own"""
        key = entity.key
        if key in self.entity_on_reference_ids:
            return self.entity_on_reference_ids[key]
        if key in self.existing:
            self.entity_on_reference_ids[key] = self.existing[key].id
            return self.existing[key].id
        node = entity.node
        assert node is not None
        self.entity_on_reference_ids[key] = node.id
        self.entities.append(
            {
                "labels": list(node.labels),
                "properties": encoded(node.properties),
                "creation": creation_record(current_request_username.get()),
            }
        )
        self.urls(node)
        self.relations(node)
        return node.id

    def statements(self, username: str) -> list[Statement]:
        """Nodes before edges, as an edge is between nodes that are there"""
        found: list[Statement] = []
        if self.tree_nodes:
            found.append(tree_nodes_statement(self.tree_nodes))
        if self.entities:
            found.append(entities_statement(self.entities, username))
        if self.url_rows:
            found.append(
                Statement(
                    typing.cast(typing.LiteralString, URLS),
                    {"rows": self.url_rows},
                    len(self.url_rows),
                )
            )
        for by_url, rows in self.edge_rows.items():
            if rows:
                # (in a fixed order: the text is then the same for the same relations)
                pairs = sorted(self.edge_pairs[by_url])
                found.append(edges_statement(pairs, by_url, rows))
        return found


def render(
    plan: WritePlan,
    existing: Mapping[EntityOnReferenceKey, ExistingEntity] | None = None,
    created_when: datetime.datetime | None = None,
) -> list[Statement]:
    """The statements that make the write of `plan`, in the order to run them, given which of the entities it names to
    be made exist (`existing`, found by `validate_write.find_existing_entities`). `created_when`: of a create, the time
    its record of creation is to have (by default now), so that what the write gives says the time a read will"""
    head = plan.head
    username = current_request_username.get()
    renderer = _Renderer(existing)

    if plan.is_update:
        made_by = plan.updated_by or Creator(username=username)
        contributors = [
            {"username": name, "position": position}
            for position, name in enumerate(contributors_beside(username))
        ]
        first = Statement(
            typing.cast(
                typing.LiteralString,
                HEAD_UPDATE_WITH if contributors else HEAD_UPDATE,
            ),
            {
                "username": made_by.username,
                "id": head.id,
                "update": update_record(username, made_by),
                "made_by": update_maker_properties(made_by),
                **({"contributors": contributors} if contributors else {}),
            },
            len(contributors) or 1,
        )
    else:
        first = head_create_statement(head, username, created_when)
        renderer.urls(head)

    renderer.relations(head)
    return [first, *renderer.statements(username)]


def build_head_create_query(
    instance: typing.Any,
    existing_entities: Mapping[EntityOnReferenceKey, ExistingEntity] | None = None,
) -> list[Statement]:
    """The statements that create a document or an entity (`plan_create`, rendered)"""
    return render(plan_create(instance), existing_entities)
