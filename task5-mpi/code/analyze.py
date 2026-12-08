#!/usr/bin/env python3
"""Step 9 of Task 5: evaluate the measurements.

Reads messungen/CC_T5_Messungen.csv, keeps only the valid cluster runs,
averages the runs of each configuration, computes speedup and parallel
efficiency, writes a summary table and draws the charts.

matplotlib is needed. It is installed in the conda environment "ml":
    conda run -n ml python code/analyze.py
"""
import argparse
import csv
from collections import defaultdict
from pathlib import Path
from statistics import mean, median

import matplotlib

matplotlib.use("Agg")  # draw into files, never open a window
import matplotlib.pyplot as plt

TASK_DIR = Path(__file__).resolve().parent.parent

# Only these measurement kinds belong to the series of steps 6 and 7.
# Pretests, the NB sweep, the control and the phase measurement are left out.
KINDS = {"fest", "wachsend", "series"}

# Colours: chart surface, text, grid, and one fixed colour and marker per line.
SURFACE, INK, INK2, MUTED, GRID, AXIS = "#fcfcfb", "#0b0b0b", "#52514e", "#898781", "#e1e0d9", "#c3c2b7"
SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100"]
MARKERS = ["o", "s", "^", "D"]

# 1, 2, 4 processes run on one Pi, then 2, 4, 8 Pis with 4 processes each.
PROC_TICKS = [1, 2, 4, 8, 16, 32]
PROC_LABELS = ["1", "2", "4\n1 Pi", "8\n2 Pis", "16\n4 Pis", "32\n8 Pis"]

plt.rcParams["font.family"] = ["Helvetica Neue", "Arial", "DejaVu Sans"]


# ---------------------------------------------------------------- data

