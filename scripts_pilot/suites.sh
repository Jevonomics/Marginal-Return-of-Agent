cd "/Volumes/T7 Shield Parent/Marginal Return of an Agent"
O=$(mktemp -d); echo "$O" > "$TMPDIR/logdir"
r(){ n=$1; shift; .venv/bin/pytest "$@" --durations=3 -s -p no:cacheprovider > "$O/$n.txt" 2>&1 & p=$!; (sleep 280; kill $p 2>/dev/null && echo "TIME LIMIT $n" >> "$O/$n.txt") >/dev/null 2>&1 & w=$!; wait $p; kill $w 2>/dev/null; }
r money tests/test_money.py & r sandbox tests/test_sandbox.py & r tasks tests/test_tasks.py & wait_all=1
wait $(jobs -p)
r analysis tests/test_analysis.py & r h1 tests/test_harness.py -k "not alarm1" & wait $(jobs -p)
r h2 tests/test_harness.py -k alarm1 & r resume tests/test_resume.py & wait $(jobs -p)
grep -hE '^E  |^FAILED|^ERROR|passed|failed|s call|alarm 1 false|kills|TIME LIMIT' "$O"/*.txt | cut -c1-350
