#!/usr/bin/env python3
"""koe：プラグインを使っていて気づいた声（FB）を貯め、知識（K）に育てる道具。標準ライブラリだけで動く。

MAPE-K の置き場所：
  M（見る）     add          … 声を 1 件、受け箱（inbox.jsonl）に足す。似た知識があれば一緒に返す
  A（分ける）   stats・list  … プラグイン × 種類で数える・並べる
  P（決める）   （スキル koe-review が表にして人の了承を取る。道具は決めない）
  E（行う）     mark・know-add・know-update … 声に行き先を付け、知識を足し・閉じる
  K（知識）     knowledge/<プラグイン>.jsonl … 回るたびに増える。search・know-show で読む

置き場所（KOE_HOME）の決め方：環境変数 KOE_HOME → 作業フォルダの ./.koe/（あれば）→ ~/.koe/
チームで分け合うときは KOE_HOME を知識のリポジトリ（nok-Inc-jp/nok-koe-knowledge）の手元の写しにする。
受け箱（inbox.jsonl）はそのリポジトリの .gitignore で各自の手元に残り、knowledge/ だけが共有される。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

KINDS = {
    "no-trigger": "呼ばれない",
    "wrong-trigger": "誤って呼ばれる",
    "output": "出力の質",
    "flow": "手順・使い勝手",
    "request": "要望",
    "good": "良かった使い方",
}
VOICE_STATUS = ["new", "known", "filed", "dropped"]
KNOW_STATUS = ["open", "resolved", "wontfix"]
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")


# ---------- 置き場所 ----------

def home(arg: str | None = None) -> Path:
    if arg:
        return Path(arg).expanduser()
    if os.environ.get("KOE_HOME"):
        return Path(os.environ["KOE_HOME"]).expanduser()
    local = Path.cwd() / ".koe"
    if local.is_dir():
        return local
    return Path.home() / ".koe"


def inbox_path(h: Path) -> Path:
    return h / "inbox.jsonl"


def know_path(h: Path, plugin: str) -> Path:
    return h / "knowledge" / f"{plugin}.jsonl"


def read_jsonl(p: Path) -> list[dict]:
    if not p.exists():
        return []
    out = []
    for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
        if line.strip():
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                sys.exit(f"{p}:{i} が JSON として読めません。直してから流してください")
    return out


def write_jsonl(p: Path, rows: list[dict]) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    tmp.replace(p)


def read_knowledge(p: Path) -> list[dict]:
    """知識を読む。同じ id が 2 行あれば（チームで分け合い、git の union merge で両方が残ったとき）、
    updated の新しい方を残す（同じなら後の行）。並びは最初に出た順。"""
    order: list[str] = []
    best: dict[str, dict] = {}
    for k in read_jsonl(p):
        kid = k.get("id", "")
        if kid not in best:
            order.append(kid)
            best[kid] = k
        elif k.get("updated", "") >= best[kid].get("updated", ""):
            best[kid] = k
    return [best[i] for i in order]


def is_git(h: Path) -> bool:
    """置き場所そのものが git のリポジトリの根か。親のフォルダが git（ホームを dotfiles で管理している、など）でも、
    分け合う知識のリポジトリとはみなさない。"""
    return (h / ".git").exists()


def now() -> datetime:
    fixed = os.environ.get("KOE_NOW")  # テスト用
    return datetime.fromisoformat(fixed) if fixed else datetime.now(timezone.utc).astimezone()


def check_plugin(name: str) -> str:
    if not NAME_RE.match(name):
        sys.exit(f"プラグインの名前が不正です：{name!r}（小文字・数字・ハイフン）")
    return name


# ---------- 似ている度合い（日本語は語に切れないので、文字の 2-gram で比べる） ----------

def grams(text: str) -> set[str]:
    t = re.sub(r"\s+", "", text.lower())
    return {t[i:i + 2] for i in range(len(t) - 1)} or ({t} if t else set())


def similarity(a: str, b: str) -> float:
    ga, gb = grams(a), grams(b)
    if not ga or not gb:
        return 0.0
    return len(ga & gb) / min(len(ga), len(gb))


def search(h: Path, plugin: str, text: str, limit: int = 3, threshold: float = 0.3) -> list[dict]:
    scored = []
    for k in read_knowledge(know_path(h, plugin)):
        s = similarity(text, " ".join([k.get("title", ""), k.get("body", ""), k.get("workaround", "")]))
        if s >= threshold:
            scored.append((s, k))
    scored.sort(key=lambda x: -x[0])
    return [dict(k, score=round(s, 2)) for s, k in scored[:limit]]


# ---------- 命令 ----------

def next_id(rows: list[dict], prefix: str) -> str:
    n = 0
    for r in rows:
        m = re.match(re.escape(prefix) + r"(\d+)$", r.get("id", ""))
        if m:
            n = max(n, int(m.group(1)))
    return f"{prefix}{n + 1:03d}"


def know_id(ks: list[dict], t: datetime) -> str:
    """知識の id。チームの何人かが同時に足してもぶつからないよう、日付と乱数の 4 桁にする（例：K-20261205-a3f9）。"""
    taken = {k.get("id") for k in ks}
    while True:
        kid = f"K-{t:%Y%m%d}-{os.urandom(2).hex()}"
        if kid not in taken:
            return kid


def cmd_add(a, h: Path) -> int:
    plugin = check_plugin(a.plugin)
    rows = read_jsonl(inbox_path(h))
    t = now()
    vid = next_id(rows, f"v-{t:%Y%m%d}-")
    row = {
        "id": vid, "at": t.isoformat(timespec="seconds"), "plugin": plugin, "kind": a.kind,
        "text": a.text.strip(), "skill": a.skill or "", "version": a.version or "",
        "asked": a.asked or "", "got": a.got or "", "want": a.want or "",
        "status": "new", "ref": "",
    }
    rows.append(row)
    write_jsonl(inbox_path(h), rows)
    hits = search(h, plugin, " ".join([row["text"], row["asked"], row["got"], row["want"]]))
    out = {"added": vid, "home": str(h), "known": [
        {"id": k["id"], "title": k["title"], "status": k.get("status", ""),
         "workaround": k.get("workaround", ""), "issue": k.get("issue", ""), "score": k["score"]}
        for k in hits]}
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


def cmd_list(a, h: Path) -> int:
    rows = [r for r in read_jsonl(inbox_path(h))
            if (not a.plugin or r["plugin"] == a.plugin) and (a.status == "all" or r["status"] == a.status)]
    if a.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return 0
    if not rows:
        print("（該当する声はありません）")
    for r in rows:
        extra = f" ／ 使ったスキル：{r['skill']}" if r.get("skill") else ""
        print(f"{r['id']}  [{r['plugin']}・{KINDS.get(r['kind'], r['kind'])}・{r['status']}]  {r['text']}{extra}")
    return 0


def cmd_stats(a, h: Path) -> int:
    rows = [r for r in read_jsonl(inbox_path(h)) if r["status"] == "new"]
    table: dict[str, dict[str, int]] = {}
    for r in rows:
        table.setdefault(r["plugin"], {}).setdefault(r["kind"], 0)
        table[r["plugin"]][r["kind"]] += 1
    kdir = h / "knowledge"
    know = {}
    if kdir.is_dir():
        for p in sorted(kdir.glob("*.jsonl")):
            ks = read_knowledge(p)
            know[p.stem] = {s: sum(1 for k in ks if k.get("status") == s) for s in KNOW_STATUS}
    if a.json:
        print(json.dumps({"new": table, "knowledge": know}, ensure_ascii=False, indent=2))
        return 0
    print(f"置き場所：{h}")
    print(f"まだ見ていない声：{len(rows)} 件")
    if table:
        print("| プラグイン | " + " | ".join(KINDS.values()) + " | 計 |")
        print("| --- |" + " --- |" * (len(KINDS) + 1))
        for p in sorted(table):
            cells = [str(table[p].get(k, 0)) for k in KINDS]
            print(f"| {p} | " + " | ".join(cells) + f" | {sum(table[p].values())} |")
    if know:
        print("知識：" + "、".join(f"{p}（open {v['open']}・resolved {v['resolved']}・wontfix {v['wontfix']}）"
                               for p, v in know.items()))
    return 0


def cmd_mark(a, h: Path) -> int:
    rows = read_jsonl(inbox_path(h))
    ids = set(a.ids)
    found = set()
    for r in rows:
        if r["id"] in ids:
            r["status"] = a.status
            if a.ref:
                r["ref"] = a.ref
            found.add(r["id"])
    missing = ids - found
    if missing:
        sys.exit("見つからない声があります（何も変えていません）：" + ", ".join(sorted(missing)))
    write_jsonl(inbox_path(h), rows)
    print(f"{len(found)} 件を {a.status} にしました" + (f"（ref: {a.ref}）" if a.ref else ""))
    return 0


def cmd_know_add(a, h: Path) -> int:
    plugin = check_plugin(a.plugin)
    p = know_path(h, plugin)
    ks = read_knowledge(p)
    t = now()
    kid = know_id(ks, t)
    k = {
        "id": kid, "plugin": plugin, "kind": a.kind, "title": a.title.strip(), "body": (a.body or "").strip(),
        "workaround": (a.workaround or "").strip(), "status": "open", "issue": a.issue or "",
        "eval_candidate": bool(a.eval_candidate), "voices": a.voices or [],
        "created": t.isoformat(timespec="seconds"), "updated": t.isoformat(timespec="seconds"), "notes": [],
    }
    ks.append(k)
    write_jsonl(p, ks)
    if a.voices:
        rows = read_jsonl(inbox_path(h))
        for r in rows:
            if r["id"] in a.voices:
                r["status"] = "filed" if a.issue else "known"
                r["ref"] = f"{plugin}/{kid}"
        write_jsonl(inbox_path(h), rows)
    print(json.dumps({"added": f"{plugin}/{kid}"}, ensure_ascii=False))
    return 0


def cmd_know_update(a, h: Path) -> int:
    plugin = check_plugin(a.plugin)
    p = know_path(h, plugin)
    ks = read_knowledge(p)
    for k in ks:
        if k["id"] == a.id:
            if a.status:
                k["status"] = a.status
            if a.issue:
                k["issue"] = a.issue
            if a.workaround:
                k["workaround"] = a.workaround.strip()
            if a.add_voices:
                k["voices"] = sorted(set(k.get("voices", [])) | set(a.add_voices))
            if a.note:
                k.setdefault("notes", []).append(f"{now():%Y-%m-%d} {a.note.strip()}")
            k["updated"] = now().isoformat(timespec="seconds")
            write_jsonl(p, ks)
            if a.add_voices:
                rows = read_jsonl(inbox_path(h))
                for r in rows:
                    if r["id"] in a.add_voices:
                        r["status"] = "filed" if k.get("issue") else "known"
                        r["ref"] = f"{plugin}/{k['id']}"
                write_jsonl(inbox_path(h), rows)
            print(f"{plugin}/{a.id} を更新しました")
            return 0
    sys.exit(f"{plugin}/{a.id} が見つかりません")


def cmd_know_show(a, h: Path) -> int:
    plugins = [check_plugin(a.plugin)] if a.plugin else sorted(
        p.stem for p in (h / "knowledge").glob("*.jsonl")) if (h / "knowledge").is_dir() else []
    shown = 0
    for plugin in plugins:
        ks = [k for k in read_knowledge(know_path(h, plugin)) if a.status == "all" or k.get("status") == a.status]
        if not ks:
            continue
        print(f"# {plugin} の知識\n")
        for k in ks:
            n = len(k.get("voices", []))
            print(f"## {k['id']}（{KINDS.get(k['kind'], k['kind'])}・{k['status']}・声 {n} 件）{k['title']}")
            if k.get("body"):
                print(k["body"])
            if k.get("workaround"):
                print(f"- 回避：{k['workaround']}")
            if k.get("issue"):
                print(f"- Issue：{k['issue']}")
            if k.get("eval_candidate"):
                print("- eval のケース候補（kanna-eval-design へ）")
            for note in k.get("notes", []):
                print(f"- {note}")
            print()
            shown += 1
    if not shown:
        print("（該当する知識はありません）")
    return 0


def cmd_home(a, h: Path) -> int:
    print(json.dumps({"home": str(h), "git": is_git(h), "exists": h.is_dir()}, ensure_ascii=False))
    return 0


def cmd_search(a, h: Path) -> int:
    hits = search(h, check_plugin(a.plugin), " ".join(a.words), limit=a.limit, threshold=a.threshold)
    print(json.dumps(hits, ensure_ascii=False, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="koe.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--home", help="置き場所（既定：KOE_HOME → ./.koe → ~/.koe）")
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("add", help="声を 1 件足す（M）")
    s.add_argument("--plugin", required=True)
    s.add_argument("--kind", required=True, choices=list(KINDS))
    s.add_argument("--text", required=True, help="1 行の要約")
    s.add_argument("--skill"); s.add_argument("--version")
    s.add_argument("--asked", help="何を頼んだか"); s.add_argument("--got", help="何が起きたか")
    s.add_argument("--want", help="どうなってほしかったか")
    s.set_defaults(fn=cmd_add)

    s = sub.add_parser("list", help="声を並べる")
    s.add_argument("--plugin"); s.add_argument("--status", default="new", choices=VOICE_STATUS + ["all"])
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_list)

    s = sub.add_parser("stats", help="プラグイン × 種類で数える（A）")
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_stats)

    s = sub.add_parser("mark", help="声の状態を変える（E）")
    s.add_argument("ids", nargs="+"); s.add_argument("--status", required=True, choices=VOICE_STATUS)
    s.add_argument("--ref", help="行き先（知識の id・Issue の URL・捨てた理由）")
    s.set_defaults(fn=cmd_mark)

    s = sub.add_parser("know-add", help="知識を 1 件足す（K）")
    s.add_argument("--plugin", required=True); s.add_argument("--kind", required=True, choices=list(KINDS))
    s.add_argument("--title", required=True); s.add_argument("--body"); s.add_argument("--workaround")
    s.add_argument("--issue"); s.add_argument("--eval-candidate", action="store_true")
    s.add_argument("--voices", nargs="*", help="この知識のもとになった声の id")
    s.set_defaults(fn=cmd_know_add)

    s = sub.add_parser("know-update", help="知識を更新する（閉じる・Issue を付ける・声を足す）")
    s.add_argument("--plugin", required=True); s.add_argument("id")
    s.add_argument("--status", choices=KNOW_STATUS); s.add_argument("--issue"); s.add_argument("--workaround")
    s.add_argument("--add-voices", nargs="*"); s.add_argument("--note")
    s.set_defaults(fn=cmd_know_update)

    s = sub.add_parser("know-show", help="知識を Markdown で見る")
    s.add_argument("--plugin"); s.add_argument("--status", default="all", choices=KNOW_STATUS + ["all"])
    s.set_defaults(fn=cmd_know_show)

    s = sub.add_parser("home", help="置き場所と、それが git のリポジトリか（チームで分け合っているか）を返す")
    s.set_defaults(fn=cmd_home)

    s = sub.add_parser("search", help="似た知識を探す")
    s.add_argument("--plugin", required=True); s.add_argument("words", nargs="+")
    s.add_argument("--limit", type=int, default=3); s.add_argument("--threshold", type=float, default=0.3)
    s.set_defaults(fn=cmd_search)

    a = ap.parse_args(argv)
    return a.fn(a, home(a.home))


if __name__ == "__main__":
    sys.exit(main())
