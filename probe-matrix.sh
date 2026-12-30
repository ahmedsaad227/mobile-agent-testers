#!/usr/bin/env bash
set -euo pipefail
python3 -c "import json;d=json.load(open('profiles.json'));print('matrix='+json.dumps({'include':d}))"
