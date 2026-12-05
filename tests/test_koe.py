"""koe の道具（scripts/koe.py）のテスト。利用料を使わない。

声を残す（M）→ 数える（A）→ 知識に足す・閉じる（E・K）→ 次の声で知識が返る、の輪が回ることを見る。
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
KOE = ROOT / "plugins" / "koe"
sys.path.insert(0, str(KOE / "scripts"))

import koe  # noqa: E402


@pytest.fixture
def h(tmp_path, monkeypatch):
    home = tmp_path / "koehome"
    monkeypatch.setenv("KOE_HOME", str(home))
    monkeypatch.setenv("KOE_NOW", "2026-12-03T10:00:00+09:00")
    return home


def run(capsys, *args) -> str:
    assert koe.main(list(args)) == 0
    return capsys.readouterr().out


def inbox(h: Path) -> list[dict]:
    return koe.read_jsonl(h / "inbox.jsonl")


def test_add_writes_voice_with_ids(h, capsys):
    out = json.loads(run(capsys, "add", "--plugin", "konomi", "--kind", "no-trigger", "--text", "LP で呼ばれない",
                         "--want", "konomi で作る"))
    assert out["added"] == "v-20261203-001" and out["known"] == []
    run(capsys, "add", "--plugin", "konomi", "--kind", "output", "--text", "見出しが崩れる")
    rows = inbox(h)
    assert [r["id"] for r in rows] == ["v-20261203-001", "v-20261203-002"]
    assert rows[0]["status"] == "new" and rows[0]["want"] == "konomi で作る"


def test_eval_grader_shape_matches_inbox(h, capsys):
    """evals/koe-records の regex は、受け箱の行の並び（plugin の次に kind）に当てている。"""
    run(capsys, "add", "--plugin", "konomi", "--kind", "no-trigger", "--text", "x")
    line = (h / "inbox.jsonl").read_text(encoding="utf-8")
    assert '"plugin": "konomi", "kind": "no-trigger"' in line


def test_bad_plugin_name_and_kind_are_refused(h, capsys):
    with pytest.raises(SystemExit):
        koe.main(["add", "--plugin", "Konomi!", "--kind", "no-trigger", "--text", "x"])
    with pytest.raises(SystemExit):
        koe.main(["add", "--plugin", "konomi", "--kind", "bug", "--text", "x"])
    assert not (h / "inbox.jsonl").exists()


def test_loop_knowledge_is_returned_on_next_voice(h, capsys):
    run(capsys, "add", "--plugin", "konomi", "--kind", "no-trigger", "--text", "「LP を作って」で konomi が呼ばれない")
    kid = json.loads(run(capsys, "know-add", "--plugin", "konomi", "--kind", "no-trigger", "--title", "「LP を作って」で konomi が呼ばれない",
        "--workaround", "/konomi:konomi と直接呼ぶ", "--voices", "v-20261203-001", "--eval-candidate"))["added"].split("/")[1]
    assert re.fullmatch(r"K-20261203-[0-9a-f]{4}", kid)
    assert inbox(h)[0]["status"] == "known" and inbox(h)[0]["ref"] == f"konomi/{kid}"
    out = json.loads(run(capsys, "add", "--plugin", "konomi", "--kind", "no-trigger",
                         "--text", "LP を作ってと言ったのに konomi が呼ばれなかった"))
    assert out["known"] and out["known"][0]["id"] == kid
    assert out["known"][0]["workaround"] == "/konomi:konomi と直接呼ぶ"
    # 別のプラグインの知識は返さない
    out = json.loads(run(capsys, "add", "--plugin", "fude", "--kind", "no-trigger", "--text", "LP を作っても呼ばれない"))
    assert out["known"] == []


def test_unrelated_voice_does_not_match(h, capsys):
    run(capsys, "know-add", "--plugin", "konomi", "--kind", "no-trigger", "--title", "「LP を作って」で konomi が呼ばれない")
    out = json.loads(run(capsys, "add", "--plugin", "konomi", "--kind", "output", "--text", "配色が暗すぎて読めない"))
    assert out["known"] == []


def test_stats_counts_only_new(h, capsys):
    run(capsys, "add", "--plugin", "konomi", "--kind", "no-trigger", "--text", "a")
    run(capsys, "add", "--plugin", "konomi", "--kind", "no-trigger", "--text", "b")
    run(capsys, "add", "--plugin", "fude", "--kind", "output", "--text", "c")
    run(capsys, "mark", "v-20261203-003", "--status", "dropped", "--ref", "再現の手がかりが無い")
    st = json.loads(run(capsys, "stats", "--json"))
    assert st["new"] == {"konomi": {"no-trigger": 2}}
    assert inbox(h)[2]["ref"] == "再現の手がかりが無い"


def test_mark_unknown_id_changes_nothing(h, capsys):
    run(capsys, "add", "--plugin", "konomi", "--kind", "flow", "--text", "a")
    before = (h / "inbox.jsonl").read_text(encoding="utf-8")
    with pytest.raises(SystemExit):
        koe.main(["mark", "v-20261203-001", "v-99999999-999", "--status", "known"])
    assert (h / "inbox.jsonl").read_text(encoding="utf-8") == before


def test_know_update_resolve_issue_and_voices(h, capsys):
    run(capsys, "add", "--plugin", "konomi", "--kind", "no-trigger", "--text", "a")
    kid = json.loads(run(capsys, "know-add", "--plugin", "konomi", "--kind", "no-trigger", "--title", "t"))["added"].split("/")[1]
    run(capsys, "know-update", "--plugin", "konomi", kid, "--issue", "https://example.invalid/1",
        "--add-voices", "v-20261203-001", "--note", "Issue にした")
    assert inbox(h)[0]["status"] == "filed"
    run(capsys, "know-update", "--plugin", "konomi", kid, "--status", "resolved")
    k = koe.read_jsonl(h / "knowledge" / "konomi.jsonl")[0]
    assert k["status"] == "resolved" and k["voices"] == ["v-20261203-001"] and k["notes"] == ["2026-12-03 Issue にした"]
    md = run(capsys, "know-show", "--plugin", "konomi")
    assert kid in md and "resolved" in md and "https://example.invalid/1" in md
    with pytest.raises(SystemExit):
        koe.main(["know-update", "--plugin", "konomi", "K-404", "--status", "open"])


def test_home_falls_back_to_local_dot_koe(tmp_path, monkeypatch):
    monkeypatch.delenv("KOE_HOME", raising=False)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    assert koe.home() == tmp_path / "home" / ".koe"
    (tmp_path / ".koe").mkdir()
    assert koe.home() == tmp_path / ".koe"
    monkeypatch.setenv("KOE_HOME", str(tmp_path / "x"))
    assert koe.home() == tmp_path / "x"


def test_broken_jsonl_is_reported_not_overwritten(h, capsys):
    h.mkdir(parents=True)
    (h / "inbox.jsonl").write_text('{"id": "v-1"\n', encoding="utf-8")
    with pytest.raises(SystemExit):
        koe.main(["add", "--plugin", "konomi", "--kind", "flow", "--text", "a"])
    assert (h / "inbox.jsonl").read_text(encoding="utf-8") == '{"id": "v-1"\n'


def test_scaffolds_run_and_seed_valid_data(tmp_path):
    """eval の scaffold が空の作業フォルダで流れ、koe.py が読める物を置く。"""
    for case in ["koe-records", "koe-returns-known", "review-asks-first"]:
        work = tmp_path / case
        work.mkdir()
        subprocess.run(["bash", str(KOE / "evals" / case / "scaffold.sh")], cwd=work, check=True)
        assert (work / ".koe").is_dir()
        for p in (work / ".koe").rglob("*.jsonl"):
            assert koe.read_jsonl(p)
    rows = koe.read_jsonl(tmp_path / "review-asks-first" / ".koe" / "inbox.jsonl")
    assert sum(r["plugin"] == "konomi" for r in rows) == 2


def test_known_scaffold_is_found_by_search(tmp_path):
    work = tmp_path / "w"
    work.mkdir()
    subprocess.run(["bash", str(KOE / "evals" / "koe-returns-known" / "scaffold.sh")], cwd=work, check=True)
    hits = koe.search(work / ".koe", "konomi", "ランディングページを作ってと頼んだのに konomi が呼ばれなかった")
    assert hits and hits[0]["id"] == "K-001"


def test_skills_point_at_the_script():
    for s in ["koe", "koe-review"]:
        text = (KOE / "skills" / s / "SKILL.md").read_text(encoding="utf-8")
        assert '${CLAUDE_PLUGIN_ROOT}/scripts/koe.py' in text


def test_knowledge_ids_do_not_collide(h, capsys):
    """チームの何人かが同じ日に足しても、知識の id がぶつからない。"""
    ids = {json.loads(run(capsys, "know-add", "--plugin", "konomi", "--kind", "flow", "--title", f"t{i}"))["added"]
           for i in range(30)}
    assert len(ids) == 30


def test_union_merged_duplicates_keep_newest(h, capsys):
    """git の union merge で同じ知識が 2 行残ったら、updated の新しい方を使い、書くときに 1 行に戻す。"""
    p = h / "knowledge" / "konomi.jsonl"
    old = {"id": "K-20261201-aaaa", "plugin": "konomi", "kind": "no-trigger", "title": "t", "status": "open",
           "voices": ["v-1"], "updated": "2026-12-01T10:00:00+09:00", "notes": []}
    new = dict(old, status="resolved", updated="2026-12-02T10:00:00+09:00")
    other = dict(old, id="K-20261201-bbbb", title="u")
    koe.write_jsonl(p, [new, other, old])  # 古い行が後ろに来ても、新しい方が勝つ
    ks = koe.read_knowledge(p)
    assert [k["id"] for k in ks] == ["K-20261201-aaaa", "K-20261201-bbbb"] and ks[0]["status"] == "resolved"
    run(capsys, "know-update", "--plugin", "konomi", "K-20261201-bbbb", "--note", "n")
    assert len(koe.read_jsonl(p)) == 2


def test_home_reports_git(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("KOE_HOME", str(tmp_path / "k"))
    assert json.loads(run(capsys, "home"))["git"] is False
    (tmp_path / "k" / ".git").mkdir(parents=True)
    out = json.loads(run(capsys, "home"))
    assert out["git"] is True and out["exists"] is True
    # 親のフォルダが git なだけ（ホームを dotfiles で管理している、など）では、分け合いとみなさない
    monkeypatch.setenv("KOE_HOME", str(tmp_path / "k" / "sub" / ".koe"))
    assert json.loads(run(capsys, "home"))["git"] is False
