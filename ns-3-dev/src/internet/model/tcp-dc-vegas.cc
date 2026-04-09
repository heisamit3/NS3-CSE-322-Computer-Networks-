
#include "tcp-dc-vegas.h"

#include "ns3/boolean.h"
#include "ns3/double.h"
#include "ns3/log.h"
#include "ns3/simulator.h"
#include "ns3/uinteger.h"

#include <algorithm>
#include <cmath>

namespace ns3
{

NS_LOG_COMPONENT_DEFINE("TcpDcVegas");
NS_OBJECT_ENSURE_REGISTERED(TcpDcVegas);

TypeId
TcpDcVegas::GetTypeId()
{
    static TypeId tid = TypeId("ns3::TcpDcVegas")
                            .SetParent<TcpNewReno>()
                            .SetGroupName("Internet")
                            .AddConstructor<TcpDcVegas>()
                            .AddAttribute("AdaptiveParams",
                                          "Enable adaptive recomputation of KDcv and G per "
                                          "completed window",
                                          BooleanValue(false),
                                          MakeBooleanAccessor(&TcpDcVegas::m_adaptiveParams),
                                          MakeBooleanChecker())
                            .AddAttribute("KDcv",
                                          "Fixed DC-Vegas K threshold (packets)",
                                          UintegerValue(6),
                                          MakeUintegerAccessor(&TcpDcVegas::m_kdcv),
                                          MakeUintegerChecker<uint32_t>(1))
                            .AddAttribute("G",
                                          "Fixed DC-Vegas EMA gain",
                                          DoubleValue(0.0625),
                                          MakeDoubleAccessor(&TcpDcVegas::m_g),
                                          MakeDoubleChecker<double>(0.0, 1.0));
    return tid;
}

TcpDcVegas::TcpDcVegas()
    : TcpNewReno(),
      m_baseRtt(Time::Max()),
      m_cntRtt(0),
      m_cntCongested(0),
      m_cntTotal(0),
      m_alpha(0.0),
      m_adaptiveParams(false),
      m_kdcv(6),
      m_g(0.0625),
      m_kdcvCurrent(6),
      m_gCurrent(0.0625),
      m_bytesAckedWindow(0),
      m_windowStartTime(Seconds(0.0)),
      m_windowDuration(Seconds(0.0)),
      m_peakDeliveryRate(0.0),
      m_windowEndSeq(SequenceNumber32(0)),
      m_doingDcVegasNow(true)
{
    NS_LOG_FUNCTION(this);
}

TcpDcVegas::TcpDcVegas(const TcpDcVegas& sock)
    : TcpNewReno(sock),
      m_baseRtt(sock.m_baseRtt),
      m_cntRtt(sock.m_cntRtt),
      m_cntCongested(sock.m_cntCongested),
      m_cntTotal(sock.m_cntTotal),
      m_alpha(sock.m_alpha),
      m_adaptiveParams(sock.m_adaptiveParams),
      m_kdcv(sock.m_kdcv),
      m_g(sock.m_g),
      m_kdcvCurrent(sock.m_kdcvCurrent),
      m_gCurrent(sock.m_gCurrent),
      m_bytesAckedWindow(sock.m_bytesAckedWindow),
      m_windowStartTime(sock.m_windowStartTime),
      m_windowDuration(sock.m_windowDuration),
      m_peakDeliveryRate(sock.m_peakDeliveryRate),
      m_windowEndSeq(sock.m_windowEndSeq),
      m_doingDcVegasNow(sock.m_doingDcVegasNow)
{
    NS_LOG_FUNCTION(this);
}

TcpDcVegas::~TcpDcVegas() noexcept
{
    NS_LOG_FUNCTION(this);
}

std::string
TcpDcVegas::GetName() const
{
    return "TcpDcVegas";
}

void
TcpDcVegas::UpdateAdaptiveParams(uint32_t segmentSize)
{
    
    if (m_windowDuration.IsZero() || m_bytesAckedWindow == 0 ||
        m_baseRtt.GetNanoSeconds() == Time::Max().GetNanoSeconds())
    {
        NS_LOG_DEBUG("AdaptiveParams: skipped — insufficient data");
        return;
    }

    double windowSec = m_windowDuration.GetSeconds();
    double measuredDeliveryRate = static_cast<double>(m_bytesAckedWindow) / windowSec;

    m_peakDeliveryRate = std::max(m_peakDeliveryRate, measuredDeliveryRate);
    double deliveryRateForBdp = m_peakDeliveryRate;

    
    constexpr double kPacketNormalizationBytes = 300.0;


    double baseRttSec = m_baseRtt.GetSeconds();
    double windowRttSec = m_windowDuration.GetSeconds();
    double rttForBdpSec = std::max(baseRttSec, windowRttSec);

    double bdpBytes = deliveryRateForBdp * rttForBdpSec;
    double bdpPackets = bdpBytes / kPacketNormalizationBytes;
    
    double bdpPacketsBySegment = bdpBytes / static_cast<double>(segmentSize);
    bdpPackets = std::max(bdpPackets, 1.0); 


    double rawKdcv = (std::sqrt(1.0 + 8.0 * bdpPackets) - 3.0) / 4.0;
    uint32_t adaptiveKdcv = static_cast<uint32_t>(std::floor(rawKdcv) + 1.0);
    
    adaptiveKdcv = std::max(adaptiveKdcv, m_kdcv);
    adaptiveKdcv = std::min(adaptiveKdcv, static_cast<uint32_t>(100));
    m_kdcvCurrent = adaptiveKdcv;
    
    double rawG = 1.386 / std::sqrt(2.0 * (bdpPackets + static_cast<double>(m_kdcvCurrent)));
    double adaptiveG = rawG * 0.9; 
    adaptiveG = std::max(adaptiveG, 0.001);
    
    adaptiveG = std::min(adaptiveG, m_g);
    m_gCurrent = adaptiveG;

    NS_LOG_DEBUG("AdaptiveParams:" << " baseRttUs=" << m_baseRtt.GetMicroSeconds()
                                   << " windowDurationUs=" << m_windowDuration.GetMicroSeconds()
                                   << " rttForBdpUs=" << static_cast<uint64_t>(rttForBdpSec * 1e6)
                                   << " measuredRateMbps=" << measuredDeliveryRate * 8.0 / 1e6
                                   << " rateForBdpMbps=" << deliveryRateForBdp * 8.0 / 1e6
                                   << " bdpBytes=" << bdpBytes << " bdpPktsNorm=" << bdpPackets
                                   << " packetNormBytes=" << kPacketNormalizationBytes
                                   << " bdpPktsMss=" << bdpPacketsBySegment
                                   << " segSize=" << segmentSize << " rawKdcv=" << rawKdcv
                                   << " finalKdcv=" << m_kdcvCurrent << " rawG=" << rawG
                                   << " finalG=" << m_gCurrent);
}



void
TcpDcVegas::PktsAcked(Ptr<TcpSocketState> tcb, uint32_t segmentsAcked, const Time& rtt)
{
    NS_LOG_FUNCTION(this << tcb << segmentsAcked << rtt);

    if (rtt.IsZero())
    {
        return;
    }
    
    m_baseRtt = std::min(m_baseRtt, rtt);

    NS_LOG_DEBUG("RttSample:" << " sampleUs=" << rtt.GetMicroSeconds()
                              << " baseRttUs=" << m_baseRtt.GetMicroSeconds());

    if (!m_doingDcVegasNow)
    {
        return;
    }
    
    m_bytesAckedWindow += segmentsAcked * tcb->m_segmentSize;

    
    double rttSec = rtt.GetSeconds();
    double baseSec = m_baseRtt.GetSeconds();

    if (rttSec <= 0.0)
    {
        return;
    }
    double w = static_cast<double>(tcb->m_cWnd.Get()) / tcb->m_segmentSize;
    double q = 0.0;
    if (rttSec > baseSec)
    {
        q = w * (rttSec - baseSec) / rttSec;
    }

    m_cntTotal++;
    if (q > static_cast<double>(m_kdcvCurrent))
    {
        m_cntCongested++;
    }

    m_cntRtt++;

    NS_LOG_DEBUG("PktsAcked:" << " rtt=" << rtt.GetMicroSeconds() << "us"
                              << " baseRtt=" << m_baseRtt.GetMicroSeconds() << "us"
                              << " w=" << w << " q=" << q << " kdcvCurrent=" << m_kdcvCurrent
                              << " congested=" << m_cntCongested << "/" << m_cntTotal);
}


void
TcpDcVegas::IncreaseWindow(Ptr<TcpSocketState> tcb, uint32_t segmentsAcked)
{
    NS_LOG_FUNCTION(this << tcb << segmentsAcked);

    if (!m_doingDcVegasNow)
    {
        
        TcpNewReno::IncreaseWindow(tcb, segmentsAcked);
        return;
    }
    
    TcpNewReno::IncreaseWindow(tcb, segmentsAcked);

    if (m_windowEndSeq == SequenceNumber32(0))
    {
        
        m_windowEndSeq = tcb->m_nextTxSequence;
        m_windowStartTime = Simulator::Now();
        return;
    }

    if ((tcb->m_lastAckedSeq - m_windowEndSeq)<0)
    {
        return; 
    }

    Time now = Simulator::Now();

    
    m_windowDuration = now - m_windowStartTime;

    
    if (!m_adaptiveParams)
    {
        m_kdcvCurrent = m_kdcv;
        m_gCurrent = m_g;
    }

    if (m_adaptiveParams)
    {
        UpdateAdaptiveParams(tcb->m_segmentSize);
    }

    
    if (m_cntTotal > 0)
    {
        double fdcv = static_cast<double>(m_cntCongested) / static_cast<double>(m_cntTotal);

        
        m_alpha = (1.0 - m_gCurrent) * m_alpha + m_gCurrent * fdcv;
        m_alpha = std::max(0.0, std::min(1.0, m_alpha));

        
        if (fdcv > 0.0)
        {
            
            double newCwnd = static_cast<double>(tcb->m_cWnd.Get()) * (1.0 - m_alpha / 2.0);
            tcb->m_cWnd =
                static_cast<uint32_t>(std::max(static_cast<double>(tcb->m_segmentSize), newCwnd));
        }

        NS_LOG_DEBUG("Window-complete:" << " fdcv=" << fdcv << " alpha=" << m_alpha
                                        << " cwnd=" << tcb->m_cWnd << " kdcv=" << m_kdcv
                                        << " kdcvCurrent=" << m_kdcvCurrent << " gFixed=" << m_g
                                        << " gCurrent=" << m_gCurrent << " samples=" << m_cntTotal
                                        << " congested=" << m_cntCongested);
    }

    
    m_windowEndSeq = tcb->m_nextTxSequence;
    m_windowStartTime = now;
    m_bytesAckedWindow = 0;
    m_cntTotal = 0;
    m_cntCongested = 0;
    m_cntRtt = 0;
}


uint32_t
TcpDcVegas::GetSsThresh(Ptr<const TcpSocketState> tcb, uint32_t bytesInFlight)
{
    NS_LOG_FUNCTION(this << tcb << bytesInFlight);
    
    return std::max(tcb->m_cWnd.Get() / 2, 2 * tcb->m_segmentSize);
}

void
TcpDcVegas::CongestionStateSet(Ptr<TcpSocketState> tcb,
                               const TcpSocketState::TcpCongState_t newState)
{
    NS_LOG_FUNCTION(this << tcb << newState);

    if (newState == TcpSocketState::CA_OPEN)
    {
        
        EnableDcVegas(tcb);
    }
    else if (newState == TcpSocketState::CA_LOSS || newState == TcpSocketState::CA_RECOVERY)
    {
        
        DisableDcVegas();

        NS_LOG_DEBUG("Loss/Recovery: cwnd=" << tcb->m_cWnd);
    }
}


Ptr<TcpCongestionOps>
TcpDcVegas::Fork()
{
    NS_LOG_FUNCTION(this);
    return CopyObject<TcpDcVegas>(this);
}


void
TcpDcVegas::EnableDcVegas(Ptr<TcpSocketState> tcb)
{
    NS_LOG_FUNCTION(this << tcb);
    m_doingDcVegasNow = true;
    m_windowEndSeq = tcb->m_nextTxSequence;
    m_windowStartTime = Simulator::Now();
    m_windowDuration = Seconds(0.0);
    m_bytesAckedWindow = 0;
    m_peakDeliveryRate = 0.0;
    m_kdcvCurrent = m_kdcv;
    m_gCurrent = m_g;
    m_cntRtt = 0;
    m_cntCongested = 0;
    m_cntTotal = 0;
}

void
TcpDcVegas::DisableDcVegas()
{
    NS_LOG_FUNCTION(this);
    m_doingDcVegasNow = false;
    m_windowEndSeq = SequenceNumber32(0);
    m_bytesAckedWindow = 0;
    m_peakDeliveryRate = 0.0;
    m_kdcvCurrent = m_kdcv;
    m_gCurrent = m_g;
    m_cntRtt = 0;
    m_cntCongested = 0;
    m_cntTotal = 0;
}

} 
