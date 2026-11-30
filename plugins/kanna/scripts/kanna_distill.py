#!/usr/bin/env python3
"""上位のモデル（teacher）が通り、下位のモデル（student）が落ちた回を並べて、教えを 1 つ書くための材料を作る。

ranbiki（スキルの蒸留）の考え方を、プラグインの eval のケースに当てる。同じケースを teacher と student で
--keep-temp つきで流した結果を受け取り、ケースごとに：
  - student が落ちた回の、道具の呼び順・最後の返事・落ちた grader
  - teacher が通った回の、道具の呼び順・最後の返事
を並べる。材料を読んで「student に足りなかった解き方」を 1 行の教えにするのは kanna-distiller の役目で、
教えを入れた版が本当に効いたかは kanna_ab.py が決める（ここでは何も判定しない）。

使い方:
  python3 kanna_distill.py gaps <teacher の result.json> <student の result.json>        # 差のあるケースを出す
  python3 kanna_distill.py material <teacher の result.json> <student の result.json> --case 名前 --out 材料.md

終わりの値: 0 = 差のあるケースがある（gaps）・材料を書いた（material）。1 = 差のあるケースが無い。2 = 使い方の誤り。
標準ライブラリだけで動く。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import kanna_replay  # noqa: E402

MAX_MSG = 1800       # 最後の返事は、頭からこの字数まで（材料を読む側の量を抑える）
MAX_TOOLS = 25


def load(p: Path) -> dict:
    return json.loads(p.read_text(encoding="utf-8"))


def by_case(result: dict) -> dict[str, dict]:
    return {str(c.get("name")): c for c in result.get("cases") or []}


def passed(run: dict) -> bool:
    return float(run.get("score") or 0) >= 1 - 1e-9 and not run.get("error")


def gaps(teacher: dict, student: dict) -> list[dict]:
    """teacher の通る率が student より高いケース（教えの候補）。"""
    t, s = by_case(teacher), by_case(student)
    out = []
    for name in sorted(set(t) & set(s)):
        tr = (t[name].get("arms") or {}).get("with") or []
        sr = (s[name].get("arms") or {}).get("with") or []
        if not tr or not sr:
            continue
        tk, sk = sum(passed(r) for r in tr), sum(passed(r) for r in sr)
        if tk / len(tr) > sk / len(sr):
            out.append({"case": name, "teacher": f"{tk}/{len(tr)}", "student": f"{sk}/{len(sr)}",
                        "gap": round(tk / len(tr) - sk / len(sr), 3)})
    return sorted(out, key=lambda x: -x["gap"])


def describe(run: dict) -> str:
    tp = Path(str(run.get("tracePath") or ""))
    if not tp.is_file():
        return "（trace が無い。--keep-temp で流した回だけ読める）"
    ev = kanna_replay.read_trace(tp)
    calls = kanna_replay.tool_calls(ev)
    seq = " → ".join(f"{n}" + (f"({json.loads(i).get('skill', '')})" if n == "Skill" else "") for n, i in calls[:MAX_TOOLS])
    msg = kanna_replay.last_message(ev)[:MAX_MSG]
    failed = [f"- {g.get('name')}：{str(g.get('explanation') or '')[:200]}" for g in run.get("graders") or [] if not g.get("passed")]
    lines = [f"道具の呼び順：{seq or '（なし）'}", ""]
    if failed:
        lines += ["落ちた grader：", *failed, ""]
    lines += ["最後の返事（頭から）：", "", "```", msg, "```"]
    return "\n".join(lines)


def material(teacher: dict, student: dict, case: str, plugin: Path | None) -> str:
    t, s = by_case(teacher), by_case(student)
    if case not in t or case not in s:
        raise SystemExit(f"{case} が、teacher か student の結果に無い")
    tc, sc = t[case], s[case]
    prompt = str(sc.get("promptMarkdown") or tc.get("promptMarkdown") or "")
    t_ok = [r for r in (tc.get("arms") or {}).get("with") or [] if passed(r)]
    s_ng = [r for r in (sc.get("arms") or {}).get("with") or [] if not passed(r)]
    out = [f"# 蒸留の材料：{case}", "",
           "teacher（上位のモデル）が通り、student（下位のモデル）が落ちた回を並べる。ここから、student に足りなかった"
           "**解き方**を 1 つだけ選び、スキルの本文に入れる教え（1〜2 文）にする。答えそのもの・このケースにだけ効く文"
           "（依頼文の言い回しの写し）は書かない。", "",
           "## ケース", "", "```", prompt.strip(), "```", "",
           f"## student が落ちた回（{len(s_ng)} 回）", ""]
    for i, r in enumerate(s_ng[:3], 1):
        out += [f"### student {i}", "", describe(r), ""]
    out += [f"## teacher が通った回（{len(t_ok)} 回）", ""]
    for i, r in enumerate(t_ok[:2], 1):
        out += [f"### teacher {i}", "", describe(r), ""]
    if plugin:
        out += ["## このプラグインのスキル", ""]
        for sk in sorted(Path(plugin).glob("skills/*/SKILL.md")):
            out.append(f"- `{sk.relative_to(plugin).as_posix()}`")
        out.append("")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("gaps")
    g.add_argument("teacher", type=Path)
    g.add_argument("student", type=Path)
    g.add_argument("--json", action="store_true")
    m = sub.add_parser("material")
    m.add_argument("teacher", type=Path)
    m.add_argument("student", type=Path)
    m.add_argument("--case", required=True)
    m.add_argument("--plugin", type=Path)
    m.add_argument("--out", type=Path, required=True)
    try:
        a = ap.parse_args(argv)
        teacher, student = load(a.teacher), load(a.student)
    except (SystemExit, OSError, json.JSONDecodeError) as e:
        print(e, file=sys.stderr)
        return 2
    if a.cmd == "gaps":
        rows = gaps(teacher, student)
        if a.json:
            print(json.dumps(rows, ensure_ascii=False, indent=2))
        else:
            print("teacher が通り student が落ちるケースは無い" if not rows else
                  "\n".join(f"- {r['case']}：teacher {r['teacher']} ／ student {r['student']}" for r in rows))
        return 0 if rows else 1
    try:
        text = material(teacher, student, a.case, a.plugin)
    except SystemExit as e:
        print(e, file=sys.stderr)
        return 2
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(text, encoding="utf-8")
    print(f"材料：{a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
