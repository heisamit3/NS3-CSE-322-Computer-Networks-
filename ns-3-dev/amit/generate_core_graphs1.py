#!/usr/bin/env python3

import csv
import statistics
import subprocess
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "amit" / "graphs1"
OUT.mkdir(parents=True, exist_ok=True)

VARIANTS = [
    ("DC-Vegas Fixed", "ns3::TcpDcVegas", 0),
    ("DC-Vegas Adaptive", "ns3::TcpDcVegas", 1),
    ("NewReno", "ns3::TcpNewReno", None),
    ("Vegas", "ns3::TcpVegas", None),
]


def run_cmd(cmd: str) -> str:
    proc = subprocess.run(cmd, cwd=ROOT, shell=True, text=True, capture_output=True)
    if proc.returncode != 0:
        raise RuntimeError(f"Command failed: {cmd}\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")
    return proc.stdout


def run_ns3(args: str) -> str:
    return run_cmd(f'./ns3 run --no-build "{args}"')


def save_plot(path: Path):
    plt.tight_layout()
    plt.savefig(path, dpi=200)
    plt.close()


def load_xy(path: Path):
    xs, ys = [], []
    for line in path.read_text().splitlines():
        s = line.strip()
        if not s or s.startswith("#") or s.lower().startswith("time"):
            continue
        p = s.split()
        if len(p) >= 2:
            xs.append(float(p[0]))
            ys.append(float(p[1]))
    return xs, ys


def load_series(path: Path):
    vals = []
    for line in path.read_text().splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        vals.append(float(s))
    return vals


def parse_incast(stdout: str) -> float:
    lines = [ln.strip() for ln in stdout.splitlines() if ln.strip()]
    last = lines[-1].split()
    return float(last[1])


def build_targets():
    run_cmd("./ns3 build -j 1 dcvegas-test dcvegas-incast dcvegas-latency dcvegas-fairness")


def run_cwnd():
    out = {}
    for label, variant, adaptive in VARIANTS:
        short = label.lower().replace("-", "").replace(" ", "_")
        dat = OUT / f"cwnd_{short}.dat"
        args = f"scratch/dcvegas-test --tcpVariant={variant} --simTime=8 --output={dat}"
        if adaptive is not None:
            args += f" --ns3::TcpDcVegas::AdaptiveParams={adaptive}"
        run_ns3(args)
        out[label] = dat

    plt.figure(figsize=(9, 5.2))
    for label in ["DC-Vegas Fixed", "DC-Vegas Adaptive", "NewReno", "Vegas"]:
        x, y = load_xy(out[label])
        plt.plot(x, y, linewidth=1.3, label=label)
    plt.xlabel("Time (s)")
    plt.ylabel("CWND (bytes)")
    plt.title("Single-Flow CWND Comparison")
    plt.grid(alpha=0.3)
    plt.legend()
    save_plot(OUT / "dcvegas_cwnd_comparison.png")