def load_runs(csv_file):
    """Return {(example, kind, size, processes): [run, ...]}, valid cluster runs only."""
    runs = defaultdict(list)
    with open(csv_file, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            notes = [part.strip() for part in row["notiz"].split(";")]
            if row["umgebung"] != "cluster_pi3" or row["messart"] not in KINDS:
                continue
            if "valid=yes" not in notes:
                continue
            key = (row["beispiel"], row["messart"], int(row["problemgroesse"]), int(row["prozesse"]))
            runs[key].append({
                "worker": int(row["worker"]),
                "wall": float(row["zeit_wall_s"]),
                "intern": float(row["zeit_intern_s"]),
                "result": float(row["ergebnis"]),
            })
    return runs


def summarize(runs):
    """Average the runs of each configuration."""
    table = {}
    for key, group in sorted(runs.items()):
        table[key] = {
            "worker": group[0]["worker"],
            "runs": len(group),
            "wall": mean(r["wall"] for r in group),
            "wall_min": min(r["wall"] for r in group),
            "wall_max": max(r["wall"] for r in group),
            "intern": mean(r["intern"] for r in group),
            "result": mean(r["result"] for r in group),
            "result_median": median(r["result"] for r in group),
        }
    return table


def speedup_and_efficiency(t1, tp, p):
    """Return (speedup, efficiency) of a run with p processes.

    t1: time with 1 process, tp: time with p processes, both in the same unit.
    """
    speedup = t1 / tp           # how many times faster (slide set 1, slide 42)
    efficiency = speedup / p    # share of the ideal speedup that every process delivers
    return speedup, efficiency


def parallel_fraction(speedup, p):
    """Amdahl's law S = 1 / ((1 - P) + P / p), solved for the parallel portion P."""
    return None if p == 1 else (1 - 1 / speedup) / (1 - 1 / p)


def serial_fraction_scaled(scaled_speedup, p):
    """Gustafson's law S = p + (1 - p) * s', solved for the serial share s'.

    s' is the serial share of the run time on the parallel system (Gustafson 1988).
    """
    return None if p == 1 else (p - scaled_speedup) / (p - 1)


def baseline(table, example, kind, size=None):
    """Row with the fewest processes of one series (same size, if a size is given)."""
    keys = [k for k in table if k[0] == example and k[1] == kind and (size is None or k[2] == size)]
    return table[min(keys, key=lambda k: k[3])]


def add_speedups(table):
    """Add speedup and efficiency to every row of the table."""
    for (example, kind, size, procs), row in table.items():
        row["speedup_intern"] = row["efficiency_intern"] = None
        row["amdahl_p"] = row["amdahl_p_intern"] = None
        row["gustafson_s"] = row["gustafson_s_intern"] = None
        if kind == "fest":
            # Fixed problem size (Amdahl): compare with 1 process and the same size.
            base = baseline(table, example, kind, size)
            row["speedup"], row["efficiency"] = speedup_and_efficiency(base["wall"], row["wall"], procs)
            row["speedup_intern"], row["efficiency_intern"] = speedup_and_efficiency(
                base["intern"], row["intern"], procs)
            row["amdahl_p"] = parallel_fraction(row["speedup"], procs)
            row["amdahl_p_intern"] = parallel_fraction(row["speedup_intern"], procs)
            row["basis"] = "wall clock"
        elif kind == "wachsend":
            # Growing problem size (Gustafson): p processes do p times the work.
            # Doing p times the work in the same time counts as a speedup of p.
            base = baseline(table, example, kind)
            ratio, _ = speedup_and_efficiency(base["wall"], row["wall"], procs)
            row["speedup"], row["efficiency"] = procs * ratio, ratio
            ratio, _ = speedup_and_efficiency(base["intern"], row["intern"], procs)
            row["speedup_intern"], row["efficiency_intern"] = procs * ratio, ratio
            row["gustafson_s"] = serial_fraction_scaled(row["speedup"], procs)
            row["gustafson_s_intern"] = serial_fraction_scaled(row["speedup_intern"], procs)
            row["basis"] = "wall clock, scaled"
        else:
            # HPL: GFLOPS is work per time, so 1 / GFLOPS is the time per unit of work.
            # Speedup over worker nodes, as in Baun 2016.
            base = baseline(table, example, kind)
            row["speedup"], row["efficiency"] = speedup_and_efficiency(
                1 / base["result"], 1 / row["result"], row["worker"])
            row["basis"] = "GFLOPS per worker node"


# -------------------------------------------------------------- output

def print_means(table):
    print(f"{'example':<16}{'kind':<10}{'size':>11}{'procs':>6}{'nodes':>6}{'runs':>5}"
          f"{'wall s':>10}{'intern s':>10}{'result':>10}")
    for (example, kind, size, procs), row in table.items():
        print(f"{example:<16}{kind:<10}{size:>11}{procs:>6}{row['worker']:>6}{row['runs']:>5}"
              f"{row['wall']:>10.3f}{row['intern']:>10.3f}{row['result']:>10.4f}")


def write_summary(table, out_file):
    def fmt(value):
        return "" if value is None else f"{value:.4f}"

    with open(out_file, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["beispiel", "messart", "problemgroesse", "prozesse", "worker", "laeufe",
                         "zeit_wall_s", "zeit_wall_min_s", "zeit_wall_max_s", "zeit_intern_s",
                         "ergebnis", "ergebnis_median",
                         "speedup", "effizienz", "speedup_intern", "effizienz_intern",
                         "amdahl_p", "amdahl_p_intern", "gustafson_s", "gustafson_s_intern", "basis"])
        for (example, kind, size, procs), row in table.items():
            writer.writerow([example, kind, size, procs, row["worker"], row["runs"],
                             fmt(row["wall"]), fmt(row["wall_min"]), fmt(row["wall_max"]),
                             fmt(row["intern"]), fmt(row["result"]), fmt(row["result_median"]),
                             fmt(row["speedup"]), fmt(row["efficiency"]),
                             fmt(row["speedup_intern"]), fmt(row["efficiency_intern"]),
                             fmt(row["amdahl_p"]), fmt(row["amdahl_p_intern"]),
                             fmt(row["gustafson_s"]), fmt(row["gustafson_s_intern"]), row["basis"]])
    print(f"written: {out_file}")


# -------------------------------------------------------------- charts

def new_figure(title, columns=2):
    fig, axes = plt.subplots(1, columns, figsize=(5.4 * columns, 4.6), facecolor=SURFACE,
                             layout="constrained")
    fig.suptitle(title, x=0.02, ha="left", fontsize=13, fontweight="bold", color=INK)
    return fig, axes


def style(ax, title, xlabel, ylabel):
    ax.set_facecolor(SURFACE)
    ax.set_title(title, loc="left", fontsize=10, color=INK2)
    ax.set_xlabel(xlabel, color=INK2)
    ax.set_ylabel(ylabel, color=INK2)
    ax.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(AXIS)
    ax.tick_params(colors=MUTED, labelsize=9)


def process_axis(ax, ticks=PROC_TICKS, labels=PROC_LABELS):
    ax.set_xscale("log", base=2)
    ax.set_xticks(ticks, labels)
    ax.minorticks_off()


def power_of_two_axis(ax, values):
    """Logarithmic y axis, so that every doubling has the same height."""
    lowest = min(min(values), 1)
    ax.set_yscale("log", base=2)
    ticks = [2 ** k for k in range(-4, 6) if 2 ** k >= lowest / 2]
    ax.set_yticks(ticks, [f"{t:g}" for t in ticks])
    ax.set_ylim(lowest / 1.4, 45)
    ax.minorticks_off()


def draw_line(ax, x, y, index, label):
    ax.plot(x, y, color=SERIES[index], marker=MARKERS[index], linewidth=2, markersize=7,
            markeredgecolor=SURFACE, markeredgewidth=1.2, label=label)


def draw_ideal(ax, x, y):
    ax.plot(x, y, color=MUTED, linewidth=1.2, linestyle="--", label="ideal")


def finish(fig, ax, out_file):
    handles, labels = ax.get_legend_handles_labels()
    fig.legend(handles, labels, loc="outside lower center", ncol=len(labels), frameon=False,
               fontsize=9, labelcolor=INK2)
    fig.savefig(out_file, dpi=200, facecolor=SURFACE)
    plt.close(fig)
    print(f"written: {out_file}")


def plot_fixed(table, example, name, size_label, metric, out_file):
    """Speedup or efficiency with a fixed problem size, one line per size."""
    sizes = sorted({k[2] for k in table if k[0] == example and k[1] == "fest"})
    ylabel = "Speedup" if metric == "speedup" else "Parallel efficiency"
    fig, axes = new_figure(f"{name}: {ylabel.lower()} with a fixed problem size")
    panels = [(metric, "Wall-clock time (time mpirun)"), (metric + "_intern", "Internal time (MPI.Wtime)")]
    for ax, (column, subtitle) in zip(axes, panels):
        style(ax, subtitle, "MPI processes", ylabel)
        process_axis(ax)
        draw_ideal(ax, PROC_TICKS, PROC_TICKS if metric == "speedup" else [1] * len(PROC_TICKS))
        drawn = []
        for i, size in enumerate(sizes):
            procs = sorted(k[3] for k in table if k[:3] == (example, "fest", size))
            values = [table[(example, "fest", size, p)][column] for p in procs]
            draw_line(ax, procs, values, i, size_label(size))
            drawn += values
        if metric == "speedup":
            power_of_two_axis(ax, drawn)
        else:
            ax.set_ylim(0, max(1.1, max(drawn) * 1.05))
    finish(fig, axes[0], out_file)


def plot_scaled(table, examples, out_file):
    """Scaled speedup with a growing problem size, one panel per example."""
    fig, axes = new_figure("Scaled speedup with a growing problem size")
    for ax, (example, name) in zip(axes, examples):
        style(ax, name, "MPI processes", "Scaled speedup")
        process_axis(ax)
        draw_ideal(ax, PROC_TICKS, PROC_TICKS)
        rows = sorted((k[3], row) for k, row in table.items() if k[:2] == (example, "wachsend"))
        procs = [p for p, _ in rows]
        draw_line(ax, procs, [row["speedup"] for _, row in rows], 0, "wall-clock time")
        draw_line(ax, procs, [row["speedup_intern"] for _, row in rows], 1, "internal time")
        power_of_two_axis(ax, [row[c] for _, row in rows for c in ("speedup", "speedup_intern")])
    finish(fig, axes[0], out_file)


def plot_hpl(table, out_file):
    """HPL: GFLOPS and efficiency over the number of worker nodes."""
    rows = sorted((row["worker"], row) for k, row in table.items() if k[0] == "hpl")
    nodes = [n for n, _ in rows]
    gflops = [row["result"] for _, row in rows]
    labels = [str(n) for n in nodes]
    fig, (left, right) = new_figure("HPL: performance of 1 to 8 worker nodes")

    # Linear x axis here, so that the ideal growth is a straight line.
    style(left, "Performance", "Worker nodes (4 cores each)", "GFLOPS")
    left.set_xticks(nodes, labels)
    draw_ideal(left, nodes, [n * gflops[0] for n in nodes])
    draw_line(left, nodes, gflops, 0, "measured")
    for n, g in zip(nodes, gflops):
        left.annotate(f"{g:.2f}", (n, g), textcoords="offset points", xytext=(0, -16),
                      ha="center", fontsize=9, color=INK2)
    left.set_ylim(0, None)

    style(right, "Parallel efficiency", "Worker nodes (4 cores each)", "Parallel efficiency")
    right.set_xticks(nodes, labels)
    draw_ideal(right, nodes, [1] * len(nodes))
    draw_line(right, nodes, [row["efficiency"] for _, row in rows], 0, "measured")
    right.set_ylim(0, 1.1)
    finish(fig, left, out_file)


def main():
    parser = argparse.ArgumentParser(description="Evaluate the Task 5 measurements.")
    parser.add_argument("--csv", type=Path, default=TASK_DIR / "messungen" / "CC_T5_Messungen.csv")
    parser.add_argument("--summary", type=Path, default=TASK_DIR / "messungen" / "CC_T5_Auswertung.csv")
    parser.add_argument("--out", type=Path, default=TASK_DIR / "bilder", help="folder for the charts")
    args = parser.parse_args()

    table = summarize(load_runs(args.csv))
    print_means(table)
    add_speedups(table)
    write_summary(table, args.summary)
    monte_carlo = ("monte_carlo_mpi", "Monte Carlo pi", lambda n: f"$10^{{{len(str(n)) - 1}}}$ points")
    matrix = ("matrix_mpi", "Matrix multiplication", lambda n: f"n = {n}")
    for example, name, size_label in (monte_carlo, matrix):
        short = "monte_carlo" if example == "monte_carlo_mpi" else "matrix"
        plot_fixed(table, example, name, size_label, "speedup", args.out / f"chart_speedup_{short}.png")
        plot_fixed(table, example, name, size_label, "efficiency", args.out / f"chart_efficiency_{short}.png")
    plot_scaled(table, [monte_carlo[:2], matrix[:2]], args.out / "chart_scaled_speedup.png")
    plot_hpl(table, args.out / "chart_hpl.png")


if __name__ == "__main__":
    main()
