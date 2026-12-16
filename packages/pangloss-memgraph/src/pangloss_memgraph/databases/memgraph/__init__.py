from pangloss_cypher import (
    from_database as from_database,  # registers the converter for the models
)

from pangloss_memgraph.databases.memgraph import temporal as _temporal

# (the driver's reading of what Memgraph sends of a datetime before 1970 with a fraction, for every connection made
# after this is imported: `temporal.install`)
_temporal.install()
