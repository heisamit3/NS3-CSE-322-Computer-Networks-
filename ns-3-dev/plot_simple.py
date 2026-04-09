import sys
import matplotlib.pyplot as plt

if len(sys.argv) < 2:
    print("Usage: python3 plot_simple.py <filename.data>")
    sys.exit(1)

filename = sys.argv[1]
times = []
values = []

print(f"Reading {filename}...")

try:
    with open(filename, 'r') as f:
        for line in f:
            # The .data file is just "Time Value" (e.g., "0.534 14480")
            parts = line.split()
            if len(parts) >= 2:
                try:
                    t = float(parts[0])
                    v = float(parts[1])
                    times.append(t)
                    values.append(v)
                except ValueError:
                    continue

    if not times:
        print("Error: No valid data found in file.")
        sys.exit(1)

    # Create the Graph
    plt.figure(figsize=(10, 6))
    plt.plot(times, values, label='Congestion Window', color='blue', linewidth=1.5)
    
    plt.title(f"DC-Vegas Analysis: {filename}")
    plt.xlabel("Time (seconds)")
    plt.ylabel("Window Size (Bytes)")
    plt.grid(True, linestyle='--', alpha=0.7)
    plt.legend()
    
    output = "final_graph.png"
    plt.savefig(output)
    print(f"Success! Graph saved to: {output}")

except FileNotFoundError:
    print(f"Error: Could not find file {filename}")