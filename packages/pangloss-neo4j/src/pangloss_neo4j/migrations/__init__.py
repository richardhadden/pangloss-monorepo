# The migrations of a database backend: the first migration of every other app follows this app's first, so that the
# indexes and constraints made here are there before an app's migrations rely on them (`pangloss_models.migrations.files`)
BACKEND = True
