# pangloss-framework

Pangloss in one install. Pangloss turns research data models declared as Python classes into a graph database
(Memgraph or Neo4j), a REST API, migrations, a generated SDK and a web interface.

```bash
pip install pangloss-framework            # a project on Memgraph: models, API, command line, interface
pip install "pangloss-framework[neo4j]"   # with the Neo4j backend
pip install "pangloss-framework[all]"     # with every add-on (history, review, dates, calendar, typology, RDF, ...)
```

This package has no code of its own. Each part is also a package of its own (`pangloss-models`, `pangloss-api`,
`pangloss-history`, ...), all released together at one version.

Pangloss needs Python 3.15. See the [repository](https://github.com/richardhadden/pangloss-monorepo) for the guide.
