// tcp-dc-vegas.h
// Place at: <ns3-root>/src/internet/model/tcp-dc-vegas.h

#ifndef TCP_DC_VEGAS_H
#define TCP_DC_VEGAS_H

#include "tcp-congestion-ops.h"

#include "ns3/nstime.h"

namespace ns3
{

class TcpSocketState;

/**
 * @ingroup congestionOps
 *
 * @brief DC-Vegas: A delay-based TCP congestion control algorithm for datacenters.
 *
 * Combines the deployment simplicity of TCP Vegas (sender-only, no ECN required)
 * with DCTCP-style probabilistic congestion detection.
 *
 * Supports two modes for Kdcv and g:
 *  - fixed mode (base paper-style): constant configured KDcv and G
 *  - adaptive mode: recomputed from real-time BDP estimation
 *
 * Key formulas (Paper Section 4.3):
 *   Kdcv > (sqrt(1 + 8*BD) - 3) / 4
 *   g    < 1.386 / sqrt(2 * (BD + Kdcv))
 *
 * Reference: Wang et al., "DC-Vegas: A delay-based TCP congestion control
 * algorithm for datacenter applications", JNCA 2014.
 */
class TcpDcVegas : public TcpNewReno
{
  public:
    static TypeId GetTypeId();

    TcpDcVegas();
    TcpDcVegas(const TcpDcVegas& sock);
    ~TcpDcVegas() noexcept override;

    std::string GetName() const override;

    /**
     * @brief Called once per ACK.
     *
     * - Updates m_baseRtt (global propagation delay estimate)
     * - Accumulates bytes acknowledged for delivery rate calculation
     * - Estimates virtual queue length q and counts congested packets
     */
    void PktsAcked(Ptr<TcpSocketState> tcb, uint32_t segmentsAcked, const Time& rtt) override;

    /**
     * @brief Called once per ACK.
     *
     * Two-stage logic:
     *   Stage 1 (every ACK): NewReno cwnd growth semantics
     *   Stage 2 (window completion only): when all packets up to the current
     *            sequence boundary have been ACKed, compute adaptive
     *            parameters and apply DC-Vegas update once for that window
     */
    void IncreaseWindow(Ptr<TcpSocketState> tcb, uint32_t segmentsAcked) override;

    /**
     * @brief Returns ssthresh = cwnd/2 on loss.
     */
    uint32_t GetSsThresh(Ptr<const TcpSocketState> tcb, uint32_t bytesInFlight) override;

    /**
     * @brief Reacts to congestion state transitions.
     *
     * CA_OPEN             -> EnableDcVegas
     * CA_LOSS/CA_RECOVERY -> DisableDcVegas, discard stale samples
     */
    void CongestionStateSet(Ptr<TcpSocketState> tcb,
                            const TcpSocketState::TcpCongState_t newState) override;

    Ptr<TcpCongestionOps> Fork() override;

  private:
    /**
     * @brief Arm a new DC-Vegas measurement window.
     * Resets per-window counters, stores the sequence completion marker,
     * and snapshots the current simulation time.
     */
    void EnableDcVegas(Ptr<TcpSocketState> tcb);

    /**
     * @brief Pause DC-Vegas sample collection (called on loss/recovery).
     */
    void DisableDcVegas();

    /**
     * @brief Compute adaptive Kdcv and g from estimated BDP.
     *
     * Called once per completed sequence window inside IncreaseWindow
     * when adaptive mode is enabled.
     * Uses m_bytesAckedWindow and m_windowDuration to estimate
     * delivery rate, then derives BDP and applies paper formulas.
     *
     * @param segmentSize TCP segment size in bytes
     */
    void UpdateAdaptiveParams(uint32_t segmentSize);

    // ── Baseline RTT ─────────────────────────────────────────────────────
    Time m_baseRtt; //!< Global min RTT = propagation delay

    // ── Per-RTT congestion counters ───────────────────────────────────────
    uint32_t m_cntRtt;       //!< RTT samples in current window
    uint32_t m_cntCongested; //!< ACKs with q > Kdcv in current window
    uint32_t m_cntTotal;     //!< Total ACKs in current window

    // ── EMA congestion level ──────────────────────────────────────────────
    double m_alpha; //!< EMA of Fdcv, range [0,1]

    // ── Parameter mode and values ────────────────────────────────────────
    bool m_adaptiveParams; //!< If true, recompute Kdcv and g each completed window

    // Fixed-mode configured parameters (attributes)
    uint32_t m_kdcv; //!< Fixed-mode delay threshold K (packets)
    double m_g;      //!< Fixed-mode EMA gain factor

    // Runtime parameters actually used by control law
    uint32_t m_kdcvCurrent; //!< Active delay threshold K (adaptive/fixed)
    double m_gCurrent;      //!< Active EMA gain (adaptive/fixed)

    // ── Delivery rate estimation (completed sequence window) ──────────────
    uint64_t m_bytesAckedWindow; //!< Bytes ACKed in current RTT window
    Time m_windowStartTime;      //!< Simulator time at window start
    Time m_windowDuration;       //!< Duration of last completed window
    double m_peakDeliveryRate;   //!< Peak observed delivery rate (bytes/s) for adaptive sizing

    // ── Window boundary tracking ──────────────────────────────────────────
    SequenceNumber32 m_windowEndSeq; //!< Sequence marker for current window completion
    bool m_doingDcVegasNow;          //!< True when collecting samples
};

} // namespace ns3

#endif // TCP_DC_VEGAS_H
