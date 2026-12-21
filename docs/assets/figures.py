"""Build the README figures.

Run from the repo root: .venv-docs\\Scripts\\python -B docs/assets/figures.py
The raw inputs (artifacts/, outputs/) are git-ignored, so the numbers the figures need are
snapshotted into docs/assets/figure_data.json. Without the raw inputs the script plots the snapshot.
"""
import json
import re
from datetime import datetime, timedelta
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs" / "assets"
SNAPSHOT = OUT / "figure_data.json"
RUN = ROOT / "artifacts" / "runs" / "20261221-0034-night-09842198"
DIAG = ROOT / "artifacts" / "runs" / "20261220-1445-23-one-r4"
NIGHT_START = "00:34:09"

# Reference palette (dataviz skill): slot 1 = PolyStrata, slot 2 = llama.cpp, gray = other condition.
POLY, LLAMA, GRAY = "#257de0", "#f47230", "#b4b4b4"
GOOD, BAD = "#0aac23", "#dc3c3d"
INK, INK2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"

plt.rcParams.update({
    "font.family": "Malgun Gothic", "axes.unicode_minus": False, "font.size": 10,
    "axes.edgecolor": AXIS, "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2,
    "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8, "axes.axisbelow": True,
    "axes.spines.top": False, "axes.spines.right": False, "figure.facecolor": "white",
    "savefig.dpi": 150, "savefig.bbox": "tight",
})


