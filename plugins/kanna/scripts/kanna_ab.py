#!/usr/bin/env python3
"""直す前の版（対照）と直した版を、同じ命令で続けて流し、効いたか・下がったかを決める（証拠を残す）。

前の回の記録とだけ比べると、時のぶれ（同じ版が 5/5・3/10・1/5 と動いた。kanna の R6）と直しの効き目を
区別できない。ここでは、同じケースを同じ回数、対照と直した版の両方で流し、ケースごとに
Fisher の正確検定で「良くなった・悪くなった」を決める。

使い方:
  python3 kanna_ab.py run <対照のフォルダ> <直した版のフォルダ> --target <ケース> [--target ...]
      [--guard <ケース> ...] [--tag T] [--runs 10] [--model haiku] [--round-budget 帳簿] --yes --out 証拠.json
  python3 kanna_ab.py judge <証拠.json>     # 証拠を読み直して判定だけをし直す

  --target   直しで良くしたいケース（どれも「確かに良くなった」でなければ採らない）
  --guard    壊していないかを見るケース（どれも「確かに悪くなった」ではいけない）。省くと --tag の全部
  --tag      流すケース（--guard を省いたとき）。--target は必ず流す

判定（verdict）:
  adopt    target がどれも p < 0.1 で良くなり、どのケースも悪くなっていない
  reject   どれかが p < 0.1 で悪くなった、または全部通っていた対照より 2 割以上下がった
  unclear  上のどちらでもない（回を増やす。採らない）

終わりの値: 0 = adopt。1 = reject か unclear。2 = 使い方の誤り・流せない。
標準ライブラリだけで動く。流すのは kanna_run.py（命令・費用の上限・予算の帳簿はそちらが決める）。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import eval_ledger  # noqa: E402
import kanna_run  # noqa: E402

SURE = eval_ledger.SURE_P
DROP_FROM_PERFECT = 0.8   # 全部通っていた対照から、これより下がったら悪くなったと見る（回が少なくても）


def passes_by_case(result: dict) -> dict[str, tuple[int, int]]:
    out = {}
    for c in result.get("cases") or []:
        runs = (c.get("arms") or {}).get("with") or []
        if runs:
            k = sum(1 for r in runs if isinstance(r, dict) and float(r.get("score") or 0) >= 1 - 1e-9 and not r.get("error"))
            out[str(c.get("name"))] = (k, len(runs))
    return out


def judge(evidence: dict) -> dict:
    ctl, cand = evidence["control"]["passes"], evidence["candidate"]["passes"]
    targets = set(evidence.get("target") or [])
    rows, worse, better_targets = {}, [], set()
    for name in sorted(set(ctl) | set(cand)):
        if name not in ctl or name not in cand:
            rows[name] = {"verdict": "missing"}
            if name in targets:
                worse.append(f"{name}：片方の版で流れていない")
            continue
        (k1, n1), (k2, n2) = ctl[name], cand[name]
        p_better = eval_ledger.fisher_p(k2, n2, k1, n1)   # 直した版が良いことが偶然で起きる確率
        p_worse = eval_ledger.fisher_p(k1, n1, k2, n2)
        v = "same"
        if p_better < SURE:
            v = "better"
        if p_worse < SURE or (k1 == n1 and n2 and k2 / n2 < DROP_FROM_PERFECT):
            v = "worse"
        rows[name] = {"control": f"{k1}/{n1}", "candidate": f"{k2}/{n2}", "p_better": round(p_better, 3),
                      "p_worse": round(p_worse, 3), "verdict": v}
        if v == "worse":
            worse.append(f"{name}：{k1}/{n1} → {k2}/{n2}（p={p_worse:.2f}）")
        if v == "better" and name in targets:
            better_targets.add(name)
    if worse:
        verdict, why = "reject", worse
    elif targets and better_targets == targets:
        verdict, why = "adopt", [f"{t}：{rows[t]['control']} → {rows[t]['candidate']}（p={rows[t]['p_better']:.3f}）" for t in sorted(targets)]
    else:
        verdict, why = "unclear", [f"{t}：{rows.get(t, {}).get('control')} → {rows.get(t, {}).get('candidate')}（確かと言えない）"
                                   for t in sorted(targets - better_targets)]
    return {"verdict": verdict, "why": why, "cases": rows}


def run_arm(plugin: Path, cases_args: list[str], a, note: str) -> dict:
    """1 つの版を流し、run.json と結果を読む。"""
    out_root = Path(a.out_root)
    before = set(out_root.glob("*/")) if out_root.exists() else set()
    argv = ["run", str(plugin), *cases_args, "--runs", str(a.runs), "--model", a.model, "-j", str(a.concurrency),
            "--yes", "--note", note, "--out-root", str(out_root)]
    if a.round_budget:
        argv += ["--round-budget", str(a.round_budget)]
    if a.keep_temp:
        argv += ["--keep-temp"]
    code = kanna_run.main(argv)
    new = sorted(set(out_root.glob("*/")) - before)
    if not new or not (new[-1] / "result.json").exists():
        raise SystemExit(f"{plugin} を流せなかった（kanna_run の終わりの値 {code}）")
    d = new[-1]
    result = json.loads((d / "result.json").read_text(encoding="utf-8"))
    run = json.loads((d / "run.json").read_text(encoding="utf-8"))
    if result.get("partial"):
        raise SystemExit(f"{plugin} の回が途中で止まった（{result.get('partialReason')}）。比べに使わない")
    return {"dir": str(plugin), "out": str(d), "plugin_hash": run["plugin_hash"], "cost_usd": run.get("cost_usd", 0),
            "passes": {k: list(v) for k, v in passes_by_case(result).items()}}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("control", type=Path)
    r.add_argument("candidate", type=Path)
    r.add_argument("--target", action="append", default=[])
    r.add_argument("--guard", action="append", default=[])
    r.add_argument("--tag", action="append", default=[])
    r.add_argument("--runs", type=int, default=10)
    r.add_argument("--model", default="haiku")
    r.add_argument("--concurrency", "-j", type=int, default=5)
    r.add_argument("--round-budget", type=Path)
    r.add_argument("--keep-temp", action="store_true")
    r.add_argument("--out-root", default=".kanna/runs")
    r.add_argument("--out", type=Path, required=True)
    r.add_argument("--yes", action="store_true")
    j = sub.add_parser("judge")
    j.add_argument("evidence", type=Path)
    try:
        a = ap.parse_args(argv)
    except SystemExit as e:
        return 2 if e.code else 0

    if a.cmd == "judge":
        ev = json.loads(a.evidence.read_text(encoding="utf-8"))
        ev["passes_fixed"] = True
        for arm in ("control", "candidate"):
            ev[arm]["passes"] = {k: tuple(v) for k, v in ev[arm]["passes"].items()}
        res = judge(ev)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["verdict"] == "adopt" else 1

    if not a.yes:
        print("run は --yes が無いと流さない（2 つの版を流すので、費用は 1 回の 2 倍かかる）", file=sys.stderr)
        return 2
    if not a.target:
        print("--target が要る（何を良くしたい直しかを先に決める）", file=sys.stderr)
        return 2
    # 1 回の kanna_run で全部のケースを流すために、ケースは --tag か、1 件なら --case で選ぶ
    cases = sorted(set(a.target) | set(a.guard))
    if a.tag:
        sel = [x for t in a.tag for x in ("--tag", t)]
        runs = [sel]
    else:
        runs = [["--case", c] for c in cases]
    try:
        arms = {}
        for arm, plugin in (("control", a.control), ("candidate", a.candidate)):
            merged = {"dir": str(plugin), "outs": [], "plugin_hash": None, "cost_usd": 0.0, "passes": {}}
            for sel in runs:
                got = run_arm(plugin, sel, a, f"A/B の{('対照' if arm == 'control' else '直した版')}")
                merged["outs"].append(got["out"])
                merged["plugin_hash"] = got["plugin_hash"]
                merged["cost_usd"] = round(merged["cost_usd"] + float(got["cost_usd"] or 0), 4)
                merged["passes"].update(got["passes"])
            arms[arm] = merged
    except SystemExit as e:
        print(e, file=sys.stderr)
        return 2
    ev = {"version": 1, "target": sorted(a.target), "guard": sorted(a.guard), "model": a.model, "runs": a.runs,
          "control": arms["control"], "candidate": arms["candidate"]}
    ev["control"]["passes"] = {k: tuple(v) for k, v in ev["control"]["passes"].items()}
    ev["candidate"]["passes"] = {k: tuple(v) for k, v in ev["candidate"]["passes"].items()}
    res = judge(ev)
    ev.update(res)
    ev["cost_usd"] = round(arms["control"]["cost_usd"] + arms["candidate"]["cost_usd"], 4)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(ev, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"判定：{res['verdict']}（費用 ${ev['cost_usd']}）")
    for w in res["why"]:
        print(f"- {w}")
    print(f"証拠：{a.out}")
    return 0 if res["verdict"] == "adopt" else 1


if __name__ == "__main__":
    sys.exit(main())
