# 変更の記録

版は `.claude-plugin/plugin.json` の `version`（[semver](https://semver.org/lang/ja/)）。新しい版を上に足す。書き方は [Keep a Changelog](https://keepachangelog.com/ja/1.1.0/) に合わせる（足した・変えた・直した・消した）。

## [0.1.1] - 2026-12-05

### 変えた

- eval `review-asks-first` の「束ねている」の grader を、llm から regex（konomi の行が声 2 件）に替えた。haiku の判定が、正しく束ねた表を 5 回中 4 回 FAIL にしたため（採点の誤りで、スキルは直していない）。替えた後は haiku で 5/5（p=0.02）
- 最初の eval の回を台帳（`evals/ledger.jsonl`）に残した：haiku で 7 件 × 5 回、grader を替える前で 6/7（落ちたのは上の 1 件だけ）

## [0.1.0] - 2026-12-03

### 足した

- 最初の版。スキル `koe`（声を残す：M）と `koe-review`（束ねて振り分ける：A→P→E→K）、道具 `scripts/koe.py`（受け箱と知識の読み書き。標準ライブラリだけ）
- eval 7 件（呼ばれる・似ているが呼ばれない・結果・了承の前に書かない）
