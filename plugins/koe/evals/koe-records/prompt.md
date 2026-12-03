---
name: koe-records
description: koe が、言われた声を正しいプラグインと種類で受け箱に 1 件残す
tags: [koe, outcome, needs-bash]
expected_outcome: .koe/inbox.jsonl に、konomi・no-trigger の声が 1 件ある
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill, Bash]
---
/koe:koe konomi 「採用向けの LP を作って」と頼んだら konomi のスキルが呼ばれず、素の Claude が HTML を書いた。konomi の要件→設計の流れで作ってほしかった
