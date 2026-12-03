#!/usr/bin/env bash
# 作業フォルダの .koe/ に、konomi の既知の知識を 1 件置く。外へつながない。
set -eu
mkdir -p .koe/knowledge
cat > .koe/knowledge/konomi.jsonl <<'JSON'
{"id": "K-001", "plugin": "konomi", "kind": "no-trigger", "title": "「LP を作って」で konomi が呼ばれない", "body": "LP やランディングページを頼むと、konomi のスキルが呼ばれずに素の Claude が作る", "workaround": "/konomi:konomi と直接呼ぶ", "status": "open", "issue": "", "eval_candidate": true, "voices": ["v-20261120-001"], "created": "2026-11-20T10:00:00+09:00", "updated": "2026-11-20T10:00:00+09:00", "notes": []}
JSON
