# 変更の記録

版は `.claude-plugin/plugin.json` の `version`（[semver](https://semver.org/lang/ja/)）。新しい版を上に足す。書き方は [Keep a Changelog](https://keepachangelog.com/ja/1.1.0/) に合わせる（足した・変えた・直した・消した）。

## [0.2.0] - 2026-12-05

### 足した

- 知識をチームで分け合う：置き場所（`KOE_HOME`）を知識のリポジトリ（nok-Inc-jp/nok-koe-knowledge）にすると、`koe-review` が回の始めに `git pull`、了承された行を行った後に `knowledge/` だけをコミットして push する
- `koe.py home`：置き場所と、それが git のリポジトリかを返す

### 変えた

- 知識の id を `K-<日付>-<乱数 4 桁>` にした（前は `K-001` の通し番号で、何人かが同じ日に足すとぶつかった）。前の id の知識はそのまま読める
- 知識を読むとき、同じ id の行が 2 つあれば `updated` の新しい方を使う（union merge で両方が残ったとき）

### 確かめ

- haiku で koe-review の 4 件 × 5 回。最初は review-asks-first が 0/5 に落ちた（`home` が親のフォルダの git まで見て、分け合っていない置き場所でも pull しに行き、止まった）。置き場所の根だけを見るように直して 4/5 → 5/5

## [0.1.1] - 2026-12-05

### 変えた

- eval `review-asks-first` の「束ねている」の grader を、llm から regex（konomi の行が声 2 件）に替えた。haiku の判定が、正しく束ねた表を 5 回中 4 回 FAIL にしたため（採点の誤りで、スキルは直していない）。替えた後は haiku で 5/5（p=0.02）
- 最初の eval の回を台帳（`evals/ledger.jsonl`）に残した：haiku で 7 件 × 5 回、grader を替える前で 6/7（落ちたのは上の 1 件だけ）

## [0.1.0] - 2026-12-03

### 足した

- 最初の版。スキル `koe`（声を残す：M）と `koe-review`（束ねて振り分ける：A→P→E→K）、道具 `scripts/koe.py`（受け箱と知識の読み書き。標準ライブラリだけ）
- eval 7 件（呼ばれる・似ているが呼ばれない・結果・了承の前に書かない）
