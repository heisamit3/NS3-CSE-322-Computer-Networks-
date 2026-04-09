#!/usr/bin/env python3

import csv
import math
import re
import statistics
import subprocess
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(__file__).resolve().parent

EASY_SENDERS = [2, 5, 10, 15, 20, 25, 30, 35, 40, 46]
STRESS_SENDERS = [5, 10, 20, 30, 40, 46]


def run_cmd(cmd: str) -> str:
    proc = subprocess.run(
        cmd,
        cwd=ROOT,
        shell=True,
        text=True,
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"Command failed ({proc.returncode}): {cmd}\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )
    return proc.stdout


def run_ns3(args: str, no_build: bool = True) -> str:
    prefix = "./ns3 run --no-build" if no_build else "./ns3 run"
    return run_cmd(f'{prefix} "{args}"')


def parse_incast_output(stdout: str) -> float:
    lines = [ln.strip() for ln in stdout.splitlines() if ln.strip()]
    parts = lines[-1].split()
    if len(parts) < 2:
        raise ValueError(f"Unexpected incast output: {lines[-1]}")
    return float(parts[1])


def incast_point(n_senders: int, total_bytes: int, variant: str, adaptive=None, sim_time: float = 30.0):
    args = (
        f"scratch/dcvegas-incast --nSenders={n_senders} --totalBytes={total_bytes} "
        f"--simTime={sim_time} --tcpVariant={variant}"
    )
    if adaptive is not None:
        args += f" --ns3::TcpDcVegas::AdaptiveParams={1 if adaptive else 0}"
    out = run_ns3(args)
    return parse_incast_output(out)


def run_incast_sweep(senders, total_bytes: int, sim_time: float = 30.0):
    variants = [
        ("DC-Vegas Fixed", "ns3::TcpDcVegas", False),
        ("DC-Vegas Adaptive", "ns3::TcpDcVegas", True),
        ("NewReno", "ns3::TcpNewReno", None),
        ("Vegas", "ns3::TcpVegas", None),
    ]
    results = {v[0]: [] for v in variants}
    for n in senders:
        for label, variant, adaptive in variants:
            tp = incast_point(n, total_bytes, variant, adaptive, sim_time)
            results[label].append(tp)
            print(f"[incast] n={n:>2} {label:<18} {tp:9.3f} Mbps")
    return results


def save_tsv(path: Path, x_name: str, xs, series):
    with path.open("w", newline="") as f:
        writer = csv.writer(f, delimiter="\t")
        header = [x_name] + list(series.keys())
        writer.writerow(header)
        for i, x in enumerate(xs):
            writer.writerow([x] + [f"{series[key][i]:.6f}" for key in series.keys()])


def run_cwnd(label: str, variant: str, adaptive=None, sim_time: float = 10.0):
    out_file = OUT / f"cwnd_{label}.dat"
    args = f"scratch/dcvegas-test --tcpVariant={variant} --output={out_file} --simTime={sim_time}"
    if adaptive is not None:
        args += f" --ns3::TcpDcVegas::AdaptiveParams={1 if adaptive else 0}"
    run_ns3(args)
    return out_file


def load_xy(path: Path):
    xs, ys = [], []
    with path.open() as f:
        for line in f:
            line = line.strip()
            if not line or line.lower().startswith("time") or line.startswith("#"):
                continue
            parts = line.split()
            if len(parts) < 2:
                continue
            xs.append(float(parts[0]))
            ys.append(float(parts[1]))
    return xs, ys


def save_plot(path: Path):
    plt.tight_layout()
    plt.savefig(path, dpi=180)
    plt.close()


def plot_cwnd(cwnd_files):
    fx, fy = load_xy(cwnd_files["fixed"])
    ax, ay = load_xy(cwnd_files["adaptive"])

    plt.figure(figsize=(9, 5.2))
    plt.plot(fx, fy, linewidth=1.4, color="#0b6e4f")
    plt.xlabel("Time (s)")
    plt.ylabel("CWND (bytes)")
    plt.title("DC-Vegas Fixed CWND")
    plt.grid(alpha=0.3)
    save_plot(OUT / "dcvegas_cwnd_fixed.png")

    plt.figure(figsize=(9, 5.2))
    plt.plot(ax, ay, linewidth=1.4, color="#c84c09")
    plt.xlabel("Time (s)")
    plt.ylabel("CWND (bytes)")
    plt.title("DC-Vegas Adaptive CWND")
    plt.grid(alpha=0.3)
    save_plot(OUT / "dcvegas_cwnd_adaptive.png")

    plt.figure(figsize=(9, 5.2))
    labels = {
        "fixed": "DC-Vegas Fixed",
        "adaptive": "DC-Vegas Adaptive",
        "reno": "NewReno",
        "vegas": "Vegas",
    }
    for key in ["fixed", "adaptive", "reno", "vegas"]:
        x, y = load_xy(cwnd_files[key])
        plt.plot(x, y, linewidth=1.35, label=labels[key])
    plt.xlabel("Time (s)")
    plt.ylabel("CWND (bytes)")
    plt.title("Single-Flow CWND Comparison")
    plt.grid(alpha=0.3)
    plt.legend()
    save_plot(OUT / "dcvegas_cwnd_comparison.png")


def plot_incast(senders, results):
    plt.figure(figsize=(9, 5.2))
    for label, vals in results.items():
        plt.plot(senders, vals, marker="o", linewidth=2, label=label)
    plt.xlabel("Number of senders")
    plt.ylabel("Throughput (Mbps)")
    plt.title("Incast Throughput Comparison")
    plt.grid(alpha=0.3)
    plt.legend()
    save_plot(OUT / "incast_throughput_comparison.png")

    plt.figure(figsize=(9, 5.2))
    plt.plot(senders, results["DC-Vegas Fixed"], marker="o", linewidth=2, label="DC-Vegas Fixed")
    plt.plot(
        senders,
        results["DC-Vegas Adaptive"],
        marker="o",
        linewidth=2,
        label="DC-Vegas Adaptive",
    )
    plt.xlabel("Number of senders")
    plt.ylabel("Throughput (Mbps)")
    plt.title("Incast Throughput: Fixed vs Adaptive")
    plt.grid(alpha=0.3)
    plt.legend()
    save_plot(OUT / "incast_throughput_fixed_vs_adaptive.png")


def run_latency(label: str, variant: str, adaptive=None, sim_time: float = 30.0):
    mouse = OUT / f"mouse_{label}.dat"
    elephant = OUT / f"elephant_{label}.dat"
    args = (
        f"scratch/dcvegas-latency --tcpVariant={variant} --simTime={sim_time} "
        f"--outputMouse={mouse} --outputElephant={elephant}"
    )
    if adaptive is not None:
        args += f" --ns3::TcpDcVegas::AdaptiveParams={1 if adaptive else 0}"
    run_ns3(args)
    return mouse, elephant


def load_series(path: Path):
    vals = []
    with path.open() as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            vals.append(float(line))
    return vals


def ecdf(vals):
    if not vals:
        return [], []
    s = sorted(vals)
    n = len(s)
    y = [(i + 1) / n for i in range(n)]
    return s, y


def plot_mouse(mouse_sets):
    labels = list(mouse_sets.keys())
    p50 = [statistics.median(mouse_sets[l]) if mouse_sets[l] else 0.0 for l in labels]
    p95 = []
    for l in labels:
        vals = sorted(mouse_sets[l])
        if not vals:
            p95.append(0.0)
        else:
            idx = int(0.95 * (len(vals) - 1))
            p95.append(vals[idx])

    x = range(len(labels))
    width = 0.36
    plt.figure(figsize=(9, 5.2))
    plt.bar([i - width / 2 for i in x], p50, width=width, label="p50")
    plt.bar([i + width / 2 for i in x], p95, width=width, label="p95")
    plt.xticks(list(x), labels, rotation=20)
    plt.ylabel("Completion time (ms)")
    plt.title("Mouse Flow Completion Comparison")
    plt.grid(axis="y", alpha=0.3)
    plt.legend()
    save_plot(OUT / "mouse_completion_comparison.png")

    plt.figure(figsize=(9, 5.2))
    for label, vals in mouse_sets.items():
        xv, yv = ecdf(vals)
        plt.plot(xv, yv, linewidth=2, label=label)
    plt.xlabel("Mouse flow completion time (ms)")
    plt.ylabel("CDF")
    plt.title("Mouse Flow Completion CDF")
    plt.grid(alpha=0.3)
    plt.legend()
    save_plot(OUT / "mouse_completion_cdf.png")


def plot_elephant(elephant_sets):
    labels = list(elephant_sets.keys())
    means = [statistics.mean(elephant_sets[l]) if elephant_sets[l] else 0.0 for l in labels]
    stds = [
        statistics.pstdev(elephant_sets[l]) if len(elephant_sets[l]) > 1 else 0.0 for l in labels
    ]

    x = range(len(labels))
    plt.figure(figsize=(9, 5.2))
    plt.bar(x, means, yerr=stds, capsize=5)
    plt.xticks(list(x), labels, rotation=20)
    plt.ylabel("Throughput (Mbps)")
    plt.title("Elephant Throughput Comparison")
    plt.grid(axis="y", alpha=0.3)
    save_plot(OUT / "elephant_throughput_comparison.png")


def run_fairness(label: str, variant: str, adaptive=None, interval=30):
    out_file = OUT / f"fair_{label}.dat"
    args = f"scratch/dcvegas-fairness --tcpVariant={variant} --output={out_file} --interval={interval}"
    if adaptive is not None:
        args += f" --ns3::TcpDcVegas::AdaptiveParams={1 if adaptive else 0}"
    run_ns3(args)
    return out_file


def load_fairness(path: Path):
    times = []
    flows = [[] for _ in range(5)]
    with path.open() as f:
        reader = csv.reader(f, delimiter="\t")
        header_seen = False
        for row in reader:
            if not row:
                continue
            if not header_seen:
                header_seen = True
                continue
            if len(row) < 6:
                continue
            t = float(row[0])
            vals = [float(v) for v in row[1:6]]
            times.append(t)
            for i in range(5):
                flows[i].append(vals[i])
    return times, flows


def jain_index(vals):
    s = sum(vals)
    sq = sum(v * v for v in vals)
    n = len(vals)
    if s <= 0.0 or sq <= 0.0:
        return float("nan")
    return (s * s) / (n * sq)


def plot_fairness(fairness_files):
    plt.figure(figsize=(9, 5.2))
    for label, path in fairness_files.items():
        times, flows = load_fairness(path)
        series = []
        for i in range(len(times)):
            j = jain_index([flows[k][i] for k in range(5)])
            series.append(j if not math.isnan(j) else 0.0)
        plt.plot(times, series, linewidth=2, label=label)
    plt.ylim(0, 1.05)
    plt.xlabel("Time (s)")
    plt.ylabel("Jain fairness index")
    plt.title("Fairness Comparison")
    plt.grid(alpha=0.3)
    plt.legend()
    save_plot(OUT / "fairness_comparison.png")


def collect_adaptive_internals(sim_time: float = 10.0):
    cmd = (
        "NS_LOG='TcpDcVegas=level_debug' "
        "./ns3 run --no-build \"scratch/dcvegas-test --tcpVariant=ns3::TcpDcVegas "
        f"--simTime={sim_time} --ns3::TcpDcVegas::AdaptiveParams=1\" 2>&1"
    )
    out = run_cmd(cmd)

    k_vals = []
    g_vals = []
    a_vals = []

    re_adaptive = re.compile(r"AdaptiveParams:.*finalKdcv=([0-9]+).*finalG=([0-9eE+\-.]+)")
    re_window = re.compile(r"Window-complete:.*alpha=([0-9eE+\-.]+)")

    for line in out.splitlines():
        m = re_adaptive.search(line)
        if m:
            k_vals.append(float(m.group(1)))
            g_vals.append(float(m.group(2)))
            continue
        m = re_window.search(line)
        if m:
            a_vals.append(float(m.group(1)))

    n = min(len(k_vals), len(g_vals), len(a_vals))
    if n == 0:
        raise RuntimeError("Adaptive debug series was empty; enable logs and retry")

    k_vals = k_vals[:n]
    g_vals = g_vals[:n]
    a_vals = a_vals[:n]
    windows = list(range(1, n + 1))

    with (OUT / "adaptive_internal_series.tsv").open("w", newline="") as f:
        writer = csv.writer(f, delimiter="\t")
        writer.writerow(["window", "kdcvCurrent", "gCurrent", "alpha"])
        for i in range(n):
            writer.writerow([windows[i], f"{k_vals[i]:.6f}", f"{g_vals[i]:.8f}", f"{a_vals[i]:.8f}"])

    return windows, k_vals, g_vals, a_vals


def plot_adaptive_internals(windows, k_vals, g_vals, a_vals):
    plt.figure(figsize=(9, 5.2))
    plt.plot(windows, k_vals, linewidth=2)
    plt.xlabel("Completed window index")
    plt.ylabel("kdcvCurrent")
    plt.title("Adaptive kdcv Over Time")
    plt.grid(alpha=0.3)
    save_plot(OUT / "adaptive_kdcv_over_time.png")

    plt.figure(figsize=(9, 5.2))
    plt.plot(windows, g_vals, linewidth=2)
    plt.xlabel("Completed window index")
    plt.ylabel("gCurrent")
    plt.title("Adaptive g Over Time")
    plt.grid(alpha=0.3)
    save_plot(OUT / "adaptive_g_over_time.png")

    plt.figure(figsize=(9, 5.2))
    plt.plot(windows, a_vals, linewidth=2)
    plt.xlabel("Completed window index")
    plt.ylabel("alpha")
    plt.title("Adaptive alpha Over Time")
    plt.grid(alpha=0.3)
    save_plot(OUT / "adaptive_alpha_over_time.png")


def write_summary(path: Path, easy, stress, mouse_sets, elephant_sets):
    with path.open("w") as f:
        f.write("benchmark\tmetric\tvalue\n")
        for label, vals in easy.items():
            f.write(f"incast_easy\t{label}_avg_mbps\t{statistics.mean(vals):.6f}\n")
        for label, vals in stress.items():
            f.write(f"incast_stress\t{label}_avg_mbps\t{statistics.mean(vals):.6f}\n")
        for label, vals in mouse_sets.items():
            if vals:
                p50 = statistics.median(vals)
                p95 = sorted(vals)[int(0.95 * (len(vals) - 1))]
                f.write(f"mouse\t{label}_p50_ms\t{p50:.6f}\n")
                f.write(f"mouse\t{label}_p95_ms\t{p95:.6f}\n")
        for label, vals in elephant_sets.items():
            if vals:
                f.write(f"elephant\t{label}_mean_mbps\t{statistics.mean(vals):.6f}\n")


def main():
    print("Building required targets...")
    run_cmd("./ns3 build -j 1 dcvegas-test dcvegas-incast dcvegas-latency dcvegas-fairness")

    print("Running single-flow CWND benchmarks...")
    cwnd_files = {
        "fixed": run_cwnd("dcvegas_fixed", "ns3::TcpDcVegas", adaptive=False),
        "adaptive": run_cwnd("dcvegas_adaptive", "ns3::TcpDcVegas", adaptive=True),
        "reno": run_cwnd("newreno", "ns3::TcpNewReno"),
        "vegas": run_cwnd("vegas", "ns3::TcpVegas"),
    }
    plot_cwnd(cwnd_files)

    print("Running incast easy sweep...")
    easy = run_incast_sweep(EASY_SENDERS, total_bytes=1024 * 1024, sim_time=30)
    save_tsv(OUT / "incast_easy_results.tsv", "nSenders", EASY_SENDERS, easy)

    print("Running incast stress sweep...")
    stress = run_incast_sweep(STRESS_SENDERS, total_bytes=64 * 1024 * 1024, sim_time=30)
    save_tsv(OUT / "incast_stress_results.tsv", "nSenders", STRESS_SENDERS, stress)
    plot_incast(STRESS_SENDERS, stress)

    print("Running fairness benchmarks...")
    fairness_files = {
        "DC-Vegas Fixed": run_fairness("dcvegas_fixed", "ns3::TcpDcVegas", adaptive=False),
        "DC-Vegas Adaptive": run_fairness("dcvegas_adaptive", "ns3::TcpDcVegas", adaptive=True),
        "NewReno": run_fairness("newreno", "ns3::TcpNewReno"),
        "Vegas": run_fairness("vegas", "ns3::TcpVegas"),
    }
    plot_fairness(fairness_files)

    print("Running latency benchmarks...")
    latency_outputs = {
        "DC-Vegas Fixed": run_latency("dcvegas_fixed", "ns3::TcpDcVegas", adaptive=False),
        "DC-Vegas Adaptive": run_latency("dcvegas_adaptive", "ns3::TcpDcVegas", adaptive=True),
        "NewReno": run_latency("newreno", "ns3::TcpNewReno"),
        "Vegas": run_latency("vegas", "ns3::TcpVegas"),
    }
    mouse_sets = {label: load_series(paths[0]) for label, paths in latency_outputs.items()}
    elephant_sets = {label: load_series(paths[1]) for label, paths in latency_outputs.items()}
    plot_mouse(mouse_sets)
    plot_elephant(elephant_sets)

    print("Collecting adaptive internals...")
    windows, k_vals, g_vals, a_vals = collect_adaptive_internals(sim_time=10.0)
    plot_adaptive_internals(windows, k_vals, g_vals, a_vals)

    write_summary(OUT / "benchmark_summary.tsv", easy, stress, mouse_sets, elephant_sets)
    print(f"Done. Outputs written under: {OUT}")


if __name__ == "__main__":
    main()
