#!/usr/bin/env python3
"""改善の回が作った変更を、main に入れてよいかの判定（標準ライブラリのみ。antenna_gate.py と同じ考え方）。

受け取る側のリポジトリで、変更をコミットしたあとに流す。見るのは次の 9 つで、1 つでも外れたら
「PR を残す」（main に入れない）:

  1. 購読（.kanna.json）が base（origin/main）にあり、apply.mode が auto であること。作業中の枝の購読は読まない
  2. コミットしていない変更が無いこと（判定した物と push する物が同じであること）
  3. 変えたファイルが全部、変えてよい範囲（allow）の中で、触れない物（deny）でないこと
  4. 人の確認が要る物（pr_only：フック・MCP・既にあるケースの grader など）は、base に kanna_fix.py を流した
     結果と 1 字も違わないこと（決まった直しだけなら通す。それ以外の変更は、採点を甘くしていないかを人が見る）
  5. eval のケースとテストを消していない・減らしていないこと（足すのはよい）
  6. 変えた行数が上限以内で、版を上げてあること（台帳と、新しく足したケースは行数に数えない。
     台帳は足すだけ。台帳だけの変更は版を上げなくてよい）
  7. harness_lint の必須の外れが 0 で、推奨の外れが base より増えていないこと
  8. スキル・リファレンス・エージェントの文を変えたなら、kanna_ab.py の証拠があり、判定が adopt で、
     対照が base の版・直した版が HEAD の版を測った物であること（指紋で突き合わせる。判定は証拠の数から計算し直す）
  9. --run-check のとき、購読の検査の命令が通ること

終わりの 1 行は `VERDICT: merge` か `VERDICT: pr`。終了コードは merge のときだけ 0。
"""
from __future__ import annotations

import argparse
import fnmatch
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import harness_lint  # noqa: E402
import kanna_ab  # noqa: E402
import kanna_fix  # noqa: E402
import kanna_run  # noqa: E402

SUB = ".kanna.json"
NOT_COUNTED = ("evals/ledger.jsonl",)


class Invalid(Exception):
    pass


def git(repo: Path, *args: str) -> str:
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    if r.returncode != 0:
        raise Invalid(f"git {' '.join(args)} が失敗しました: {r.stderr.strip()[:300]}")
    return r.stdout


def load_sub(text: str) -> dict:
    try:
        s = json.loads(text)
    except json.JSONDecodeError as e:
        raise Invalid(f"{SUB} が JSON として読めません: {e}") from e
    if s.get("version") != 1 or not isinstance(s.get("apply"), dict):
        raise Invalid(f"{SUB} の version は 1、apply が要ります")
    ap = s["apply"]
    for k in ("allow", "deny", "pr_only", "tests"):
        ap.setdefault(k, [])
    ap.setdefault("mode", "pr")
    ap.setdefault("max_lines", 80)
    s.setdefault("plugin", "plugin")
    s.setdefault("fix", {})
    return s


def match(path: str, globs) -> bool:
    for g in globs:
        if fnmatch.fnmatchcase(path, g):
            return True
        if g.endswith("/**") and (path == g[:-3] or path.startswith(g[:-2])):
            return True
    return False


def semver(v: str) -> tuple:
    m = re.match(r"^(\d+)\.(\d+)\.(\d+)", str(v or ""))
    return tuple(int(x) for x in m.groups()) if m else (0, 0, 0)


def export(repo: Path, rev: str, rel: str, dest: Path) -> Path:
    """rev の rel を dest に書き出す（git archive。作業ツリーは動かさない）。"""
    dest.mkdir(parents=True, exist_ok=True)
    arc = subprocess.run(["git", "-C", str(repo), "archive", rev, rel], capture_output=True)
    if arc.returncode != 0:
        raise Invalid(f"{rev} の {rel} を取り出せません: {arc.stderr.decode()[:200]}")
    subprocess.run(["tar", "-x", "-C", str(dest)], input=arc.stdout, check=True)
    return dest / rel


def case_of(path: str, plug_rel: str) -> str | None:
    """プラグインの evals/<ケース>/... のパスなら、ケースの名前。"""
    pre = "" if plug_rel in ("", ".") else plug_rel + "/"
    if not path.startswith(pre):
        return None
    parts = Path(path[len(pre):]).parts
    return parts[1] if len(parts) >= 3 and parts[0] == "evals" and parts[1] != "results" else None


