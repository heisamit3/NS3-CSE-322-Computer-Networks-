# TCP DC-Vegas Fixes - Comprehensive Documentation

## Overview
Fixed critical issues in the TcpDcVegas congestion control implementation for ns-3, ensuring correct RTT boundary detection and proper NewReno integration.

---

## Issues Fixed

### 1. RTT Boundary Detection Using Sequence Numbers (CRITICAL)

**Problem:**
- The original code detected RTT boundaries using sequence number comparisons:
  ```cpp
  if (tcb->m_lastAckedSeq.GetValue() < m_begSndNxt.GetValue()) {
      return; // still within same RTT window
  }
  ```
- This approach had several issues:
  - `m_begSndNxt` = `m_nextTxSequence` at boundary reset could represent data sent far in the future
  - Sequence-based detection doesn't correlate with actual elapsed time
  - Could miss RTT boundaries or detect them incorrectly with bursty traffic
  - Mismatched with `m_windowDuration` which IS time-based

**Solution:**
- Changed to time-based RTT boundary detection:
  ```cpp
  Time now = Simulator::Now();
  Time elapsed = now - m_windowStartTime;
  if (elapsed < m_baseRtt) {
      return; // still within same RTT window
  }
  ```
- Now RTT windows are detected when actual elapsed time >= baseline RTT
- Better alignment with the paper's algorithm (paper specifies per-RTT updates)

**Impact:**
- DC-Vegas adaptive parameter updates (Kdcv, g) now happen at true RTT boundaries
- Per-RTT congestion fraction (Fdcv) calculations are correct
- Proportional control is applied at the right times

---

### 2. Removed Unused m_begSndNxt Member

**Problem:**
- With time-based detection, `m_begSndNxt` became obsolete
- It was set to `m_nextTxSequence` for boundary detection but no longer needed

**Changes Made:**
- Removed from:
  - Header file private members (tcp-dc-vegas.h)
  - Constructor initialization
  - Copy constructor
  - EnableDcVegas() function
- Cleaner, simpler code with fewer state variables to track

---

### 3. Verified NewReno Integration for Cumulative ACKs

**Verification:**
The code correctly handles cumulative ACKs through a two-stage design:

**Stage 1 (Every ACK): NewReno Growth**
```cpp
TcpNewReno::IncreaseWindow(tcb, segmentsAcked);
```
- NewReno::IncreaseWindow is called once per TCP ACK event
- Handles cumulative ACKs correctly by design:
  - In slow start: increases by exactly 1 MSS, regardless of `segmentsAcked`
  - In congestion avoidance: increases by (MSS² / cwnd), regardless of `segmentsAcked`
- This ensures ~1 MSS increase per RTT in congestion avoidance

**Stage 2 (Per RTT Boundary): DC-Vegas Adjustment**
```cpp
if (fdcv > 0.0) {
    // Proportional decrease only: w = w * (1 - alpha/2)
    double newCwnd = static_cast<double>(tcb->m_cWnd.Get()) * (1.0 - m_alpha / 2.0);
    tcb->m_cWnd = static_cast<uint32_t>(std::max(static_cast<double>(tcb->m_segmentSize), newCwnd));
}
// Note: additive increase is already done in Stage 1 above
```
- Only applies proportional DECREASE when congested (fdcv > 0)
- No additional INCREASE beyond NewReno's Stage 1

**Result:**
- No over-increase on cumulative ACKs ✓
- NewReno semantics followed exactly ✓
- Proper two-stage congestion control ✓

---

### 4. Non-DC-Vegas Fallback Verified

**Implementation:**
```cpp
if (!m_doingDcVegasNow) {
    // When DC-Vegas is disabled, fully fall back to NewReno behavior.
    TcpNewReno::IncreaseWindow(tcb, segmentsAcked);
    return;
}
```
- When DC-Vegas is disabled (during loss/recovery), full NewReno behavior is used
- No "do nothing" path - properly delegates to parent class ✓

---

## Code Changes Summary

### Files Modified:
1. `src/internet/model/tcp-dc-vegas.h`
   - Removed `m_begSndNxt` member variable
   - Updated EnableDcVegas() documentation

2. `src/internet/model/tcp-dc-vegas.cc`
   - Fixed RTT boundary detection (lines 231-239)
   - Removed `m_begSndNxt` from constructor, copy constructor
   - Removed `m_begSndNxt` from EnableDcVegas()
   - Updated IncreaseWindow() logic for time-based detection

3. `src/internet/CMakeLists.txt`
   - Already includes tcp-dc-vegas.cc and tcp-dc-vegas.h ✓

### Lines Changed:
- `tcp-dc-vegas.cc`:
  - Lines 36-49: Constructor (removed m_begSndNxt)
  - Lines 57-70: Copy constructor (removed m_begSndNxt)
  - Lines 229-279: IncreaseWindow (fixed RTT boundary detection)
  - Lines 331-341: EnableDcVegas (removed m_begSndNxt)

- `tcp-dc-vegas.h`:
  - Lines 124-127: Private members (removed m_begSndNxt)
  - Lines 81-86: EnableDcVegas documentation

---

## Verification Checklist

✅ Non-DC-Vegas path falls back to NewReno (line 222-225)
✅ ACK growth uses NewReno semantics (line 229)
✅ RTT boundary detection is time-based (line 236)
✅ Per-RTT DC-Vegas update maintains proper controls (line 247-271)
✅ No over-increase on cumulative ACKs (Stage 2 only decreases, doesn't increase)
✅ Proper initialization in constructors
✅ Code cleanup complete (removed unused m_begSndNxt)

---

## Algorithm Flow (After Fixes)

1. **EnableDcVegas (on CA_OPEN)**:
   - Set `m_doingDcVegasNow = true`
   - Record `m_windowStartTime = now`
   - Reset counters

2. **PktsAcked (called per ACK)**:
   - Update baseline RTT: `m_baseRtt = min(m_baseRtt, rtt)`
   - Accumulate bytes and congestion counts for delivery rate and Fdcv

3. **IncreaseWindow (called per ACK)**:
   - **Stage 1**: Call `TcpNewReno::IncreaseWindow()` for standard cwnd growth
   - **Check RTT Boundary**: `if (elapsed >= m_baseRtt)`
     - If not yet: return (still accumulating)
     - If yes: proceed to Stage 2
   - **Stage 2**:
     - Record `m_windowDuration = elapsed`
     - Call `UpdateAdaptiveParams()` to compute BDP-based Kdcv and g
     - Compute `fdcv = cntCongested / cntTotal`
     - Update alpha EMA: `alpha = (1-g)*alpha + g*fdcv`
     - If `fdcv > 0`: Apply proportional decrease
     - Reset counters and `m_windowStartTime` for next RTT window

4. **CongestionStateSet (on CA_LOSS/CA_RECOVERY)**:
   - Call `DisableDcVegas()` to disable adaptive controls during recovery

---

## Testing Recommendations

1. Run existing ns-3 TCP tests with TcpDcVegas to verify no regressions
2. Create specific test for RTT window boundaries (verify per-RTT updates)
3. Test cumulative ACK handling (compare against NewReno behavior in Stage 1)
4. Verify loss recovery uses pure NewReno (m_doingDcVegasNow = false)

---

## References

- Original Paper: Wang et al., "DC-Vegas: A delay-based TCP congestion control algorithm for datacenter applications", JNCA 2014
- Related: ns-3 TcpNewReno implementation
- Related: RFC 5681 (TCP Congestion Control)
