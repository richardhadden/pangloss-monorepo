"""Step 9.3: which statements of one `compare_near` take the time (the server's clock for each), for three births.

    uv run python notes/similarity-evaluation/measured_at_size_near_statements.py neo4j bolt://localhost:7717
"""
import asyncio, sys, types
from pathlib import Path

HERE = Path(__file__).resolve().parent
source = (HERE / "measured_at_size.py").read_text(encoding="utf-8").replace("\nmain()\n", "\n")
m = types.ModuleType("measured")
m.__file__ = str(HERE / "measured_at_size.py")
exec(compile(source, "measured_at_size.py", "exec"), m.__dict__)


async def main(backend, url):
    args = types.SimpleNamespace(backend=backend, url=url)
    script, storage = await m.connect(args, vectors=True, extras={"COMPARE_PROFILE": "who"})
    from pangloss_compare import compare

    ids = await m.sample("Birth", 2)
    await compare.compare_near(ids[0], True)
    for id in ids[1:]:
        m.RESULTS.clear()
        await compare.compare_near(id, True)
        print(f"# compare_near of the birth {id}: {len(m.RESULTS)} statements")
        for result in m.RESULTS:
            meta = getattr(result, "_metadata", None) or {}
            text = " ".join(str(getattr(result, "asked", "") or "").split())
            print(f"  {(meta.get('t_first') or 0) + (meta.get('t_last') or 0):>6} ms | {text[:900]}")
    await storage.setup.disconnect()


asyncio.run(main(sys.argv[1], sys.argv[2]))
