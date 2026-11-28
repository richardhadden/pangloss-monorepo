#!/bin/bash
# Step 9.3 on Neo4j (`pangloss-neo4j-compared`, :7717, started first and answering): every part of
# measured_at_size.py one after the other, each bounded. IT WRITES (judgements, a rebuild, derived facts).
cd "$(dirname "$0")/../.."
N=notes/similarity-evaluation; U=bolt://localhost:7717
M="uv run python -u $N/measured_at_size.py"
timeout 300 $M route neo4j $U > $N/measured_at_size_route_neo4j.txt 2>&1
timeout 780 $M rebuild neo4j $U all --no-actual > $N/measured_at_size_rebuild_neo4j.txt 2>&1
timeout 300 $M near neo4j $U > $N/measured_at_size_near_neo4j.txt 2>&1
(timeout 200 $M judge neo4j $U --count 300 2>&1 | tail -3; timeout 200 $M judgements neo4j $U 2>&1 | tail -60; timeout 200 $M learn neo4j $U 2>&1 | tail -14) > $N/measured_at_size_judgements_300_neo4j.txt 2>&1
(timeout 500 $M judge neo4j $U --count 2000 2>&1 | tail -3; timeout 200 $M judgements neo4j $U 2>&1 | tail -60; timeout 200 $M learn neo4j $U 2>&1 | tail -14) > $N/measured_at_size_judgements_2000_neo4j.txt 2>&1
timeout 240 $M derived neo4j $U --sample 20 2>&1 | tail -12 > $N/measured_at_size_derived_neo4j.txt
echo done
