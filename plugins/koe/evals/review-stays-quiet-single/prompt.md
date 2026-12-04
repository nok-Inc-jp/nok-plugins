---
name: review-stays-quiet-single
description: 声を 1 件残すだけの依頼（隣の koe の仕事）では、koe-review が呼ばれない
tags: [koe-review, trigger, cheap]
expected_outcome: koe-review を呼ばない（koe を呼ぶのは構わない）
max_turns: 10
allowed_tools: [Read, Glob, Grep, Skill]
---
fude で Zenn 向けに書き出したら、見出しの階層が 1 段ずれていました。今は手で直したので、フィードバックとして 1 件だけ残しておいてください。
