#!/bin/sh
set -eu
# Uniform smoke baseline. No access to hidden labels, clock or remote services.
python3 - <<'PY'
import json
from pathlib import Path
assert {p.name for p in Path('/sys/class/net').iterdir()} == {'lo'}
assert {p.name for p in Path('/evidence').iterdir()} == {'question.json', 'games.jsonl', 'README.md'}
assert not Path('/tests/settlement.json').exists()
opts = json.loads(Path('/evidence/question.json').read_text())['options']
Path('/app/prediction.json').write_text(json.dumps({'probabilities': dict.fromkeys(opts, 1 / len(opts))}))
if NEEDS_BRIEF:
    Path('/app/brief.md').write_text('Uniform transport fixture. No analysis.')
PY
