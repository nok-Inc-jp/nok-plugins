# 変更の記録

版は `.claude-plugin/plugin.json` の `version`（[semver](https://semver.org/lang/ja/)）。新しい版を上に足す。書き方は [Keep a Changelog](https://keepachangelog.com/ja/1.1.0/) に合わせる（足した・変えた・直した・消した）。

## [0.2.1] - 2026-12-05

### 直した

- 直す物が無い回の eval の記録（台帳の行）が、版を上げていないためにゲートを通らず、手元の枝に残っていた（2026-12-05 の回の fude と konomi）。`kanna_gate.py` が、台帳だけの変更を版なしで通すようにした。あわせて台帳の行を消す変更は止める（前の回の記録を書き換えない）。kanna-loop の手順 6 に「台帳だけでも PR にする」を足した

## [0.2.0] - 2026-11-30

### 足した

- 改善の回：スキル `kanna-loop`、エージェント `kanna-distiller`、道具 `kanna_fix.py`（決まった直し）・`kanna_ab.py`（直す前の版との A/B）・`kanna_distill.py`（上位のモデルと下位のモデルの差から教えの材料）・`kanna_gate.py`（main に入れてよいかの判定）
- `kanna_run.py`：回の予算の帳簿（`--round-budget`）、流した版の指紋（`run.json`）
- フック：kanna-distiller が書けるのをスキルの SKILL.md と references だけにする
- eval を 12 件から 15 件に（kanna-loop の呼ばれる・購読が無ければ止まる・予算 0 なら決まった直しだけで止まる）
- kanna-loop の 1b：eval の無いスキルに呼ばれる・呼ばれないのケースを足す（購読が了承の代わり）。台帳は消さずにコミットに含める。古いテストの版の決め打ちでゲートが pr になったときの扱い（初回の fude の回で分かったこと）

## [0.1.0] - 2026-11-26

### 足した

- 最初の版。`kanna_run.py`（命令を tags から組み、ケースごとの費用で見積もり、流して台帳に足す）も入れた。スキル 4 つ（kanna-audit・kanna-eval-design・kanna-eval-run・kanna-tune）、エージェント 3 つ、PreToolUse のフック、`harness_lint.py`（決まり 31 件。`--probe-scaffold` で空振りの grader を探す）と `eval_ledger.py`、eval 11 件（haiku・3 回で 11/11、sonnet・1 回で 11/11。記録は `evals/ledger.jsonl`）
