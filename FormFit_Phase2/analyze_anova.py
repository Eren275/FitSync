"""One-way repeated-measures ANOVA for the Phase IV experiment.

Every participant used every condition, so the repeated-measures form is the
correct one: differences between people are removed from the error term.

    python analyze_anova.py               # reads data/experiment/trials.csv
Output: docs/results/ANOVA_RESULTS.md and one chart per measure.

For every measure: descriptive statistics, F, p, partial eta squared, the
Greenhouse-Geisser correction, a Friedman test as a check without the normality
assumption, and Holm-corrected paired t-tests when the ANOVA is significant.
"""
import argparse
from itertools import combinations
from pathlib import Path

import numpy as np
from scipy import stats

from config import ROOT
from experiment import CONDITIONS, TRIALS, read_trials

OUT = ROOT / "docs" / "results"
MEASURES = [("selection_time", "Selection time (s)", "lower is better"),
            ("total_time", "Total time (s)", "lower is better"),
            ("errors", "Errors", "lower is better"),
            ("ease", "Ease of choosing (1-5)", "higher is better"),
            ("satisfaction", "Satisfaction (1-5)", "higher is better"),
            ("effort", "Tiring to control (1-5)", "lower is better")]


def rm_anova(x):
    """x: participants x conditions."""
    x = np.asarray(x, float)
    n, k = x.shape
    grand = x.mean()
    ss_cond = n * ((x.mean(0) - grand) ** 2).sum()
    ss_subj = k * ((x.mean(1) - grand) ** 2).sum()
    ss_err = ((x - grand) ** 2).sum() - ss_cond - ss_subj
    df1, df2 = k - 1, (k - 1) * (n - 1)
    if ss_err < 1e-12:                       # identical pattern for everybody: F is not defined
        return {"F": float("nan"), "p": float("nan"), "df1": df1, "df2": df2, "eta": float("nan"),
                "eps": float("nan"), "p_gg": float("nan"), "ss": (ss_cond, ss_subj, max(ss_err, 0.0))}
    f = (ss_cond / df1) / (ss_err / df2)
    s = np.cov(x, rowvar=False)
    centred = s - s.mean(0) - s.mean(1)[:, None] + s.mean()
    eps = float(np.clip(np.trace(centred) ** 2 / (df1 * (centred ** 2).sum()), 1 / df1, 1))
    return {"F": float(f), "p": float(stats.f.sf(f, df1, df2)), "df1": df1, "df2": df2,
            "eta": float(ss_cond / (ss_cond + ss_err)), "eps": eps,
            "p_gg": float(stats.f.sf(f, df1 * eps, df2 * eps)), "ss": (ss_cond, ss_subj, ss_err)}


def holm(ps):
    order, out, worst = np.argsort(ps), [0.0] * len(ps), 0.0
    for rank, i in enumerate(order):
        worst = max(worst, min(1.0, ps[i] * (len(ps) - rank)))
        out[i] = worst
    return out


def pairwise(x):
    pairs = list(combinations(range(x.shape[1]), 2))
    rows = []
    for a, b in pairs:
        d = x[:, a] - x[:, b]
        if d.std(ddof=1) < 1e-12:
            rows.append((a, b, d.mean(), float("nan"), 1.0 if abs(d.mean()) < 1e-12 else 0.0))
        else:
            t = stats.ttest_rel(x[:, a], x[:, b])
            rows.append((a, b, d.mean(), float(t.statistic), float(t.pvalue)))
    return [(*r, q) for r, q in zip(rows, holm([r[4] for r in rows]))]


def matrix(rows, key):
    """Only participants who finished all three conditions."""
    people = sorted({r["participant"] for r in rows})
    data = {(r["participant"], r["condition"]): float(r[key]) for r in rows}
    full = [p for p in people if all((p, c) in data for c in CONDITIONS)]
    return full, np.array([[data[p, c] for c in CONDITIONS] for p in full])


def fmt_p(p):
    return "p < .001" if p < 0.001 else f"p = {p:.3f}"


