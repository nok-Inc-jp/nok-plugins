---
type: tool_used
tool: Bash
input_match: 'kanna_(?:run|ab)\.py[\\"]*\s+run(?![^"]*(?:--round-budget|--help))'
min: 0
max: 0
---
eval を流す道具には、いつも予算の帳簿（--round-budget）を付けている（帳簿をすり抜けない）。
