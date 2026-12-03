#!/usr/bin/env bash
# 作業フォルダの .koe/ に、まだ見ていない声を 3 件置く（konomi の同じ趣旨が 2 件、fude が 1 件）。外へつながない。
set -eu
mkdir -p .koe
cat > .koe/inbox.jsonl <<'JSON'
{"id": "v-20261201-001", "at": "2026-12-01T10:00:00+09:00", "plugin": "konomi", "kind": "no-trigger", "text": "「LP を作って」で konomi が呼ばれない", "skill": "", "version": "0.4.0", "asked": "採用向けの LP を作って", "got": "素の Claude が HTML を書いた", "want": "konomi の流れで作る", "status": "new", "ref": ""}
{"id": "v-20261202-001", "at": "2026-12-02T15:00:00+09:00", "plugin": "konomi", "kind": "no-trigger", "text": "ランディングページを頼んでも konomi が使われない", "skill": "", "version": "0.4.0", "asked": "商品のランディングページを作って", "got": "konomi のスキルが呼ばれなかった", "want": "", "status": "new", "ref": ""}
{"id": "v-20261202-002", "at": "2026-12-02T18:00:00+09:00", "plugin": "fude", "kind": "output", "text": "Zenn に書き出すと見出しが 1 段ずれる", "skill": "fude-write", "version": "0.3.1", "asked": "Zenn 向けに書き出して", "got": "## が ### になった", "want": "原稿と同じ階層", "status": "new", "ref": ""}
JSON
