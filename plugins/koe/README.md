# koe（声）

nok のプラグインを使っていて気づいたこと（呼ばれなかった・違うスキルが呼ばれた・出力がいまいち・こうしてほしい・この使い方は良かった）を、**その場で一言の声として残し**、あとでまとめて**知識・Issue・eval のケース候補**に振り分けるプラグインです。振り分けるたびに知識（回避策・使い方のコツ・既知の不具合）が増え、次に声を残すときには、似た知識の回避策がその場で返ってきます。

## 入れ方

会話の中で：

```
/plugin marketplace add nok-Inc-jp/nok-plugins
/plugin install koe@nok-plugins
```

非公開のリポジトリから入れるときは、GitHub に入れる状態（`gh auth login` など）で実行する。

## 使い方

| 呼び方 | 何をするか |
| --- | --- |
| `/koe:koe [<プラグイン>] <気づいたこと>` | 声を 1 件、手元の受け箱に残す。似た知識があれば回避策を返す（GitHub には書かない） |
| `/koe:koe-review [<プラグイン>]` | 貯まった声を束ね、既知と突き合わせ、行き先を表にして了承を取り、了承された物だけを行う |

ふだんは「今の、FB しておいて」と言うだけで `koe` が呼ばれます。週に 1 回くらい `/koe:koe-review` を回します。

```
（konomi で LP を頼んだのに素の Claude が作った）
> 今の、konomi が呼ばれなかったから FB しておいて
(・ω・)ノ 声を残しました：v-20261203-001（konomi・呼ばれない）
既知かも：K-001「LP を作って」で konomi が呼ばれない → 回避：/konomi:konomi と直接呼ぶ

（週末）
> /koe:koe-review
| # | プラグイン | 束の要約 | 声 | 既知 | 行き先 |
| 1 | konomi | 「LP を作って」で呼ばれない | 3 件 | K-001 | 既知に声を足す＋Issue＋eval 候補 |
どの行を進めますか？
```

## 仕組み（MAPE-K）

自己適応システムの MAPE-K の輪（Monitor・Analyze・Plan・Execute を、共有の Knowledge の上で回す）に合わせてある。

```
        ┌──────────────── K：知識（knowledge/<プラグイン>.jsonl）────────────────┐
        │  既知の不具合・回避策・使い方のコツ・直さない理由・Issue・eval 候補       │
        └──▲──────────────▲──────────────────▲──────────────────▲─────────────┘
           │ 似た知識を返す │ 既知と突き合わせる  │ 知識を足す・閉じる │ Issue の状態
  M：見る ─┴─► A：分ける ──┴──► P：決める ───────┴──► E：行う ────────┴──► 直った？
  /koe:koe     koe-review        表にして了承を取る     知識・Issue・        （kanna が直し、
  受け箱へ     束ねる・数える                           eval 候補・捨てる     次の回で閉じる）
```

| 段 | 受け持ち | 何が増えるか |
| --- | --- | --- |
| M（見る） | `koe` | 受け箱の声。似た知識があれば、その場で回避策が返る |
| A（分ける） | `koe-review` の 1〜3 | 同じ趣旨の声の束と、その数 |
| P（決める） | `koe-review` の 4 | 行き先の表（人が了承する） |
| E（行う） | `koe-review` の 5 | 知識・Issue・eval のケース候補。直すのは kanna（`/kanna:kanna-eval-design` → `kanna-eval-run` → `kanna-tune`、定期の `kanna-loop`） |
| K（知識） | `scripts/koe.py` | 回すたびに増える。閉じた後に同じ声が来たら開き直す |

「呼ばれない」「誤って呼ばれる」の声は、そのまま kanna の eval のケース（呼ばれる・呼ばれない）の候補になる。直ったかどうかを、モデルの読みでなく eval の数で確かめられる。

## 置き場所

受け箱と知識は、次の順で決まる 1 つのフォルダに置く（`KOE_HOME`）。

1. 環境変数 `KOE_HOME`
2. 作業フォルダの `./.koe/`（あれば。プロジェクトごとに分けたいとき）
3. `~/.koe/`

```
~/.koe/
├── inbox.jsonl              # 声（受け箱）。状態：new → known / filed / dropped
└── knowledge/<プラグイン>.jsonl  # 知識。状態：open → resolved / wontfix
```

### チームで知識を分け合う

知識はチームのリポジトリ [nok-Inc-jp/nok-koe-knowledge](https://github.com/nok-Inc-jp/nok-koe-knowledge)（非公開）で分け合う。受け箱（`inbox.jsonl`）はそのリポジトリの `.gitignore` に入っていて、各自の手元に残る。

1. 手元に写す：`git clone https://github.com/nok-Inc-jp/nok-koe-knowledge ~/nok-koe-knowledge`
2. `~/.claude/settings.json` の `env` に足す（Claude Code が流す命令に渡る）：`"env": { "KOE_HOME": "~/nok-koe-knowledge" }`
3. あとはふだんどおり。`/koe:koe` は手元の知識だけを読み、外へは何も送らない。`/koe:koe-review` が回の始めに取り込み（`git pull`）、了承された行を行った後に `knowledge/` だけをコミットして push する。

知識の id は `K-<日付>-<乱数 4 桁>`（例：`K-20261205-a3f9`）なので、何人かが同じ日に足してもぶつからない。同じ知識を 2 人が直して両方の行が残っても（リポジトリは `knowledge/*.jsonl` を union で merge する）、`updated` の新しい方が使われる。

## 中身

| 種類 | 名前 | 役目 |
| --- | --- | --- |
| スキル | `koe` | 声を 1 件残す（M） |
| スキル | `koe-review` | 束ねて振り分け、知識を育てる（A→P→E→K） |
| 道具 | `scripts/koe.py` | 受け箱と知識の読み書き（`add`・`list`・`stats`・`mark`・`know-add`・`know-update`・`know-show`・`search`・`home`） |

## 動かすもの・送るもの

- 手元で動かす物：`scripts/koe.py`（Python 3 の標準ライブラリだけ）。`KOE_HOME` の中の JSONL を読み書きする。
- 外へ送る物：`koe` は何も送らない。`koe-review` は、置き場所が git のリポジトリなら、回の始めに取り込み（`git pull`）、了承された行を行った後に `knowledge/` を push する（送り先はそのリポジトリ）。また、了承された行だけ、`gh api` でそのプラグインのリポジトリ（`plugin.json` の `repository`）に Issue を作り、Issue の状態を読む（送り先は api.github.com、中身は束の要約・例・数）。
- 秘密（API キーなど）は受け取らない。声と Issue に秘密やお客さまの情報を書かないよう、スキルが伏せる。

## 版と更新

版は `.claude-plugin/plugin.json` の `version` で決まる。版を上げない限り、入れた人に更新は届かない。変えたことは `CHANGELOG.md` に書く。

## ライセンス

`.claude-plugin/plugin.json` の `license` と `LICENSE` を見る。