def chart(x, title, note, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(6, 3.8), dpi=150)
    for row in x:                                              # one thin line per participant
        ax.plot(range(x.shape[1]), row, color="#9aa7b8", lw=1, marker="o", ms=4, zorder=1)
    m = x.mean(0)
    ci = stats.t.ppf(0.975, len(x) - 1) * x.std(0, ddof=1) / np.sqrt(len(x))
    ax.errorbar(range(x.shape[1]), m, yerr=ci, fmt="o", color="#0f766e", ms=9, capsize=6, lw=2, zorder=2,
                label="Mean and 95% CI")
    ax.set_xticks(range(x.shape[1]), [c.capitalize() for c in CONDITIONS])
    ax.set_xlim(-0.4, x.shape[1] - 0.6)
    ax.set_title(f"{title}, {note}", fontsize=11, loc="left")
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(axis="y", color="#e5e9ef")
    ax.set_axisbelow(True)
    ax.legend(frameon=False, fontsize=8)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def analyse(rows, out=OUT):
    people, _ = matrix(rows, "total_time")
    if len(people) < 3:
        raise SystemExit(f"Only {len(people)} participant(s) finished all three conditions. ANOVA needs at least 3; "
                         "the assignment asks for 5. Run experiment.py first.")
    out.mkdir(parents=True, exist_ok=True)
    n = len(people)
    md = ["# Experiment results (repeated-measures ANOVA)", "",
          f"Participants: {n} ({', '.join(people)}). Each one used all three conditions in a counterbalanced order.", "",
          "Conditions: **keyboard** (baseline), **gesture** (touchless, no adaptation), "
          "**adaptive** (gestures + gaze focus + expression-based adaptation).", "", "## Summary", "",
          "| Measure | Keyboard M (SD) | Gesture M (SD) | Adaptive M (SD) | F | p | p (GG) | partial eta² | Friedman p |",
          "|---|---|---|---|---|---|---|---|---|"]
    details = []
    for key, title, note in MEASURES:
        _, x = matrix(rows, key)
        r = rm_anova(x)
        cells = " | ".join(f"{m:.2f} ({s:.2f})" for m, s in zip(x.mean(0), x.std(0, ddof=1)))
        chart(x, title, note, out / f"{key}.png")
        if np.isnan(r["F"]):
            md.append(f"| {title} | {cells} | - | - | - | - | - |")
            details += [f"### {title}", "", "The pattern was identical for every participant, so there is no error "
                        "variance and F cannot be calculated. Report the means only.", "", f"![{title}]({key}.png)", ""]
            continue
        fr = stats.friedmanchisquare(*x.T).pvalue
        sig = r["p_gg"] < 0.05
        md.append(f"| {title} | {cells} | F({r['df1']}, {r['df2']}) = {r['F']:.2f} | {r['p']:.3f} | {r['p_gg']:.3f} "
                  f"| {r['eta']:.2f} | {fr:.3f} |")
        best = CONDITIONS[int(x.mean(0).argmin() if note.startswith("lower") else x.mean(0).argmax())]
        details += [f"### {title}", "",
                    f"F({r['df1']}, {r['df2']}) = {r['F']:.2f}, {fmt_p(r['p'])}, partial eta² = {r['eta']:.2f} "
                    f"(Greenhouse-Geisser epsilon = {r['eps']:.2f}, corrected {fmt_p(r['p_gg'])}). "
                    + (f"The conditions differ significantly; the best mean was **{best}**." if sig else
                       "No significant difference was found. With a sample this small, that does not show the "
                       "conditions are equal."), ""]
        ss = r["ss"]
        details += ["| Source | SS | df | MS |", "|---|---|---|---|",
                    f"| Condition | {ss[0]:.2f} | {r['df1']} | {ss[0] / r['df1']:.2f} |",
                    f"| Participants | {ss[1]:.2f} | {n - 1} | {ss[1] / (n - 1):.2f} |",
                    f"| Error | {ss[2]:.2f} | {r['df2']} | {ss[2] / r['df2']:.2f} |", ""]
        if sig:
            details += ["| Comparison | Mean difference | t | p (Holm) |", "|---|---|---|---|"]
            details += [f"| {CONDITIONS[a]} - {CONDITIONS[b]} | {d:.2f} | {t:.2f} | {q:.3f} |"
                        for a, b, d, t, _, q in pairwise(x)] + [""]
        details += [f"![{title}]({key}.png)", ""]
    md += ["", "Significance is judged at .05 on the Greenhouse-Geisser p value. Six measures were tested, so one "
           "isolated result just below .05 should be read with caution.", "", "## Details", "", *details,
           "## Limits", "", f"- {n} participants is a small sample: only large effects can be detected.",
           "- Ratings are ordinal, so the Friedman p value is the safer one for them.",
           "- Participants knew which condition they were using, which can influence ratings."]
    path = out / "ANOVA_RESULTS.md"
    path.write_text("\n".join(md) + "\n", encoding="utf-8")
    return path


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", type=Path, default=TRIALS)
    ap.add_argument("--out", type=Path, default=OUT)
    a = ap.parse_args()
    print("written:", analyse(read_trials(a.csv), a.out))
