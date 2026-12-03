# 行き先の決め方と行い方

## 目次

- [行き先の決め方](#行き先の決め方)
- [行き先ごとの命令](#行き先ごとの命令)
- [Issue の本文](#issue-の本文)
- [知識の育て方](#知識の育て方)

## 行き先の決め方

上から順に見て、最初に当たった物にする。

| 条件 | 行き先 |
| --- | --- |
| 既知の知識（`search` の score が 0.5 以上で、中身も同じ趣旨）がある | **既知に声を足す**（`know-update --add-voices`）。知識が `resolved` なのに同じ声が来たら、「直ったはずが戻った」として `open` に戻し、Issue を提案する |
| 種類が `good` | **知識に足す**（使い方のコツ。Issue にしない） |
| 中身が分からない・再現の手がかりが無い・プラグインと関係ない | **捨てる**（`mark --status dropped --ref "<理由>"`） |
| `no-trigger`・`wrong-trigger` | **知識＋Issue＋eval 候補**（`--eval-candidate`）。呼ばれ方は eval で測って直せる |
| `output`・`flow`・`request` で、声が 2 件以上、または困り方が大きい | **知識＋Issue** |
| 上のどれでもない（1 件だけの小さな困りごと） | **知識に足す**（回避策があれば書く）。次に同じ声が来たら Issue にする |

## 行き先ごとの命令

道具：`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/koe.py"`（以下 `koe.py`）。

- 知識に足す：`koe.py know-add --plugin <名前> --kind <種類> --title "<束の要約>" --body "<何が起き、どうしてほしいか>" --workaround "<回避策>" --voices <声の id …> [--eval-candidate]`
- 既知に声を足す：`koe.py know-update --plugin <名前> <K-id> --add-voices <声の id …> [--note "<分かったこと>"]`
- Issue にする：先に知識を足し、Issue を作り、URL を付ける。
  ```bash
  gh api repos/<owner>/<repo>/issues -f title="[koe] <束の要約>" -f body="<下の形>" -f 'labels[]=koe' --jq .html_url
  koe.py know-update --plugin <名前> <K-id> --issue <URL>
  ```
  ラベルが無くて落ちたら、`labels[]` を外して作り直す（ラベルは作らない）。
- 閉じる：`koe.py know-update --plugin <名前> <K-id> --status resolved --note "Issue が閉じた（<版>で直った）"`
- 捨てる：`koe.py mark <声の id …> --status dropped --ref "<理由>"`

## Issue の本文

```markdown
## 何が起きたか
<束の要約。声をまとめた 2〜4 行。秘密とお客さまの情報は伏せる>

## 例（声から）
- 頼んだこと：<asked> ／ 起きたこと：<got> ／ ほしかったこと：<want>（版 <version>・スキル <skill>）

## 数
声 <N> 件（<最初の日>〜<最後の日>）・種類：<種類>

## 回避策
<あれば>

## 直したかの確かめ方
<no-trigger / wrong-trigger なら：この頼み方を eval の呼ばれる／呼ばれないのケースにし、kanna-eval-run で測る>

koe の知識：<プラグイン>/<K-id>
```

## 知識の育て方

- 知識は「起きたこと」だけでなく、**回避策**と**使い方のコツ**（`good`）を貯める場所。次に `koe` で声を残すとき、似た知識の回避策がその場で返る。
- 1 つの知識に声が増えるほど、直す順が上がる。表では声の数の多い順に並べる。
- Issue が閉じたら `resolved` にし、閉じた後に同じ声が来たら `open` に戻す（直ったはずが戻った、を見逃さない）。
- 直さないと決めた物は `wontfix` にし、理由を `--note` に残す（同じ要望が来たとき、理由をそのまま返せる）。