def jload(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def jlines(p):
    return [json.loads(x) for x in Path(p).read_text(encoding="utf-8").splitlines() if x.strip()]


def strip_md(s):
    return re.sub(r"^[\s*`]+|[\s*`.]+$", "", s or "")


def metrics(d):
    m = jload(ROOT / d / "metrics.json")
    lenient = sum(strip_md(r["prediction"]) == r["label"] for r in jlines(ROOT / d / "predictions.jsonl"))
    return {"acc": round(m["accuracy"] * 100, 2), "valid": round(m["valid_rate"] * 100, 2), "correct": round(m["accuracy"] * m["n"]),
            "lenient": lenient, "p50": round(m["latency_ms_p50"]), "p95": round(m["latency_ms_p95"])}


def collect():
    runs = {
        "b0_busy": "outputs/B0-polystrata-base-busy-20261220",
        "b0_idle": "results/B0-polystrata-base",
        "b0_repeat": "outputs/r24-repeat/B0-polystrata-base",
        "b0l_busy": "outputs/B0L-llamacpp-base-busy-20261220",
        "b0l_idle": "results/B0L-llamacpp-base",
        "f2l": "results/F2L-llamacpp-20261221-0034-night-09842198",
    }
    data = {"eval": {k: metrics(v) for k, v in runs.items()}}

    before = {r["id"]: r for r in jlines(ROOT / runs["b0l_idle"] / "predictions.jsonl")}
    after = {r["id"]: r for r in jlines(ROOT / runs["f2l"] / "predictions.jsonl")}
    fixed = [i for i in before if not before[i]["correct"] and after[i]["correct"]]
    format_only = sum(strip_md(before[i]["prediction"]) == before[i]["label"] for i in fixed)
    data["changes"] = {"format_only": format_only, "classification": len(fixed) - format_only,
                       "broken": sum(before[i]["correct"] and not after[i]["correct"] for i in before),
                       "identical": sum(before[i]["prediction"] == after[i]["prediction"] for i in before)}
    data["lenient_b0l"] = sum(strip_md(r["prediction"]) == r["label"] for r in before.values())

    api = lambda d: round(jload(ROOT / d / "speed_api.json")["summary"]["decode_tok_s_mean"], 1)
    data["decode_api"] = {"b0_busy": api(runs["b0_busy"]), "b0_idle": api(runs["b0_idle"]), "b0l_idle": api(runs["b0l_idle"])}

    summary = jload(RUN / "summary.json")
    data["train"] = {
        "loss": [round(r["loss"], 4) for r in jlines(RUN / "train_log.jsonl")],
        "seconds": [round(r["seconds"], 1) for r in jlines(RUN / "train_log.jsonl")],
        "smoke_seconds": [round(r["seconds"], 1) for r in jlines(RUN / "smoke" / "train_log.jsonl")],
        "eval_before": round(summary["eval_loss_before"], 3), "eval_after": round(summary["eval_loss_after"], 3),
        "wall_s": round(summary["wall_seconds"]),
    }

    night = jload(RUN / "night_summary.json")
    data["train"]["g1_s_per_step"] = round(night["stages"]["g1"]["seconds_per_step"], 1)
    buckets = {}
    for r in jlines(RUN / "resources.jsonl"):
        b = buckets.setdefault(int(r["elapsed_s"] // 15), [r["ram_free_mib"], r["gpu_used_mib"]])
        b[0], b[1] = min(b[0], r["ram_free_mib"]), max(b[1], r["gpu_used_mib"])
    data["night"] = {
        "t_s": [k * 15 for k in sorted(buckets)],
        "ram_free_mib": [buckets[k][0] for k in sorted(buckets)],
        "gpu_used_mib": [buckets[k][1] for k in sorted(buckets)],
        "smoke_end_s": night["stages"]["smoke_r16"]["elapsed_s"],
        "end_s": night["elapsed_s"], "min_ram_mib": night["min_ram_mib"], "max_vram_mib": night["max_vram_mib"],
        "smoke_load_s": jload(RUN / "smoke" / "summary.json")["load_seconds"], "full_load_s": summary["load_seconds"],
    }
    diag = jlines(DIAG / "resources.jsonl")
    data["diag"] = {"t_s": [round(r["elapsed_s"], 2) for r in diag], "ram_free_mib": [r["ram_free_mib"] for r in diag]}
    SNAPSHOT.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return data


def label_bars(ax, bars, fmt, horizontal=False):
    for b in bars:
        v = b.get_width() if horizontal else b.get_height()
        if horizontal:
            ax.text(v, b.get_y() + b.get_height() / 2, " " + fmt(v), va="center", ha="left", color=INK, fontsize=9)
        else:
            ax.text(b.get_x() + b.get_width() / 2, v, fmt(v), va="bottom", ha="center", color=INK, fontsize=10)


def title(fig, text, sub):
    """Title and subtitle at fixed inch offsets from the top; returns the tight_layout rect."""
    h = fig.get_figheight()
    fig.suptitle(text, x=0.01, y=1 - 0.1 / h, ha="left", va="top", fontsize=13, color=INK, fontweight="bold")
    fig.text(0.01, 1 - 0.42 / h, sub, ha="left", va="top", color=INK2, fontsize=9.5)
    return (0, 0, 1, 1 - 0.58 / h)


def fig_accuracy(d):
    e = d["eval"]
    fig, (a, b) = plt.subplots(1, 2, figsize=(9.5, 4.2), gridspec_kw={"width_ratios": [2, 3]}, sharey=True)
    bars = a.bar(["학습 전 (B0L)", "학습 후 (F2L)"], [e["b0l_idle"]["acc"], e["f2l"]["acc"]], color=[GRAY, LLAMA], width=0.55)
    label_bars(a, bars, lambda v: f"{v:.2f}%")
    a.set_title("llama.cpp: 학습 전후 비교", loc="left", color=INK, fontsize=10.5)
    bars = b.bar(["12-20 앱 열림", "12-21 10:39 앱 닫힘", "12-21 10:54 앱 닫힘"],
                 [e["b0_busy"]["acc"], e["b0_idle"]["acc"], e["b0_repeat"]["acc"]], color=[GRAY, POLY, POLY], width=0.55)
    label_bars(b, bars, lambda v: f"{v:.2f}%")
    b.set_title("PolyStrata: 학습 전 모델 3회 (같은 모델, 답이 실행마다 흔들림)", loc="left", color=INK, fontsize=10.5)
    a.set_ylim(0, 100)
    a.set_ylabel("정확도 (%)")
    for ax in (a, b):
        ax.grid(axis="x", visible=False)
    fig.tight_layout(rect=title(fig, "banking77 385문장 분류 정확도", "엄격 채점 (라벨 문자열 정확 일치). 엔진이 다르면 정확도를 서로 빼지 않는다."))
    fig.savefig(OUT / "fig1_accuracy.png")


def fig_changes(d):
    c = d["changes"]
    fig, ax = plt.subplots(figsize=(9.5, 2.8))
    names = ["맞음 → 틀림", "틀림 → 맞음: 형식만 고침 (**라벨** 마크다운 등)", "틀림 → 맞음: 분류 자체를 고침"]
    bars = ax.barh(names, [c["broken"], c["format_only"], c["classification"]], color=[BAD, GOOD, GOOD], height=0.55)
    label_bars(ax, bars, lambda v: f"{v:.0f}개", horizontal=True)
    ax.set_xlim(0, 35)
    ax.grid(axis="y", visible=False)
    ax.set_xlabel("문장 수 (385개 중)")
    net = c["format_only"] + c["classification"] - c["broken"]
    fig.tight_layout(rect=title(fig, f"학습 후 답이 바뀐 문장: 순증 +{net}개", f"llama.cpp, 학습 전 (B0L) 대비 학습 후 (F2L). 나머지 {385 - c['format_only'] - c['classification'] - c['broken']}개는 맞고 틀림이 그대로다 (답까지 같은 문장 {c['identical']}개)."))
    fig.savefig(OUT / "fig2_changes.png")


def fig_training(d):
    t = d["train"]
    steps = list(range(1, len(t["loss"]) + 1))
    avg = [sum(t["loss"][max(0, i - 9):i + 1]) / len(t["loss"][max(0, i - 9):i + 1]) for i in range(len(t["loss"]))]
    fig, (a, b) = plt.subplots(2, 1, figsize=(9.5, 6.4), sharex=True, gridspec_kw={"height_ratios": [3, 2]})
    a.plot(steps, t["loss"], color=POLY, alpha=0.35, linewidth=1.2, label="step별 학습 loss (예시 4개 평균)")
    a.plot(steps, avg, color=POLY, linewidth=2.2, label="최근 10 step 이동 평균")
    a.plot([0, 60], [t["eval_before"], t["eval_after"]], "o", color=LLAMA, markersize=8, label="평가 loss (평가셋 100개)")
    a.annotate(f"평가 loss {t['eval_before']}", (0, t["eval_before"]), xytext=(6, 8), textcoords="offset points", color=INK, fontsize=9)
    a.annotate(f"{t['eval_after']}", (60, t["eval_after"]), xytext=(-10, 10), textcoords="offset points", color=INK, fontsize=9, ha="right")
    a.set_ylabel("loss")
    a.set_ylim(0, 1.6)
    a.legend(frameon=False, loc="upper right", fontsize=9)
    b.plot(steps, t["seconds"], color=POLY, linewidth=2, label="본 학습 60 step")
    b.plot(range(1, 6), t["smoke_seconds"], color=LLAMA, linewidth=2, marker="o", markersize=6, label="스모크 5 step (속도 기준 G1)")
    b.axhline(t["g1_s_per_step"], color=INK2, linewidth=0.8)
    b.text(60, t["g1_s_per_step"] + 6, f"스모크 step 2~5 평균 {t['g1_s_per_step']:.0f}초 → 90분 예산이면 {5400 // t['g1_s_per_step']:.0f} step, 최소값 60 step 적용", ha="right", color=INK2, fontsize=9)
    b.set_ylabel("step당 초")
    b.set_xlabel("step (batch 1 × grad_accum 4 = 예시 4개)")
    b.set_ylim(0, 320)
    b.set_xlim(-1, 61)
    b.legend(frameon=False, loc="upper center", fontsize=9)
    fig.tight_layout(rect=title(fig, f"LoRA 학습 60 step: {t['wall_s'] / 60:.0f}분, 평가 loss {t['eval_before']} → {t['eval_after']}",
          "RTX 5060 Laptop 8GB, 12-21 새벽. step 9부터는 대부분 47초 안팎으로, 스모크로 잡은 132초보다 훨씬 빨랐다."))
    fig.savefig(OUT / "fig3_training.png")


def fig_memory(d):
    n = d["night"]
    start = datetime.strptime(NIGHT_START, "%H:%M:%S")
    clock = lambda s: start + timedelta(seconds=s)
    xs = [clock(s) for s in n["t_s"]]
    fig, (a, b) = plt.subplots(2, 1, figsize=(9.5, 5.8), sharex=True, gridspec_kw={"height_ratios": [3, 2]})
    for ax in (a, b):
        ax.axvspan(clock(0), clock(n["smoke_load_s"]), color="#f3f3f3", linewidth=0)
        ax.axvspan(clock(n["smoke_end_s"]), clock(n["smoke_end_s"] + n["full_load_s"]), color="#f3f3f3", linewidth=0)
    a.plot(xs, [v / 1024 for v in n["ram_free_mib"]], color=POLY, linewidth=1.6)
    a.axhline(0.5, color=BAD, linewidth=1)
    a.text(clock(n["end_s"]), 0.8, "보호 기준 512 MiB (이 밑으로 가면 학습을 멈춤)", ha="right", color=BAD, fontsize=9)
    low = min(range(len(n["ram_free_mib"])), key=n["ram_free_mib"].__getitem__)
    a.annotate(f"최저 {n['min_ram_mib']} MiB", (xs[low], n["ram_free_mib"][low] / 1024), xytext=(12, 150), textcoords="offset points",
               color=INK, fontsize=9, arrowprops={"arrowstyle": "-", "color": INK2, "linewidth": 0.8})
    a.text(clock(n["smoke_load_s"] / 2), 20.6, "스모크\n모델 로드", ha="center", va="top", color=INK2, fontsize=9)
    a.text(clock(n["smoke_end_s"] + n["full_load_s"] / 2), 20.6, "본 학습\n모델 로드", ha="center", va="top", color=INK2, fontsize=9)
    a.text(clock((n["smoke_end_s"] + n["full_load_s"] + n["end_s"]) / 2), 20.6, "평가 · 학습 60 step · 평가 · 내보내기",
           ha="center", va="top", color=INK2, fontsize=9)
    a.set_ylim(0, 21)
    a.set_ylabel("가용 RAM (GiB)")
    b.plot(xs, [v / 1024 for v in n["gpu_used_mib"]], color=LLAMA, linewidth=1.6)
    b.axhline(8151 / 1024, color=INK2, linewidth=0.8)
    b.text(clock(0), 8151 / 1024 - 0.9, "VRAM 전체 8 GiB", color=INK2, fontsize=9)
    b.set_ylim(0, 8.6)
    b.set_ylabel("VRAM 사용 (GiB)")
    b.xaxis.set_major_formatter(matplotlib.dates.DateFormatter("%H:%M"))
    b.set_xlabel("12-21 시각 (회색 구간 = 모델 로드, 15초마다 가용 RAM 최솟값 · VRAM 최댓값)")
    fig.tight_layout(rect=title(fig, f"밤 실행의 메모리: VRAM은 최대 {n['max_vram_mib'] / 1024:.1f} GiB, 위험은 RAM", "모델 로드 때 가용 RAM이 19 GiB에서 0.5 GiB 근처까지 떨어진다. 학습 중에는 여유가 있다."))
    fig.savefig(OUT / "fig4_night_memory.png")


def fig_ram_start(d):
    g, n = d["diag"], d["night"]
    fig, (a, b) = plt.subplots(1, 2, figsize=(9.5, 3.8), sharey=True, gridspec_kw={"width_ratios": [2, 3]})
    a.plot(g["t_s"], [v / 1024 for v in g["ram_free_mib"]], color=GRAY, linewidth=2)
    a.set_title("12-20 14:45 앱 켜짐: 27초 만에 중단", loc="left", color=INK, fontsize=10.5)
    a.set_xlabel("시작 후 초")
    first = [(t, r) for t, r in zip(n["t_s"], n["ram_free_mib"]) if t <= n["smoke_load_s"]]
    b.plot([t / 60 for t, _ in first], [r / 1024 for _, r in first], color=POLY, linewidth=2)
    b.set_title("12-21 00:34 앱 닫음: 스모크 모델 로드 18분", loc="left", color=INK, fontsize=10.5)
    b.set_xlabel("시작 후 분")
    for ax in (a, b):
        ax.axhline(0.5, color=BAD, linewidth=1, label="보호 기준 512 MiB")
    a.annotate(f"{g['ram_free_mib'][-1]} MiB에서 중단", (g["t_s"][-1], g["ram_free_mib"][-1] / 1024), xytext=(-20, 45),
               textcoords="offset points", ha="right", color=INK, fontsize=9, arrowprops={"arrowstyle": "-", "color": INK2, "linewidth": 0.8})
    a.text(0, g["ram_free_mib"][0] / 1024 + 0.6, f"시작 {g['ram_free_mib'][0] / 1024:.1f} GiB", color=INK, fontsize=9)
    b.legend(frameon=False, loc="upper right", fontsize=9)
    a.set_ylim(0, 21)
    a.set_ylabel("가용 RAM (GiB)")
    fig.tight_layout(rect=title(fig, "같은 모델 로드, 시작할 때의 가용 RAM이 달랐다", "모델 로드는 RAM을 15 GiB 넘게 쓴다. 1.8 GiB로 시작하면 버틸 수 없다."))
    fig.savefig(OUT / "fig5_ram_at_start.png")


def fig_speed(d):
    e, s = d["eval"], d["decode_api"]
    fig, (a, b) = plt.subplots(1, 2, figsize=(9.5, 4.4), gridspec_kw={"width_ratios": [2, 3]})
    names = ["PolyStrata 앱 열림", "PolyStrata 앱 닫힘", "llama.cpp 앱 닫힘"]
    bars = a.barh(names[::-1], [s["b0l_idle"], s["b0_idle"], s["b0_busy"]], color=[LLAMA, POLY, GRAY], height=0.55)
    label_bars(a, bars, lambda v: f"{v:.1f}", horizontal=True)
    a.set_xlim(0, 100)
    a.set_xlabel("생성 속도 (토큰/초, 높을수록 좋음)")
    a.set_title("답을 만드는 속도 (최대 128토큰, 같은 API 벤치마크)", loc="left", color=INK, fontsize=10.5)
    rows = [("PolyStrata 앱 열림", "b0_busy", GRAY), ("PolyStrata 앱 닫힘", "b0_idle", POLY),
            ("llama.cpp 앱 열림", "b0l_busy", GRAY), ("llama.cpp 앱 닫힘", "b0l_idle", LLAMA), ("llama.cpp+LoRA 앱 닫힘", "f2l", LLAMA)][::-1]
    ys = range(len(rows))
    b.barh([r[0] for r in rows], [e[r[1]]["p50"] for r in rows], color=[r[2] for r in rows], height=0.55)
    b.plot([e[r[1]]["p95"] for r in rows], list(ys), "|", color=INK, markersize=14, markeredgewidth=2, label="느린 쪽 5% (p95)")
    for y, r in zip(ys, rows):
        b.text(e[r[1]]["p95"], y + 0.3, f" {e[r[1]]['p50']:,} / {e[r[1]]['p95']:,}", color=INK, fontsize=8.5)
    b.set_xlim(0, 4900)
    b.set_xlabel("응답 시간 (ms, 낮을수록 좋음)")
    b.set_title("분류 한 문장의 응답 시간 (385문장)", loc="left", color=INK, fontsize=10.5)
    b.legend(frameon=False, loc="lower right", fontsize=9)
    for ax in (a, b):
        ax.grid(axis="y", visible=False)
    fig.tight_layout(rect=title(fig, "두 엔진의 속도: 앱을 닫은 같은 조건에서는 PolyStrata 생성 속도가 2.3배",
          "학습 전 모델. 회색 = 앱이 열린 상태. 막대 = 중간값, 숫자 = 중간값 / 느린 쪽 5% (ms)."))
    fig.savefig(OUT / "fig6_engine_speed.png")


if __name__ == "__main__":
    data = collect() if RUN.exists() and (ROOT / "outputs").exists() else jload(SNAPSHOT)
    for f in (fig_accuracy, fig_changes, fig_training, fig_memory, fig_ram_start, fig_speed):
        f(data)
    print(json.dumps({k: data[k] for k in ("eval", "changes", "lenient_b0l", "decode_api")}, ensure_ascii=False))
