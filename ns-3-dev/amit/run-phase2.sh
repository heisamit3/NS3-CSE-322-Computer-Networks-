#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${ROOT_DIR}"

OUT_DIR="${SCRIPT_DIR}"

EASY_SENDERS=(2 5 10 15 20 25 30 35 40 46)
STRESS_SENDERS=(5 10 20 30 40 46)
SIM_TIME=30

echo "[phase2] Building only required scratch targets with low parallelism"
./ns3 build -j 1 dcvegas-test dcvegas-incast dcvegas-latency dcvegas-fairness

run_incast_one() {
    local n="$1"
    local total_bytes="$2"
    local variant="$3"
    local adaptive_flag="$4"

    local args="scratch/dcvegas-incast --nSenders=${n} --totalBytes=${total_bytes} --simTime=${SIM_TIME} --tcpVariant=${variant}"
    if [[ -n "${adaptive_flag}" ]]; then
        args+=" --ns3::TcpDcVegas::AdaptiveParams=${adaptive_flag}"
    fi

    local line
    line=$(./ns3 run --no-build "${args}" | tail -n 1)
    if [[ ! "${line}" =~ ^[0-9]+[[:space:]]+[0-9]+(\.[0-9]+)?$ ]]; then
        echo "Unexpected output: ${line}" >&2
        exit 1
    fi
    echo "${line}" | awk '{print $2}'
}

run_incast_matrix() {
    local label="$1"
    local total_bytes="$2"
    shift 2
    local senders=("$@")

    local out_file="${OUT_DIR}/incast_${label}_comparison.tsv"
    printf "nSenders\tDCVegasFixed_Mbps\tDCVegasAdaptive_Mbps\tNewReno_Mbps\tVegas_Mbps\n" > "${out_file}"

    for n in "${senders[@]}"; do
        fixed=$(run_incast_one "${n}" "${total_bytes}" "ns3::TcpDcVegas" "0")
        adaptive=$(run_incast_one "${n}" "${total_bytes}" "ns3::TcpDcVegas" "1")
        reno=$(run_incast_one "${n}" "${total_bytes}" "ns3::TcpNewReno" "")
        vegas=$(run_incast_one "${n}" "${total_bytes}" "ns3::TcpVegas" "")

        printf "%s\t%s\t%s\t%s\t%s\n" "${n}" "${fixed}" "${adaptive}" "${reno}" "${vegas}" >> "${out_file}"
        echo "[phase2][${label}] n=${n} fixed=${fixed} adaptive=${adaptive} reno=${reno} vegas=${vegas}"
    done

    echo "[phase2] wrote ${out_file}"
}

run_incast_matrix "easy" $((1024 * 1024)) "${EASY_SENDERS[@]}"
run_incast_matrix "stress" $((64 * 1024 * 1024)) "${STRESS_SENDERS[@]}"

echo "[phase2] generating graphs and benchmark tables"
python3 "${OUT_DIR}/generate_paper_graphs.py"

echo "[phase2] complete. Outputs are in ${OUT_DIR}"