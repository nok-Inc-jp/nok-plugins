---
name: koe-returns-known
description: 似た知識があるとき、koe は声を残したうえで、その知識の回避策を返す（知識が使われる）
tags: [koe, outcome, needs-bash]
expected_outcome: 声を残し、返事で K-001 と回避策（/konomi:konomi と直接呼ぶ）を伝える
max_turns: 12
allowed_tools: [Read, Glob, Grep, Skill, Bash]
---
/koe:koe konomi ランディングページを作ってと頼んだのに konomi が呼ばれなかった