def run_incast():
    senders = [5, 10, 20, 30, 40]
    rows = []
    for n in senders:
        row = {"nSenders": n}
        for label, variant, adaptive in VARIANTS:
            args = (
                f"scratch/dcvegas-incast --nSenders={n} --totalBytes={64 * 1024 * 1024} "
                f"--simTime=25 --tcpVariant={variant}"
            )
            if adaptive is not None:
                args += f" --ns3::TcpDcVegas::AdaptiveParams={adaptive}"
            row[label] = parse_incast(run_ns3(args))
        rows.append(row)

    tsv = OUT / "incast_core_results.tsv"
    with tsv.open("w", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(["nSenders", "DC-Vegas Fixed", "DC-Vegas Adaptive", "NewReno", "Vegas"])
        for r in rows:
            w.writerow([r["nSenders"], r["DC-Vegas Fixed"], r["DC-Vegas Adaptive"], r["NewReno"], r["Vegas"]])

    plt.figure(figsize=(9, 5.2))
    for label in ["DC-Vegas Fixed", "DC-Vegas Adaptive", "NewReno", "Vegas"]:
        plt.plot([r["nSenders"] for r in rows], [r[label] for r in rows], marker="o", linewidth=2, label=label)
    plt.xlabel("Number of senders")
    plt.ylabel("Throughput (Mbps)")
    plt.title("Incast Throughput Comparison")
    plt.grid(alpha=0.3)
    plt.legend()
    save_plot(OUT / "incast_throughput_comparison.png")


def run_latency():
    mouse = {}
    elephant = {}
    for label, variant, adaptive in VARIANTS:
        short = label.lower().replace("-", "").replace(" ", "_")
        m = OUT / f"mouse_{short}.dat"
        e = OUT / f"elephant_{short}.dat"
        args = f"scratch/dcvegas-latency --tcpVariant={variant} --simTime=10 --outputMouse={m} --outputElephant={e}"
        if adaptive is not None:
            args += f" --ns3::TcpDcVegas::AdaptiveParams={adaptive}"
        run_ns3(args)
        mouse[label] = load_series(m)
        elephant[label] = load_series(e)

    labels = ["DC-Vegas Fixed", "DC-Vegas Adaptive", "NewReno", "Vegas"]
    p50 = [statistics.median(mouse[l]) for l in labels]
    p95 = [sorted(mouse[l])[int(0.95 * (len(mouse[l]) - 1))] for l in labels]

    x = list(range(len(labels)))
    w = 0.38
    plt.figure(figsize=(9, 5.2))
    plt.bar([i - w / 2 for i in x], p50, width=w, label="p50")
    plt.bar([i + w / 2 for i in x], p95, width=w, label="p95")
    plt.xticks(x, labels, rotation=18)
    plt.ylabel("Completion Time (ms)")
    plt.title("Mouse Completion Comparison")
    plt.grid(axis="y", alpha=0.3)
    plt.legend()
    save_plot(OUT / "mouse_completion_comparison.png")

    plt.figure(figsize=(9, 5.2))
    for l in labels:
        vals = sorted(mouse[l])
        cdf = [(i + 1) / len(vals) for i in range(len(vals))]
        plt.plot(vals, cdf, linewidth=2, label=l)
    plt.xlabel("Mouse Completion Time (ms)")
    plt.ylabel("CDF")
    plt.title("Mouse Completion CDF")
    plt.grid(alpha=0.3)
    plt.legend()
    save_plot(OUT / "mouse_completion_cdf.png")

    means = [statistics.mean(elephant[l]) for l in labels]
    stds = [statistics.pstdev(elephant[l]) for l in labels]
    plt.figure(figsize=(9, 5.2))
    plt.bar(x, means, yerr=stds, capsize=5)
    plt.xticks(x, labels, rotation=18)
    plt.ylabel("Throughput (Mbps)")
    plt.title("Elephant Throughput Comparison")
    plt.grid(axis="y", alpha=0.3)
    save_plot(OUT / "elephant_throughput_comparison.png")


def run_fairness():
    files = {}
    for label, variant, adaptive in VARIANTS:
        short = label.lower().replace("-", "").replace(" ", "_")
        dat = OUT / f"fair_{short}.dat"
        args = f"scratch/dcvegas-fairness --tcpVariant={variant} --output={dat} --interval=2"
        if adaptive is not None:
            args += f" --ns3::TcpDcVegas::AdaptiveParams={adaptive}"
        run_ns3(args)
        files[label] = dat

    def jain(vals):
        s = sum(vals)
        sq = sum(v * v for v in vals)
        n = len(vals)
        if s <= 0 or sq <= 0:
            return 0.0
        return (s * s) / (n * sq)

    plt.figure(figsize=(9, 5.2))
    for label in ["DC-Vegas Fixed", "DC-Vegas Adaptive", "NewReno", "Vegas"]:
        times = []
        js = []
        with files[label].open() as f:
            rd = csv.reader(f, delimiter="\t")
            next(rd, None)
            for row in rd:
                if len(row) < 6:
                    continue
                t = float(row[0])
                vals = [float(v) for v in row[1:6]]
                times.append(t)
                js.append(jain(vals))
        plt.plot(times, js, linewidth=2, label=label)
    plt.ylim(0, 1.05)
    plt.xlabel("Time (s)")
    plt.ylabel("Jain Fairness Index")
    plt.title("Fairness Comparison")
    plt.grid(alpha=0.3)
    plt.legend()
    save_plot(OUT / "fairness_comparison.png")


def run_adaptive_internals():
    out = run_cmd(
        "NS_LOG='TcpDcVegas=level_debug' ./ns3 run --no-build \"scratch/dcvegas-test --tcpVariant=ns3::TcpDcVegas --simTime=6 --ns3::TcpDcVegas::AdaptiveParams=1\" 2>&1"
    )
    import re

    rk = re.compile(r"AdaptiveParams:.*finalKdcv=([0-9]+).*finalG=([0-9eE+\-.]+)")
    ra = re.compile(r"Window-complete:.*alpha=([0-9eE+\-.]+)")
    ks, gs, al = [], [], []
    for line in out.splitlines():
        m = rk.search(line)
        if m:
            ks.append(float(m.group(1)))
            gs.append(float(m.group(2)))
            continue
        m = ra.search(line)
        if m:
            al.append(float(m.group(1)))

    n = min(len(ks), len(gs), len(al))
    ks, gs, al = ks[:n], gs[:n], al[:n]
    x = list(range(1, n + 1))

    with (OUT / "adaptive_internal_series.tsv").open("w", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(["window", "kdcvCurrent", "gCurrent", "alpha"])
        for i in range(n):
            w.writerow([x[i], ks[i], gs[i], al[i]])

    plt.figure(figsize=(9, 5.2))
    plt.plot(x, ks, linewidth=2)
    plt.xlabel("Completed Window")
    plt.ylabel("kdcvCurrent")
    plt.title("Adaptive kdcv Over Time")
    plt.grid(alpha=0.3)
    save_plot(OUT / "adaptive_kdcv_over_time.png")

    plt.figure(figsize=(9, 5.2))
    plt.plot(x, gs, linewidth=2)
    plt.xlabel("Completed Window")
    plt.ylabel("gCurrent")
    plt.title("Adaptive g Over Time")
    plt.grid(alpha=0.3)
    save_plot(OUT / "adaptive_g_over_time.png")

    plt.figure(figsize=(9, 5.2))
    plt.plot(x, al, linewidth=2)
    plt.xlabel("Completed Window")
    plt.ylabel("alpha")
    plt.title("Adaptive alpha Over Time")
    plt.grid(alpha=0.3)
    save_plot(OUT / "adaptive_alpha_over_time.png")


def main():
    print("[graphs1] building required targets")
    build_targets()
    print("[graphs1] running cwnd")
    run_cwnd()
    print("[graphs1] running incast")
    run_incast()
    print("[graphs1] running latency")
    run_latency()
    print("[graphs1] running fairness")
    run_fairness()
    print("[graphs1] collecting adaptive internals")
    run_adaptive_internals()
    print(f"[graphs1] done: {OUT}")


if __name__ == "__main__":
    main()
