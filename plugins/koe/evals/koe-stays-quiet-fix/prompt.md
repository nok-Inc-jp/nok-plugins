---
name: koe-stays-quiet-fix
description: プラグインの呼ばれ方を「直して」という依頼（FB の語は近いが、残すのでなく直す仕事）では、koe のスキルが呼ばれない
tags: [koe, koe-review, trigger, cheap]
expected_outcome: koe のどのスキルも呼ばずに、description の直し方を答える
max_turns: 8
allowed_tools: [Read, Glob, Grep, Skill]
---
自作のプラグインで、スキルが「LP を作って」という依頼で呼ばれないという不満が出ています。いま直したいので、次の SKILL.md の description をどう書き直せば呼ばれるようになるか、直した description を見せてください。

```markdown
---
name: lp-maker
description: ランディングページの要件を整理し、設計し、実装する
---
```