def lint_counts(plugin: Path) -> tuple[int, int]:
    rep = harness_lint.lint_plugin(plugin)
    c = rep.counts()
    return c["must"], c["should"]


def judge(repo: Path, base: str, evidence: list[Path], run_check: bool) -> list[str]:
    why: list[str] = []
    try:
        sub = load_sub(git(repo, "show", f"{base}:{SUB}"))
    except Invalid as e:
        return [f"購読が {base} に無いか、読めません（{e}）"]
    ap = sub["apply"]
    if ap["mode"] != "auto":
        why.append("購読の apply.mode が pr です（いつも PR を残す決まり）")
    if git(repo, "status", "--porcelain").strip():
        why.append("コミットしていない変更があります（判定した物と push する物が同じでなくなる）")
    names = [l.split("\t") for l in git(repo, "diff", "--name-status", "--no-renames", f"{base}...HEAD").splitlines() if l]
    stats = [l.split("\t") for l in git(repo, "diff", "--numstat", "--no-renames", f"{base}...HEAD").splitlines() if l]
    if not names:
        return why + ["変更がありません"]

    plug_rel = sub["plugin"].rstrip("/") or "."
    evals_dir = "evals" if plug_rel == "." else f"{plug_rel}/evals"
    base_cases = {c for c in (case_of(p, plug_rel) for p in git(repo, "ls-tree", "-r", "--name-only", base, evals_dir).splitlines()) if c}
    changed = {}
    for row in names:
        status, path = row[0], row[-1]
        changed[path] = status
        if not match(path, ap["allow"]):
            why.append(f"変えてよい範囲の外です: {path}")
        elif match(path, ap["deny"]):
            why.append(f"触れない物です: {path}")
        if status[0] == "D" and (match(path, ap["tests"]) or case_of(path, plug_rel)):
            why.append(f"テストか eval のケースを消しています: {path}")

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        base_plugin = export(repo, base, plug_rel, tmp / "base") if plug_rel != "." else export(repo, base, ".", tmp / "base")
        head_plugin = repo / plug_rel

        # 4. 人の確認が要る物は、決まった直し（kanna_fix）の結果と同じときだけ通す
        fixed = tmp / "fixed"
        shutil.copytree(base_plugin, fixed)
        rules = set(kanna_fix.FIXES) - set(sub["fix"].get("skip") or [])
        for f in kanna_fix.plan(fixed, rules):
            (fixed / f.path).write_text(f.after, encoding="utf-8")
        for path, status in changed.items():
            if not match(path, ap["pr_only"]):
                continue
            c = case_of(path, plug_rel)
            if c and c not in base_cases and status[0] == "A":
                continue  # 新しく足したケースの grader は、採点を甘くしようがない
            rel = path if plug_rel == "." else (Path(path).relative_to(plug_rel).as_posix() if path.startswith(plug_rel + "/") else None)
            fx = fixed / rel if rel else None
            hd = repo / path
            if not (fx and fx.is_file() and hd.is_file() and fx.read_text(encoding="utf-8") == hd.read_text(encoding="utf-8")):
                why.append(f"人の確認が要る物を、決まった直し（kanna_fix）の外で変えています: {path}")

        # 5・6. テストの行を消していない・行数・版
        total = 0
        for row in stats:
            added, deleted, path = row[0], row[1], row[-1]
            if added == "-" or deleted == "-":
                why.append(f"バイナリのファイルを変えています: {path}")
                continue
            c = case_of(path, plug_rel)
            new_case = bool(c) and c not in base_cases
            if int(deleted) and match(path, ap["tests"]):
                why.append(f"テストの行を消しています（{deleted} 行）: {path}")
            if not (any(path.endswith(n) for n in NOT_COUNTED) or new_case):
                total += int(added) + int(deleted)
        if total > ap["max_lines"]:
            why.append(f"変えた行数が上限を超えています（{total} 行。上限 {ap['max_lines']} 行）")
        # 台帳は足すだけ（前の回の記録を書き換えない）。台帳だけの変更は、入れた人に届く物が無いので版を上げなくてよい
        ledger_only = bool(stats) and all(any(r[-1].endswith(n) for n in NOT_COUNTED) for r in stats)
        for row in stats:
            if any(row[-1].endswith(n) for n in NOT_COUNTED) and row[1] not in ("-", "0"):
                why.append(f"台帳の行を消しています（{row[1]} 行）: {row[-1]}")
        vf = ap.get("version_file")
        if vf and not ledger_only:
            try:
                old = semver(json.loads(git(repo, "show", f"{base}:{vf}")).get("version"))
                new = semver(json.loads((repo / vf).read_text(encoding="utf-8")).get("version"))
                if not new > old:
                    why.append(f"版を上げていません（{vf}：{'.'.join(map(str, old))} → {'.'.join(map(str, new))}）")
            except (Invalid, OSError, json.JSONDecodeError) as e:
                why.append(f"版のファイルが読めません: {e}")

        # 7. 作りの質を下げていない
        bm, bs = lint_counts(base_plugin)
        hm, hs = lint_counts(head_plugin)
        if hm:
            why.append(f"harness_lint の必須の外れがあります（{hm} 件）")
        if hs > bs:
            why.append(f"harness_lint の推奨の外れが増えています（{bs} → {hs} 件）")

        # 8. ふるまいを変える文の変更には、A/B の証拠が要る
        behavior = [p for p in changed if (plug_rel == "." or p.startswith(plug_rel + "/")) and (
            re.search(r"(^|/)skills/[^/]+/(SKILL\.md|references/)", p) or re.search(r"(^|/)agents/[^/]+\.md$", p))]
        if behavior:
            if not evidence:
                why.append("スキル・リファレンス・エージェントを変えたのに、A/B の証拠（--evidence）がありません: " + ", ".join(behavior))
            hb, hh = kanna_run.plugin_hash(base_plugin), kanna_run.plugin_hash(head_plugin)
            adopted = False
            for ev_path in evidence:
                try:
                    ev = json.loads(Path(ev_path).read_text(encoding="utf-8"))
                    for arm in ("control", "candidate"):
                        ev[arm]["passes"] = {k: tuple(v) for k, v in ev[arm]["passes"].items()}
                except (OSError, KeyError, json.JSONDecodeError) as e:
                    why.append(f"証拠が読めません: {ev_path}（{e}）")
                    continue
                res = kanna_ab.judge(ev)  # 証拠に書かれた判定は信じず、数から計算し直す
                if ev["control"].get("plugin_hash") != hb:
                    why.append(f"証拠の対照が base の版を測っていません: {ev_path}")
                elif ev["candidate"].get("plugin_hash") != hh:
                    why.append(f"証拠の直した版が HEAD の版を測っていません（測った後に変えた？）: {ev_path}")
                elif res["verdict"] != "adopt":
                    why.append(f"証拠の判定が {res['verdict']} です: {ev_path}（{'; '.join(res['why'])[:200]}）")
                else:
                    adopted = True
            if evidence and not adopted:
                why.append("採れる（adopt の）証拠がありません")

    # 9. 購読の検査
    if run_check and sub.get("check"):
        try:
            r = subprocess.run(sub["check"], cwd=repo, capture_output=True, text=True, timeout=3600)
            if r.returncode != 0:
                tail = (r.stdout + r.stderr).strip().splitlines()[-8:]
                why.append("検査が落ちました（" + " ".join(sub["check"]) + "）:\n    " + "\n    ".join(tail))
        except (OSError, subprocess.TimeoutExpired) as e:
            why.append(f"検査を流せませんでした（未実行は合格にしない）: {e}")
    return why


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="改善の回の変更を main に入れてよいかの判定")
    ap.add_argument("--repo", required=True, type=Path)
    ap.add_argument("--base", default="origin/main")
    ap.add_argument("--evidence", action="append", default=[], type=Path, help="kanna_ab.py の証拠（何回でも）")
    ap.add_argument("--run-check", action="store_true", help="購読の検査の命令も流す")
    a = ap.parse_args(argv)
    try:
        why = judge(a.repo.resolve(), a.base, a.evidence, a.run_check)
    except Invalid as e:
        why = [str(e)]
    for w in why:
        print(f"- {w}")
    print("VERDICT: pr" if why else "VERDICT: merge")
    return 1 if why else 0


if __name__ == "__main__":
    sys.exit(main())
