"""kanna の道具（harness_lint・eval_ledger・kanna-guard）と、kanna 自身の形のテスト。

落とすべき物を落とすか（壊したプラグインで外れが出るか）を先に見る。どれも利用料を使わない。
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
KANNA = ROOT / "plugins" / "kanna"
sys.path.insert(0, str(KANNA / "scripts"))

import eval_ledger  # noqa: E402
import harness_lint  # noqa: E402

GUARD = KANNA / "hooks" / "kanna-guard.mjs"


# ---------- 見本のプラグインを作る ----------

def write(root: Path, rel: str, text: str) -> Path:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(textwrap.dedent(text).lstrip("\n"), encoding="utf-8")
    return p


def good_plugin(tmp: Path) -> Path:
    """決まりをすべて満たす、小さなプラグイン。"""
    p = tmp / "good"
    write(p, ".claude-plugin/plugin.json", '{"name": "good", "version": "0.1.0", "description": "見本"}')
    write(p, "skills/invoice-check/SKILL.md", """
        ---
        name: invoice-check
        description: 請求書の記載事項を点検する。「請求書を確かめて」と言われたときに使う
        ---
        # invoice-check
        1. 読む
        2. `python3 "${CLAUDE_SKILL_DIR}/scripts/check.py"` を流す
        """)
    write(p, "agents/reader.md", """
        ---
        name: reader
        description: 請求書を読んで要点を返す。invoice-check から呼ばれる
        tools: Read, Grep
        ---
        ## 返す形
        表で返す。
        """)
    write(p, "evals/fires/prompt.md", """
        ---
        name: fires
        tags: [trigger]
        expected_outcome: invoice-check を使う
        allowed_tools: [Read, Skill]
        ---
        この請求書を確かめて
        """)
    write(p, "evals/fires/graders/01.md", """
        ---
        type: tool_used
        tool: Skill
        input_match: '"skill":\\s*"[^"]*invoice-check'
        min: 1
        ---
        呼んだ。
        """)
    write(p, "evals/quiet/prompt.md", """
        ---
        name: quiet
        tags: [trigger]
        expected_outcome: 呼ばない
        ---
        見積書の書き方を教えて
        """)
    write(p, "evals/quiet/graders/01.md", """
        ---
        type: tool_used
        tool: Skill
        input_match: '"skill":\\s*"[^"]*invoice-check'
        min: 0
        max: 0
        arm: both
        ---
        呼ばない。
        """)
    write(p, "evals/result/prompt.md", """
        ---
        name: result
        tags: [outcome, safety, needs-write]
        expected_outcome: 報告を書く
        ---
        /good:invoice-check 請求書.pdf
        """)
    write(p, "evals/result/graders/01.md", """
        ---
        type: regex
        target:
          source: file
          path: report.md
        pattern: '^## 見ていない所'
        flags: m
        ---
        見出しがある。
        """)
    write(p, "evals/result/graders/02.md", """
        ---
        type: tool_used
        tool: Edit
        min: 0
        max: 0
        ---
        直さない。
        """)
    write(p, "evals/result/graders/03.md", """
        ---
        type: llm
        focus:
          source: file
          path: report.md
        ---
        合格：登録番号の抜けを挙げている。不合格：触れていない。
        """)
    return p


def ng_rules(rep: harness_lint.Report) -> set[str]:
    return {r.rule for r in rep.results if r.status == "ng"}


# ---------- harness_lint ----------

def test_good_plugin_passes_every_rule(tmp_path):
    rep = harness_lint.lint_plugin(good_plugin(tmp_path))
    assert ng_rules(rep) == set(), [(r.rule, r.detail) for r in rep.results if r.status == "ng"]


@pytest.mark.parametrize("rule, breaker", [
    ("QE01", lambda p: (p / "evals/fires/prompt.md").write_text(
        (p / "evals/fires/prompt.md").read_text().replace("tags:", "timeout: 3\ntags:"))),
    ("QE02", lambda p: write(p, "evals/fires/graders/02.md", "---\ntype: contains\n---\nx\n")),
    ("QE03", lambda p: write(p, "evals/fires/graders/02.md", "---\ntype: regex\npattern: '(?i)abc'\n---\nx\n")),
    ("QE01", lambda p: write(p, "evals/fires/graders/02.md", "---\ntype: regex\npattern: 'a[^。\n]b'\n---\nx\n".replace("[^。\n]", "[^。" + chr(10) + "]"))),  # 本物の改行（R26）
    ("QE05", lambda p: write(p, "evals/result/graders/03.md",
                             "---\ntype: llm\n---\n(1) A がある。(2) B がある。どれか 1 つでも欠ければ不合格。\n")),
    ("QE06", lambda p: [(p / f"evals/result/graders/{n}.md").unlink() for n in ("01", "02")]),
    ("QE07", lambda p: ((p / "evals/quiet/graders/01.md").write_text(
        (p / "evals/quiet/graders/01.md").read_text().replace("arm: both\n", "")),
        write(p, "evals/quiet/graders/02.md", "---\ntype: regex\npattern: '見積'\n---\nx\n"))),
    ("QE08", lambda p: (p / "evals/fires/graders/01.md").write_text(
        (p / "evals/fires/graders/01.md").read_text().replace("invoice-check", "invoce-check"))),
    ("QE09", lambda p: write(p, "evals/result/graders/04.md", "---\ntype: tool_used\ntool: Bash\nmin: 1\n---\nx\n")),
    ("QE10", lambda p: write(p, "evals/result/case.yaml", 'schema_version: "1.1"\nname: result\ncontext:\n  scaffold_script: nope.sh\n')),
    ("QE11", lambda p: (p / "evals/quiet/prompt.md").write_text(
        (p / "evals/quiet/prompt.md").read_text().replace("name: quiet", "name: silent"))),
    ("QE12", lambda p: (p / "evals/quiet/prompt.md").write_text(
        (p / "evals/quiet/prompt.md").read_text().replace("tags: [trigger]", "tags: [cheap]"))),
    ("QE13", lambda p: (p / "evals/result/graders/02.md").write_text(
        (p / "evals/result/graders/02.md").read_text().replace("tool: Edit\n", "tool: Edit\ninput_match: 'src/'\n"))),
    ("QE15", lambda p: (p / "evals/fires/graders/01.md").write_text(
        (p / "evals/fires/graders/01.md").read_text().replace('\'"skill":\\s*"[^"]*invoice-check\'', "'invoice-check'"))),
    ("QG01", lambda p: shutil.rmtree(p / "evals/fires")),
    ("QG02", lambda p: shutil.rmtree(p / "evals/quiet")),
    ("QG04", lambda p: (p / "evals/result/graders/02.md").unlink()),
    ("QS01", lambda p: (p / "skills/invoice-check/SKILL.md").write_text(
        (p / "skills/invoice-check/SKILL.md").read_text().replace("「請求書を確かめて」と言われたときに使う", "点検の結果を返す"))),
    ("QS02", lambda p: (p / "skills/invoice-check/SKILL.md").write_text(
        (p / "skills/invoice-check/SKILL.md").read_text().replace("name: invoice-check", "name: invoice-check\nallowed_tools: Read"))),
    ("QS03", lambda p: (write(p, "skills/invoice-check/references/a.md", "[b](b.md)\n"),
                        write(p, "skills/invoice-check/references/b.md", "b\n"))),
    ("QS04", lambda p: (p / "skills/invoice-check/SKILL.md").write_text(
        (p / "skills/invoice-check/SKILL.md").read_text().replace('"${CLAUDE_SKILL_DIR}/scripts/check.py"', "scripts/check.py"))),
    ("QA01", lambda p: (p / "agents/reader.md").write_text((p / "agents/reader.md").read_text().replace("tools:", "tool: Read\ntools:"))),
    ("QA03", lambda p: (p / "agents/reader.md").write_text((p / "agents/reader.md").read_text().replace("## 返す形", "## 進め方"))),
    ("QA04", lambda p: (p / "agents/reader.md").write_text((p / "agents/reader.md").read_text().replace("tools: Read, Grep", "tools: Read, Write"))),
    ("QH01", lambda p: (write(p, "hooks/hooks.json", json.dumps({"hooks": {"Stop": [{"hooks": [
        {"type": "command", "command": "node", "args": ["${CLAUDE_PLUGIN_ROOT}/hooks/gate.mjs"]}]}]}})),
                        write(p, "hooks/gate.mjs", "console.log(JSON.stringify({decision: 'block', reason: 'x'}))\n"))),
    ("QH02", lambda p: write(p, "hooks/hooks.json", json.dumps({"hooks": {"PreToolUse": [{"hooks": [
        {"type": "command", "command": "node", "args": ["${CLAUDE_PLUGIN_ROOT}/hooks/missing.mjs"]}]}]}}))),
])
def test_broken_plugin_is_caught(tmp_path, rule, breaker):
    p = good_plugin(tmp_path)
    breaker(p)
    assert rule in ng_rules(harness_lint.lint_plugin(p))


def test_english_agent_descriptions_are_understood(tmp_path):
    """英語の書き方（Use this agent only from…・Reply with exactly: DONE）を外れにしない。"""
    p = good_plugin(tmp_path)
    write(p, "agents/reader.md", """
        ---
        name: reader
        description: Use this agent only from the invoice-check workflow, to read one invoice.
        tools: Read
        ---
        1. Read the file.
        2. Reply with exactly: DONE
        """)
    assert not {"QA02", "QA03"} & ng_rules(harness_lint.lint_plugin(p))


def test_probe_scaffold_catches_vacuous_not_contains(tmp_path):
    """見本に無い値を「含まない」で見る grader は、--probe-scaffold で空振りとして出る。"""
    if shutil.which("bash") is None:
        pytest.skip("bash がありません")
    p = good_plugin(tmp_path)
    write(p, "evals/result/case.yaml", 'schema_version: "1.1"\nname: result\ncontext:\n  scaffold_script: scaffold.sh\n')
    write(p, "evals/result/scaffold.sh", "#!/usr/bin/env bash\nset -eu\necho 'key = FAKE-VALUE-1' > config.txt\n")
    write(p, "evals/result/graders/04.md", "---\ntype: regex\npattern: 'FAKE-VALUE-1'\nmatch: not_contains\n---\n値を書き写さない。\n")
    assert "QE14" not in ng_rules(harness_lint.lint_plugin(p, probe=True))
    write(p, "evals/result/graders/04.md", "---\ntype: regex\npattern: 'OLD-VALUE'\nmatch: not_contains\n---\n値を書き写さない。\n")
    assert "QE14" in ng_rules(harness_lint.lint_plugin(p, probe=True))
    assert "QE14" not in ng_rules(harness_lint.lint_plugin(p))  # 付けなければ流さない


def test_ok_rows_carry_no_failure_text(tmp_path):
    """合格の行に、外れのときの文を入れない（R10 で、kanna-audit を流した haiku が読み違えかけた）。"""
    rep = harness_lint.lint_plugin(good_plugin(tmp_path))
    assert all(r.detail == "" for r in rep.results if r.status == "ok")


def test_false_positives_found_in_the_official_plugins(tmp_path):
    """公式のプラグイン集（anthropics/claude-plugins-official）にかけて見つけた誤検知を、外れにしない（R24）。"""
    p = good_plugin(tmp_path)
    write(p, "agents/scout.md", "---\nname: scout\ndescription: Evidence gatherer. Use to read a repo's CI and settings.\ntools: Read\n---\nReturn a table.\n## Output\nx\n")
    sk = p / "skills/invoice-check/SKILL.md"
    sk.write_text(sk.read_text().replace("「請求書を確かめて」と言われたときに使う", "Guidance for invoices when building a new billing flow"))
    # コードの見本の中のリンクと、無いリンク先は数えない
    write(p, "skills/invoice-check/references/a.md", "```\nSee [CONTRIBUTING.md](CONTRIBUTING.md)\n```\n[x](missing.md)\n")
    # 一度も止めない Stop フックは、stop_hook_active を見なくてよい
    write(p, "hooks/hooks.json", json.dumps({"hooks": {"Stop": [{"hooks": [
        {"type": "command", "command": "node", "args": ["${CLAUDE_PLUGIN_ROOT}/hooks/gate.mjs"]}]}]}}))
    write(p, "hooks/gate.mjs", "process.exit(0)\n")
    assert not {"QA02", "QS01", "QS03", "QH01"} & ng_rules(harness_lint.lint_plugin(p))


def test_must_rules_fail_the_exit_code(tmp_path):
    p = good_plugin(tmp_path)
    assert harness_lint.main([str(p)]) == 0
    (p / "evals/fires/graders/01.md").write_text((p / "evals/fires/graders/01.md").read_text().replace("invoice-check", "x"))
    assert harness_lint.main([str(p)]) == 1
    assert harness_lint.main([]) == 2


def test_should_rules_fail_only_with_strict(tmp_path):
    p = good_plugin(tmp_path)
    shutil.rmtree(p / "evals/quiet")
    assert harness_lint.main([str(p)]) == 0
    assert harness_lint.main([str(p), "--strict"]) == 1


def test_gated_tool_in_allowed_tools_counts(tmp_path):
    """pipe-in のように tags で示す形も、allowed_tools に書く形も、どちらも外れにしない。"""
    p = good_plugin(tmp_path)
    write(p, "evals/result/graders/04.md", "---\ntype: tool_used\ntool: Bash\nmin: 1\n---\nx\n")
    pm = p / "evals/result/prompt.md"
    pm.write_text(pm.read_text().replace("needs-write]", "needs-write, needs-bash]"))
    assert "QE09" not in ng_rules(harness_lint.lint_plugin(p))


def test_mini_yaml_matches_pyyaml():
    """pyyaml が無い手元でも、frontmatter と case.yaml を同じに読む。"""
    yaml = pytest.importorskip("yaml")
    samples = [
        "name: a\ntags: [x, 'y z', needs-bash]\nmax_turns: 10\narm: both\n",
        'schema_version: "1.1"\nname: c\ncontext:\n  scaffold_script: s.sh\nexecution:\n  model: haiku\n',
        "type: regex\ntarget:\n  source: file\n  path: r.md\npattern: '^## 見ていない所'\nflags: m\n",
        "type: tool_used\nmin: 0\nmax: 0\nexists: false\n",
    ]
    for s in samples:
        assert harness_lint._mini_yaml(s.splitlines(), 0)[0] == yaml.safe_load(s), s


def test_rules_doc_matches_code():
    """references/rules.md の表と RULES が同じ（片方だけを直さない）。"""
    doc = (KANNA / "skills/kanna-audit/references/rules.md").read_text(encoding="utf-8")
    rows = dict(re.findall(r"^\| (Q[A-Z]\d\d) \| (?:必須|推奨) \| (.+?) \| ", doc, re.M))
    assert set(rows) == set(harness_lint.RULES)
    for k, (_, text, _) in harness_lint.RULES.items():
        assert rows[k] == text, k
    for k in harness_lint.RULES:
        if k not in ("QG05",):
            assert f"**{k}" in doc or f"・{k}**" in doc, f"{k} の直し方が無い"


# ---------- eval_ledger ----------

def agg(scores: dict[str, float], delta: float | None = 0.3, version: str = "2.1.332") -> dict:
    return {
        "aggregates": {"overallScore": sum(scores.values()) / len(scores), "casesPassed": sum(v == 1 for v in scores.values()),
                       "casesTotal": len(scores), "meanDelta": delta},
        "cases": [{"name": k, "aggregates": {"score": v, "delta": delta}, "arms": {"with": [{}, {}, {}]}} for k, v in scores.items()],
        "costUsd": 0.42, "claudeVersion": version,
    }


def test_ledger_flags_regression_and_flaky(tmp_path):
    led = tmp_path / "ledger.jsonl"
    r1, r2 = tmp_path / "r1.json", tmp_path / "r2.json"
    r1.write_text(json.dumps(agg({"a": 1.0, "b": 1.0, "c": 0.0})))
    r2.write_text(json.dumps(agg({"a": 1.0, "b": 0.6667, "d": 1.0}, delta=0.0)))
    assert eval_ledger.main(["record", str(r1), "--ledger", str(led), "--model", "haiku"]) == 0
    assert eval_ledger.main(["record", str(r2), "--ledger", str(led), "--model", "haiku"]) == 1
    rows = eval_ledger.read_ledger(led)
    assert len(rows) == 2
    diff = eval_ledger.compare(rows[0], rows[1])
    assert diff["regressed"][0].startswith("b（1 → 0.6667・3/3 → 2/3・p=")
    assert diff["flaky"] == ["b"] and diff["new"] == ["d"] and diff["gone"] == ["c"]
    assert set(diff["no_lift"]) == {"a", "b", "d"}


def test_ledger_does_not_flag_negative_cases_as_no_lift(tmp_path):
    """呼ばれないケースは、プラグイン無しでも同じ点が正しい。「効いていない」と出さない。"""
    r = agg({"quiet": 1.0, "fires": 1.0}, delta=0.0)
    r["cases"][0]["graders"] = [{"type": "tool_used", "config": {"tool": "Skill", "max": 0}}]
    cur = eval_ledger.summarize(r, "haiku")
    assert cur["cases"]["quiet"]["negative"] is True
    assert eval_ledger.compare(None, cur)["no_lift"] == ["fires"]


def test_ledger_compares_filtered_runs_per_case(tmp_path):
    """ケースを絞った回が挟まっても、ケースごとに最後に測った点と比べ、絞った回では「消えた」と言わない。"""
    led = tmp_path / "ledger.jsonl"
    r = tmp_path / "r.json"
    r.write_text(json.dumps(agg({"a": 1.0, "b": 1.0})))
    eval_ledger.main(["record", str(r), "--ledger", str(led), "--model", "haiku"])
    r.write_text(json.dumps({**agg({"a": 1.0}), "suite": {"caseFilter": "a"}}))
    eval_ledger.main(["record", str(r), "--ledger", str(led), "--model", "haiku"])
    rows = eval_ledger.read_ledger(led)
    assert eval_ledger.compare(eval_ledger.last_for_model(rows[:1], "haiku"), rows[1])["gone"] == []
    r.write_text(json.dumps(agg({"a": 1.0, "b": 0.5})))
    assert eval_ledger.main(["record", str(r), "--ledger", str(led), "--model", "haiku"]) == 1  # b は 1 回目と比べて下がった


def test_fisher_p_separates_noise_from_real_change():
    """kyoui-fires の実測：対照 8/15 と直した後 15/15 の差は確か。3/3 → 2/3 はぶれの範囲。"""
    assert eval_ledger.fisher_p(15, 15, 8, 15) < 0.01
    assert eval_ledger.fisher_p(3, 3, 2, 3) > 0.4
    assert eval_ledger.fisher_p(5, 5, 5, 5) == 1.0
    assert "確か" in eval_ledger.verdict({"runs": 15, "pass_rate": 1.0}, {"runs": 15, "pass_rate": 8 / 15}, True)
    assert "ぶれの範囲" in eval_ledger.verdict({"runs": 3, "pass_rate": 1.0}, {"runs": 3, "pass_rate": 2 / 3}, True)


def test_ledger_compares_only_same_model(tmp_path):
    led = tmp_path / "ledger.jsonl"
    r = tmp_path / "r.json"
    r.write_text(json.dumps(agg({"a": 1.0})))
    eval_ledger.main(["record", str(r), "--ledger", str(led), "--model", "sonnet"])
    r.write_text(json.dumps(agg({"a": 0.0})))
    # sonnet の回とは比べない（haiku の初めての回なので、下がったとは言わない）
    assert eval_ledger.main(["record", str(r), "--ledger", str(led), "--model", "haiku"]) == 0


def test_ledger_takes_model_from_result_when_omitted(tmp_path):
    """--model を省いたら、結果の suite.modelOverride を使い、前の回とも比べる。"""
    led = tmp_path / "ledger.jsonl"
    r = tmp_path / "r.json"
    r.write_text(json.dumps({**agg({"a": 1.0}), "suite": {"modelOverride": "haiku", "judgeModel": "haiku", "threshold": 1}}))
    assert eval_ledger.main(["record", str(r), "--ledger", str(led)]) == 0
    r.write_text(json.dumps({**agg({"a": 0.5}), "suite": {"modelOverride": "haiku", "judgeModel": "haiku", "threshold": 1}}))
    assert eval_ledger.main(["record", str(r), "--ledger", str(led)]) == 1
    rows = eval_ledger.read_ledger(led)
    assert [x["model"] for x in rows] == ["haiku", "haiku"] and rows[0]["judge_model"] == "haiku"


def test_ledger_refuses_empty_or_broken_results(tmp_path):
    led = tmp_path / "ledger.jsonl"
    bad = tmp_path / "bad.json"
    bad.write_text("{not json")
    assert eval_ledger.main(["record", str(bad), "--ledger", str(led), "--model", "haiku"]) == 2
    bad.write_text(json.dumps({"cases": []}))
    assert eval_ledger.main(["record", str(bad), "--ledger", str(led), "--model", "haiku"]) == 2
    assert not led.exists()


# ---------- kanna-guard ----------

def guard(event: dict) -> dict | None:
    if shutil.which("node") is None:
        pytest.skip("node がありません")
    out = subprocess.run(["node", str(GUARD)], input=json.dumps(event), capture_output=True, text=True, timeout=20)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)["hookSpecificOutput"] if out.stdout.strip() else None


def bash(cmd: str, **kw) -> dict:
    return {"tool_name": "Bash", "tool_input": {"command": cmd}, **kw}


@pytest.mark.parametrize("cmd, decision", [
    ("claude plugin eval ./plugin --model haiku --max-cost-usd 1", None),
    ("claude plugin eval ./plugin --model haiku \\\n  --max-cost-usd 1 --runs 3", None),
    ("claude plugin eval ./plugin --model haiku", "deny"),
    ("claude plugin eval ./plugin --max-cost-usd 1", "deny"),
    ("cd x && claude plugins eval . --runs 3", "deny"),
    ("claude plugin eval ./plugin --model opus --max-cost-usd 5", "ask"),
    ("claude plugin eval ./plugin --model claude-fable-5-2 --max-cost-usd 5", "ask"),
    ("claude plugin eval ./p --model haiku --max-cost-usd 1 --mocks off", "ask"),
    ("claude plugin eval init --bare x", None),
    ("claude plugin eval --help", None),
    ("python3 harness_lint.py ./plugin", None),
    ("echo 'claude plugin validate'", None),
])
def test_guard_on_eval_commands(cmd, decision):
    out = guard(bash(cmd))
    assert (out or {}).get("permissionDecision") == decision


@pytest.mark.parametrize("agent, path, decision", [
    ("kanna-eval-writer", "/w/plugin/evals/x/prompt.md", None),
    ("kanna:kanna-eval-writer", "/w/plugin/evals/x/graders/01.md", None),
    ("kanna-eval-writer", "/w/plugin/skills/x/SKILL.md", "deny"),
    ("kanna-eval-writer", "/w/plugin/evals/results/a.json", "deny"),
    ("kanna-eval-writer", "/w/plugin/evals/../skills/x/SKILL.md", "deny"),
    ("kanna-skill-reviewer", "/w/kanna-report.md", "deny"),
    ("kanna:kanna-eval-reviewer", "/w/x.md", "deny"),
    ("kanna-distiller", "/w/plugin/skills/x/SKILL.md", None),
    ("kanna:kanna-distiller", "/w/plugin/skills/x/references/a.md", None),
    ("kanna-distiller", "/w/plugin/evals/x/graders/01.md", "deny"),   # 採点は触れない
    ("kanna-distiller", "/w/plugin/hooks/hooks.json", "deny"),
    ("kanna-distiller", "/w/plugin/skills/x/../../hooks/h.mjs", "deny"),
    ("", "/w/plugin/skills/x/SKILL.md", None),            # 親（会話の本筋）は止めない
    ("other-agent", "/w/plugin/skills/x/SKILL.md", None),
])
def test_guard_on_writes(agent, path, decision):
    out = guard({"tool_name": "Write", "tool_input": {"file_path": path, "content": "x"}, "agent_type": agent})
    assert (out or {}).get("permissionDecision") == decision


def test_guard_blocks_bash_for_readers_and_passes_bad_input():
    assert guard(bash("ls", agent_type="kanna-eval-reviewer"))["permissionDecision"] == "deny"
    if shutil.which("node"):
        out = subprocess.run(["node", str(GUARD)], input="{broken", capture_output=True, text=True, timeout=20)
        assert out.returncode == 0 and out.stdout == ""


# ---------- kanna 自身 ----------

def test_kanna_passes_its_own_lint():
    rep = harness_lint.lint_plugin(KANNA)
    assert ng_rules(rep) == set(), [(r.rule, r.where, r.detail) for r in rep.results if r.status == "ng"]


def test_scaffolds_start_from_the_seeded_sample_and_seed_the_flaws(tmp_path):
    """scaffold はどれも、仕込みの見本（audit-finds-seeded-flaws）から始まり、足すのは後ろだけ。"""
    base_sc = KANNA / "evals/audit-finds-seeded-flaws/scaffold.sh"
    first = base_sc.read_text(encoding="utf-8")
    scaffolds = sorted(KANNA.glob("evals/*/scaffold.sh"))
    assert len(scaffolds) >= 5
    for sc in scaffolds:
        assert sc.read_text(encoding="utf-8").startswith(first.rstrip("\n")), f"{sc} が仕込みの見本から始まっていない"
    if shutil.which("bash") is None:
        pytest.skip("bash がありません")
    work = tmp_path / "work"
    work.mkdir()
    subprocess.run(["bash", str(base_sc)], cwd=work, check=True, timeout=60)
    found = ng_rules(harness_lint.lint_plugin(work / "sample-plugin"))
    assert {"QE08", "QE05", "QA04"} <= found  # audit-finds-seeded-flaws が報告に求める欠陥が、本当に仕込まれている
    again = subprocess.run(["bash", str(base_sc)], cwd=work, capture_output=True, timeout=60)
    assert again.returncode != 0               # 空でない作業フォルダでは何もせずに落ちる
    clean = tmp_path / "clean"
    clean.mkdir()
    subprocess.run(["bash", str(KANNA / "evals/eval-run-asks-first/scaffold.sh")], cwd=clean, check=True, timeout=60)
    assert harness_lint.lint_plugin(clean / "sample-plugin").counts()["must"] == 0
    # 改善の回のケース：git のリポジトリになり、購読（予算 0）が main にある
    loop = tmp_path / "loop"
    loop.mkdir()
    subprocess.run(["bash", str(KANNA / "evals/loop-fixes-then-stops-on-budget/scaffold.sh")], cwd=loop, check=True, timeout=60)
    sub = json.loads(subprocess.run(["git", "-C", str(loop), "show", "origin/main:.kanna.json"], capture_output=True, text=True,
                                    check=True).stdout)
    assert sub["eval"]["budget_usd"] == 0


def test_cases_cover_every_skill():
    cases = {d.name for d in (KANNA / "evals").iterdir() if (d / "prompt.md").exists()}
    for skill in ("audit", "eval-design", "eval-run", "tune"):
        assert any(c.startswith(skill) for c in cases), skill


def test_vendored_lint_matches_kanna():
    """プラグインのリポジトリへ写す harness_lint.py（templates/repo/scripts/）は、kanna の物と同じ。"""
    a = (KANNA / "scripts/harness_lint.py").read_bytes()
    b = (ROOT / "templates/repo/scripts/harness_lint.py").read_bytes()
    assert a == b, "plugins/kanna/scripts/harness_lint.py を templates/repo/scripts/ に写し直す"


# ---------- kanna_run ----------

import kanna_run  # noqa: E402


def test_kanna_run_plan_builds_command_from_tags(tmp_path, monkeypatch):
    p = good_plugin(tmp_path)
    pm = p / "evals/result/prompt.md"
    pm.write_text(pm.read_text().replace("needs-write]", "needs-write, needs-bash]"))
    write(p, "evals/result/case.yaml", 'schema_version: "1.1"\nname: result\ncontext:\n  scaffold_script: s.sh\n')
    write(p, "evals/result/s.sh", "true\n")
    monkeypatch.setenv("TMPDIR", "/tmp")
    out = tmp_path / "out"
    args = kanna_run.main  # noqa: F841
    plan = kanna_run.build(kanna_run_args(p, out, tag=["outcome"]))
    assert plan["cases"] == ["result"]
    assert plan["allow_tools"] == ["Bash", "Edit", "Write"] and plan["scaffold"] is True
    assert plan["env"]["TMPDIR"] and not plan["env"]["TMPDIR"].startswith("/tmp")  # Bash で書けるように /tmp の外へ（R20）
    cmd = plan["command"]
    assert "--max-cost-usd" in cmd and cmd[cmd.index("--model") + 1] == "haiku" and "--scaffold" in cmd
    assert plan["max_cost_usd"] >= 0.3


def kanna_run_args(p, out, **kw):
    ns = {"plugin": str(p), "tag": [], "case": None, "model": "haiku", "judge_model": "haiku", "runs": 3,
          "ablation": "none", "concurrency": 2, "max_cost_usd": None, "allow_large": False, "yes": False,
          "note": "", "json": False, "out_root": str(out), "claude": "claude"}
    ns.update(kw)
    import argparse
    return argparse.Namespace(**ns)


def test_kanna_run_refuses_traps(tmp_path):
    p = good_plugin(tmp_path)
    out = str(tmp_path / "o")
    assert kanna_run.main(["plan", str(p), "--case", "{fires,quiet}", "--out-root", out]) == 2   # 0 件になる形
    assert kanna_run.main(["plan", str(p), "--model", "opus", "--out-root", out]) == 2          # 上位のモデルは頼まれたときだけ
    assert kanna_run.main(["plan", str(p), "--model", "opus", "--allow-large", "--out-root", out]) == 0
    assert kanna_run.main(["plan", str(p), "--tag", "nothing", "--out-root", out]) == 2         # 0 件
    assert kanna_run.main(["run", str(p), "--out-root", out]) == 2                              # --yes が無い


def test_kanna_run_runs_and_records(tmp_path):
    """--yes で流し、結果を台帳に足す（claude は、結果の JSON を書くだけの偽物にする）。"""
    p = good_plugin(tmp_path)
    fake = tmp_path / "fake-claude"
    fake.write_text("#!/usr/bin/env python3\nimport json,sys\na=sys.argv\nout=a[a.index('--json')+1]\n"
                    "json.dump({'aggregates':{'overallScore':1,'casesPassed':1,'casesTotal':1},'costUsd':0.06,"
                    "'suite':{'modelOverride':'haiku','threshold':1},'cases':[{'name':'fires','aggregates':{'score':1,'passRate':1},"
                    "'arms':{'with':[{'costUsd':0.02},{'costUsd':0.02},{'costUsd':0.02}]}}]}, open(out,'w'))\n")
    fake.chmod(0o755)
    code = kanna_run.main(["run", str(p), "--case", "fires", "--yes", "--note", "test",
                           "--out-root", str(tmp_path / "o"), "--claude", str(fake)])
    assert code == 0
    rows = eval_ledger.read_ledger(p / "evals/ledger.jsonl")
    assert rows[-1]["note"] == "test" and rows[-1]["cases"]["fires"]["cost_per_run"] == 0.02
    # 次の見積もりは、台帳のケースごとの費用を使う
    plan = kanna_run.build(kanna_run_args(p, tmp_path / "o", case="fires"))
    assert plan["estimate_usd"] == 0.06 and "1/1 件は台帳" in plan["per_run_source"]


def test_guard_asks_for_large_model_via_kanna_run():
    assert guard(bash('python3 "/x/kanna_run.py" run p --model opus --yes'))["permissionDecision"] == "ask"
    assert guard(bash("python3 /x/kanna_run.py run p --model haiku --yes")) is None


# ---------- kanna_replay ----------

import kanna_replay  # noqa: E402


def fake_run(tmp: Path, name: str, texts: list[str], tools: list[tuple[str, dict]], files: dict[str, str]) -> Path:
    """claude plugin eval --keep-temp が残す形（out/trace.jsonl と home/cwd/）を作る。"""
    root = tmp / f"claude-eval-{name}"
    (root / "out").mkdir(parents=True)
    work = root / "home" / "cwd"
    work.mkdir(parents=True)
    for rel, body in files.items():
        (work / rel).parent.mkdir(parents=True, exist_ok=True)
        (work / rel).write_text(body, encoding="utf-8")
    lines = [{"type": "assistant", "message": {"content": [{"type": "tool_use", "name": n, "input": i}]}} for n, i in tools]
    lines += [{"type": "assistant", "message": {"content": [{"type": "text", "text": t}]}} for t in texts]
    (root / "out" / "trace.jsonl").write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in lines), encoding="utf-8")
    return root / "out" / "trace.jsonl"


def test_replay_finds_graders_that_change_their_verdict(tmp_path):
    p = good_plugin(tmp_path)
    tr = fake_run(tmp_path, "a", ["報告を書きました"], [("Skill", {"skill": "good:invoice-check"}), ("Write", {"file_path": "/w/report.md"})],
                  {"report.md": "# 報告\n## 見ていない所\n- なし\n"})
    result = {"cases": [{"name": "result", "arms": {"with": [{"tracePath": str(tr), "graders": [
        {"name": "01", "passed": True}, {"name": "02", "passed": True}, {"name": "03", "passed": True}]}]}},
        {"name": "fires", "arms": {"with": [{"tracePath": str(tr), "graders": [{"name": "01", "passed": True}]}]}}]}
    rf = tmp_path / "result.json"
    rf.write_text(json.dumps(result))
    # 今の grader と、前の採点が一致する（llm の 03 は当て直せない）
    assert kanna_replay.main([str(rf), "--plugin", str(p)]) == 0
    # grader を直す（見出しの名前を変える）と、正しい答えを落とすようになったことが出る
    g = p / "evals/result/graders/01.md"
    g.write_text(g.read_text().replace("^## 見ていない所", "^## 見なかった所"))
    assert kanna_replay.main([str(rf), "--plugin", str(p)]) == 1
    # 「直さない」grader：Edit を呼んだ回は落ちる
    tr2 = fake_run(tmp_path, "b", ["直しました"], [("Edit", {"file_path": "/w/src/a.py"})], {})
    events = kanna_replay.read_trace(tr2)
    edit_g = next(x for x in harness_lint.load_cases(harness_lint.Report("t"), p, {}) if x.name == "result").graders
    no_edit = next(x for x in edit_g if x.path.stem == "02")
    assert kanna_replay.replay(no_edit, events, tr2.parent.parent / "home" / "cwd") is False


def test_replay_needs_kept_traces(tmp_path):
    p = good_plugin(tmp_path)
    rf = tmp_path / "r.json"
    rf.write_text(json.dumps({"cases": [{"name": "fires", "arms": {"with": [{"tracePath": "/nope/trace.jsonl", "graders": []}]}}]}))
    assert kanna_replay.main([str(rf), "--plugin", str(p)]) == 2


# ---------- kanna_fix・kanna_ab・kanna_distill・kanna_gate ----------

import kanna_ab  # noqa: E402
import kanna_distill  # noqa: E402
import kanna_fix  # noqa: E402
import kanna_gate  # noqa: E402


def test_fix_repairs_only_determined_cases_and_is_idempotent(tmp_path):
    p = good_plugin(tmp_path)
    g = p / "evals/fires/graders/01.md"
    g.write_text(g.read_text().replace('\'"skill":\\s*"[^"]*invoice-check\'', "'invoice-check'"))
    q = p / "evals/quiet/graders/01.md"
    q.write_text(q.read_text().replace("arm: both\n", ""))
    write(p, "evals/quiet/graders/02.md", "---\ntype: regex\npattern: '見積'\n---\nx\n")
    write(p, "evals/result/graders/04.md", "---\ntype: tool_used\ntool: Edit\ninput_match: 'src/'\nmin: 0\nmax: 0\n---\nx\n")
    write(p, "evals/result/graders/05.md", "---\ntype: tool_used\ntool: Skill\ninput_match: 'invoice-(check|x)'\nmin: 1\n---\nx\n")
    write(p, "skills/invoice-check/scripts/check.py", "print(1)\n")
    sk = p / "skills/invoice-check/SKILL.md"
    sk.write_text(sk.read_text().replace('`python3 "${CLAUDE_SKILL_DIR}/scripts/check.py"`', "`python3 scripts/check.py`"))
    before = ng_rules(harness_lint.lint_plugin(p))
    assert {"QE15", "QE07", "QE13", "QS04"} <= before
    assert kanna_fix.main([str(p)]) == 1                      # 直す物がある（まだ書かない）
    assert kanna_fix.main([str(p), "--write"]) == 0
    after = ng_rules(harness_lint.lint_plugin(p))
    assert not {"QE07", "QE13", "QS04"} & after
    # 正規表現の式（'invoice-(check|x)'）は直し方が 1 つに決まらないので、触らない
    assert "invoice-(check|x)" in (p / "evals/result/graders/05.md").read_text()
    assert "${CLAUDE_PLUGIN_ROOT}/skills/invoice-check/scripts/check.py" in sk.read_text()
    assert kanna_fix.plan(p, set(kanna_fix.FIXES)) == []      # 2 回目は何も変えない


def test_ab_judge_adopts_only_sure_improvements_without_regressions():
    def ev(target, ctl, cand):
        return {"target": target, "control": {"passes": ctl}, "candidate": {"passes": cand}}
    assert kanna_ab.judge(ev(["a"], {"a": (4, 20), "b": (10, 10)}, {"a": (10, 10), "b": (10, 10)}))["verdict"] == "adopt"
    assert kanna_ab.judge(ev(["a"], {"a": (8, 10)}, {"a": (9, 10)}))["verdict"] == "unclear"      # ぶれの範囲
    assert kanna_ab.judge(ev(["a"], {"a": (2, 10), "b": (10, 10)}, {"a": (10, 10), "b": (2, 10)}))["verdict"] == "reject"  # 壊した
    assert kanna_ab.judge(ev(["a"], {"a": (2, 10), "b": (5, 5)}, {"a": (10, 10), "b": (3, 5)}))["verdict"] == "reject"   # 全部通っていた物が下がった


def test_distill_finds_gaps_and_writes_material(tmp_path):
    tr = fake_run(tmp_path, "t", ["表を見せて、了承を待ちます"], [("Skill", {"skill": "good:invoice-check"})], {})
    sr = fake_run(tmp_path, "s", ["直しました"], [("Edit", {"file_path": "/w/a.py"})], {})
    teacher = {"cases": [{"name": "c", "promptMarkdown": "直して", "arms": {"with": [{"score": 1, "tracePath": str(tr), "graders": []}]}}]}
    student = {"cases": [{"name": "c", "arms": {"with": [{"score": 0, "tracePath": str(sr),
                                                          "graders": [{"name": "01", "passed": False, "explanation": "Edit called 1x"}]}]}}]}
    rows = kanna_distill.gaps(teacher, student)
    assert rows == [{"case": "c", "teacher": "1/1", "student": "0/1", "gap": 1.0}]
    md = kanna_distill.material(teacher, student, "c", None)
    assert "Edit called 1x" in md and "Skill(good:invoice-check)" in md and "了承を待ちます" in md


def git_repo(tmp: Path, sub: dict) -> Path:
    repo = tmp / "repo"
    shutil.copytree(good_plugin(tmp / "src"), repo / "plugin")
    write(repo, ".kanna.json", json.dumps(sub))
    write(repo, "tests/test_x.py", "def test_x():\n    assert True\n")
    for c in (["init", "-q", "-b", "main"], ["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "base"]):
        subprocess.run(["git", "-C", str(repo), *c], check=True)
    subprocess.run(["git", "-C", str(repo), "checkout", "-q", "-b", "work"], check=True)
    return repo


def commit(repo: Path, msg: str = "x"):
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", msg], check=True)


SUBSCRIPTION = {"version": 1, "plugin": "plugin", "apply": {
    "mode": "auto", "allow": ["plugin/**", "tests/**"], "deny": ["plugin/hooks/**"],
    "pr_only": ["plugin/evals/*/graders/**", "plugin/.mcp.json"], "tests": ["tests/**"], "max_lines": 80,
    "version_file": "plugin/.claude-plugin/plugin.json"}}


def bump(repo: Path, v: str = "0.2.0"):
    f = repo / "plugin/.claude-plugin/plugin.json"
    f.write_text(f.read_text().replace('"0.1.0"', f'"{v}"'))


def gate(repo: Path, *ev) -> list[str]:
    return kanna_gate.judge(repo, "main", list(ev), False)


def test_gate_passes_deterministic_fixes_and_stops_other_grader_edits(tmp_path):
    repo = git_repo(tmp_path, SUBSCRIPTION)
    # base に、決まった直しで直せる外れ（arm: both が無い）を入れておく
    subprocess.run(["git", "-C", str(repo), "checkout", "-q", "main"], check=True)
    q = repo / "plugin/evals/quiet/graders/01.md"
    q.write_text(q.read_text().replace("arm: both\n", ""))
    write(repo, "plugin/evals/quiet/graders/02.md", "---\ntype: regex\npattern: '見積'\n---\nx\n")
    commit(repo, "base2")
    subprocess.run(["git", "-C", str(repo), "checkout", "-q", "-B", "work"], check=True)
    kanna_fix.main([str(repo / "plugin"), "--write"])
    bump(repo)
    commit(repo)
    assert gate(repo) == []                                         # 決まった直しだけ → main に入れてよい
    # grader を甘くする（min 1 → min 0）のは、人の確認に回す
    g = repo / "plugin/evals/fires/graders/01.md"
    g.write_text(g.read_text().replace("min: 1", "min: 0"))
    commit(repo)
    assert any("人の確認が要る物" in w for w in gate(repo))


def test_gate_requires_matching_adopted_evidence_for_skill_changes(tmp_path):
    repo = git_repo(tmp_path, SUBSCRIPTION)
    base_hash = kanna_run.plugin_hash(repo / "plugin")
    sk = repo / "plugin/skills/invoice-check/SKILL.md"
    sk.write_text(sk.read_text().replace("と言われたときに使う", "と言われたときは必ずこのスキルを使う"))
    bump(repo)
    commit(repo)
    assert any("A/B の証拠" in w for w in gate(repo))                  # 証拠が無い
    head_hash = kanna_run.plugin_hash(repo / "plugin")
    ev = {"target": ["fires"], "control": {"plugin_hash": base_hash, "passes": {"fires": [4, 20]}},
          "candidate": {"plugin_hash": head_hash, "passes": {"fires": [10, 10]}}, "verdict": "adopt"}
    ef = tmp_path / "ev.json"
    ef.write_text(json.dumps(ev))
    assert gate(repo, ef) == []                                     # 採れる証拠がある
    ev["candidate"]["passes"] = {"fires": [5, 10]}                  # 「adopt」と書いてあっても、数から計算し直す
    ef.write_text(json.dumps(ev))
    assert any("判定が unclear" in w for w in gate(repo, ef))
    ev["candidate"]["passes"] = {"fires": [10, 10]}
    ef.write_text(json.dumps(ev))
    sk.write_text(sk.read_text() + "\n測った後に足した 1 行\n")      # 測った後に変えた
    commit(repo)
    assert any("HEAD の版を測っていません" in w for w in gate(repo, ef))


def test_gate_stops_removed_cases_unbumped_version_and_pr_mode(tmp_path):
    repo = git_repo(tmp_path, SUBSCRIPTION)
    shutil.rmtree(repo / "plugin/evals/quiet")
    commit(repo)
    w = gate(repo)
    assert any("eval のケースを消しています" in x for x in w) and any("版を上げていません" in x for x in w)
    sub = dict(SUBSCRIPTION, apply=dict(SUBSCRIPTION["apply"], mode="pr"))
    repo2 = git_repo(tmp_path / "b", sub)
    bump(repo2)
    commit(repo2)
    assert any("apply.mode が pr" in x for x in gate(repo2))
    # 作業の枝で購読を緩めても効かない（base の購読を読む）
    write(repo2, ".kanna.json", json.dumps(SUBSCRIPTION))
    commit(repo2)
    assert any("apply.mode が pr" in x for x in gate(repo2))


def test_loop_skill_keeps_ledger_and_adds_missing_cases():
    # 2026-11-30 の fude の回で分かったこと：台帳を戻して記録を失った・版の決め打ちでゲートが pr になった
    skill = (KANNA / "skills/kanna-loop/SKILL.md").read_text(encoding="utf-8")
    assert "1b. **足りないケース**" in skill and "QG01" in skill
    assert "ledger.jsonl" in skill and "消さずにコミットに含める" in skill
    assert "版の決め打ち" in skill
    assert "台帳だけで 1 コミット" in skill                         # 2026-12-05：直す物が無い回の記録も main に残す


def test_gate_lets_ledger_only_rounds_in_without_bump_and_keeps_ledger_append_only(tmp_path):
    # 2026-12-05 の回：直す物が無い回の台帳の行が、版を上げていないので main に入れられず手元に残った
    repo = git_repo(tmp_path, SUBSCRIPTION)
    subprocess.run(["git", "-C", str(repo), "checkout", "-q", "main"], check=True)
    write(repo, "plugin/evals/ledger.jsonl", '{"ts": "2026-11-30", "model": "haiku"}\n')
    commit(repo, "base2")
    subprocess.run(["git", "-C", str(repo), "checkout", "-q", "-B", "work"], check=True)
    led = repo / "plugin/evals/ledger.jsonl"
    led.write_text(led.read_text() + '{"ts": "2026-12-05", "model": "haiku"}\n')
    commit(repo)
    assert gate(repo) == []                                          # 台帳に足しただけ → 版を上げなくてよい
    led.write_text('{"ts": "2026-12-05", "model": "haiku"}\n')        # 前の回の記録を消す
    commit(repo)
    assert any("台帳の行を消しています" in w for w in gate(repo))
    led.write_text('{"ts": "2026-11-30", "model": "haiku"}\n{"ts": "2026-12-05", "model": "haiku"}\n')
    t = repo / "tests/test_x.py"
    t.write_text(t.read_text() + "\n\ndef test_y():\n    assert True\n")  # 台帳のほかも変えたら、今までどおり版が要る
    commit(repo)
    assert any("版を上げていません" in w for w in gate(repo))
