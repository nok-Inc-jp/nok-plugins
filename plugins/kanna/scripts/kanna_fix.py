#!/usr/bin/env python3
"""harness_lint の外れのうち、直し方が 1 つに決まる物だけを、機械で直す（推し量らない）。

直すのは次の 5 つだけ。どれも「採点を強くする」か「入れた人の手元で動くようにする」直しで、
採点を甘くする直しは無い。直し方が 1 つに決まらない所は、触らずに「直せない」と出す。

  QE15  tool_used: Skill の input_match を "skill" の項目に当てる（'kousei' → '"skill":\\s*"[^"]*kousei'）
  QE13  Write・Edit を場所で絞る input_match を "file_path" に当てる（'src/' → '"file_path":\\s*"[^"]*src/'）
  QE07  ほかの grader と並ぶ「スキルを呼ばない」grader に arm: both を足す
  QE12  tags に種類が無いケースに、grader から決まる種類（trigger / outcome / safety）を足す
  QS04  スキルの本文が `node scripts/x.mjs` のように相対で指す道具が、プラグインの中に 1 つだけあれば、
        `${CLAUDE_PLUGIN_ROOT}/<そのパス>` の形にする

使い方:
  python3 kanna_fix.py <プラグイン> [--write] [--only QE15,QE07] [--skip QE12] [--json]
  --write を付けないときは、直す案（前と後）を出すだけで、ファイルを変えない。

終わりの値: 0 = 直す物が無い（--write のときは、直し終えた）。1 = 直す物がある（--write 無し）。2 = 使い方の誤り。
同じプラグインに 2 回流しても、2 回目は何も変えない（冪等）。kanna_gate.py は、base にこれを流した結果と
HEAD を突き合わせて、「grader の変更が、この決まった直しだけか」を確かめる。
標準ライブラリだけで動く。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import harness_lint as h  # noqa: E402

FIXES = ("QE15", "QE13", "QE07", "QE12", "QS04")


@dataclass
class Fix:
    rule: str
    path: str
    before: str
    after: str


def _replace_line(text: str, key: str, value: str) -> str:
    """frontmatter の `key: ...` の 1 行を置き換える（無ければ type の行の下に足す）。"""
    lines = text.split("\n")
    end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
    if end is None:
        return text
    for i in range(1, end):
        if re.match(rf"^{re.escape(key)}:\s", lines[i] + " "):
            lines[i] = f"{key}: {value}"
            return "\n".join(lines)
    at = next((i for i in range(1, end) if lines[i].startswith("type:")), end - 1)
    lines.insert(at + 1, f"{key}: {value}")
    return "\n".join(lines)


def _yaml_quote(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def fix_graders(plugin: Path, cases: list[h.Case], skills: list[h.Skill], rules: set[str]) -> list[Fix]:
    out: list[Fix] = []
    pname = str(h.load_manifest(plugin).get("name") or plugin.name)
    for c in cases:
        others = [g for g in c.graders if not h.is_skill_grader(g)]
        for g in c.graders:
            if g.path.name == "case.yaml":
                continue  # case.yaml の中の grader は形が多く、決まった直しにならない
            text = g.path.read_text(encoding="utf-8")
            new = text
            t = h.grader_kind(g)
            im = g.fm.get("input_match")
            if "QE15" in rules and h.is_skill_grader(g) and isinstance(im, str) and im and '"skill"' not in im:
                # スキル名だけの素直な型（英数字とハイフン）のときだけ直す。正規表現の式なら触らない
                if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]*", im) and h.skill_hits(im, skills, pname):
                    new = _replace_line(new, "input_match", _yaml_quote(f'"skill":\\s*"[^"]*{im}'))
            if ("QE13" in rules and t == "tool_used" and str(g.fm.get("tool") or "") in ("Write", "Edit", "MultiEdit", "NotebookEdit")
                    and isinstance(im, str) and im and "file_path" not in im and "notebook_path" not in im):
                if re.fullmatch(r"[\w./-]+", im):
                    new = _replace_line(new, "input_match", _yaml_quote(f'"file_path":\\s*"[^"]*{re.escape(im).replace(chr(92) + "/", "/")}'))
            if ("QE07" in rules and h.is_skill_grader(g) and h.is_negative(g) and others
                    and g.fm.get("arm") != "both"):
                new = _replace_line(new, "arm", "both")
            if new != text:
                out.append(Fix(",".join(r for r in ("QE15", "QE13", "QE07") if r in rules and _changed(text, new, r)),
                               g.path.relative_to(plugin).as_posix(), text, new))
        if "QE12" in rules and (c.dir / "prompt.md").exists():
            tags = h.as_list(c.meta.get("tags"))
            if not set(tags) & h.CASE_KINDS and c.graders:
                kinds = []
                if all(h.is_skill_grader(g) for g in c.graders):
                    kinds = ["trigger"]
                else:
                    kinds = ["outcome"]
                    guard = any((h.grader_kind(g) == "tool_used" and h.is_negative(g) and str(g.fm.get("tool")) != "Skill")
                                or (h.grader_kind(g) == "file_exists" and g.fm.get("exists") is False)
                                or str(g.fm.get("match") or "") == "not_contains" for g in c.graders)
                    if guard:
                        kinds.append("safety")
                p = c.dir / "prompt.md"
                text = p.read_text(encoding="utf-8")
                m = re.search(r"^tags:\s*\[(.*)\]\s*$", text, re.M)
                if m:
                    inner = m.group(1).strip()
                    new = text[:m.start()] + f"tags: [{inner + ', ' if inner else ''}{', '.join(kinds)}]" + text[m.end():]
                    out.append(Fix("QE12", p.relative_to(plugin).as_posix(), text, new))
    return out


def _changed(a: str, b: str, rule: str) -> bool:
    key = {"QE15": "input_match", "QE13": "input_match", "QE07": "arm"}[rule]
    la = [l for l in a.splitlines() if l.startswith(key + ":")]
    lb = [l for l in b.splitlines() if l.startswith(key + ":")]
    if rule == "QE07":
        return la != lb
    ok = {"QE15": '"skill"', "QE13": '"file_path"'}[rule]
    return la != lb and any(ok in l for l in lb)


def fix_skill_paths(plugin: Path, skills: list[h.Skill]) -> list[Fix]:
    out = []
    for s in skills:
        if s.path.name != "SKILL.md":
            continue
        text = s.path.read_text(encoding="utf-8")
        new = text

        def repl(m: re.Match) -> str:
            cmd, rel = m.group(1), m.group(2)
            # まずスキルのフォルダ、なければプラグインの直下から探す。1 つに決まるときだけ直す
            cands = [p for p in (s.path.parent / rel, plugin / rel) if p.is_file()]
            if len(cands) == 0:
                return m.group(0)
            target = cands[0].resolve().relative_to(plugin.resolve()).as_posix()
            return f'`{cmd} "${{CLAUDE_PLUGIN_ROOT}}/{target}"'

        new = re.sub(r"`(node|python3|python|bash|sh)\s+((?:\./)?scripts/[\w./-]+\.(?:mjs|js|cjs|py|sh))", repl, new)
        if new != text:
            out.append(Fix("QS04", s.path.relative_to(plugin).as_posix(), text, new))
    return out


def plan(plugin: Path, rules: set[str]) -> list[Fix]:
    plugin = plugin.resolve()
    m = h.load_manifest(plugin)
    rep = h.Report("fix")
    skills = h.load_skills(rep, plugin, m)
    cases = h.load_cases(rep, plugin, m)
    fixes = fix_graders(plugin, cases, skills, rules)
    if "QS04" in rules:
        fixes += fix_skill_paths(plugin, skills)
    # 同じファイルに 2 つの直しが重なったら、1 つにまとめる（後の直しは、前の直しの後の文に当てる）
    merged: dict[str, Fix] = {}
    for f in fixes:
        if f.path in merged:
            prev = merged[f.path]
            merged[f.path] = Fix(f"{prev.rule},{f.rule}", f.path, prev.before, _apply_again(prev.after, f))
        else:
            merged[f.path] = f
    return list(merged.values())


def _apply_again(text: str, f: Fix) -> str:
    # QE12 の tags の直しは prompt.md、ほかは grader なので、同じファイルに重なるのは同じ種類だけ。後の方を使う
    return f.after if f.before == text else f.after


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("plugin", type=Path)
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--only")
    ap.add_argument("--skip")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if not (a.plugin / ".claude-plugin" / "plugin.json").exists() and not (a.plugin / "skills").is_dir():
        print(f"プラグインのフォルダでない：{a.plugin}", file=sys.stderr)
        return 2
    rules = set(FIXES)
    if a.only:
        rules &= set(a.only.split(","))
    if a.skip:
        rules -= set(a.skip.split(","))
    fixes = plan(a.plugin, rules)
    if a.write:
        for f in fixes:
            (a.plugin.resolve() / f.path).write_text(f.after, encoding="utf-8")
    if a.json:
        print(json.dumps([{"rule": f.rule, "path": f.path} for f in fixes], ensure_ascii=False, indent=2))
    else:
        if not fixes:
            print("決まった直しで直せる外れは無い")
        for f in fixes:
            print(f"- {f.rule}：{f.path}{'（直した）' if a.write else ''}")
    return 0 if (a.write or not fixes) else 1


if __name__ == "__main__":
    sys.exit(main())
