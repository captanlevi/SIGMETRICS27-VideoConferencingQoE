from .extractor import QoEExtractor
from .labels import QoSLabel

from ..core import PacketInfo
from ..rtp.ssrcOps import groupPacketsBySSRC

# An SSRC is only labelled in an interval if it has at least this many packets
# there, and at least this fraction of all packets in the interval.
MIN_SSRC_PACKETS = 8
FRACTION_PACKET_THRESHOLD = 0.08


def getLabelsFromIntervalPackets(
    packets: list[PacketInfo],
    recv_user_ssrc_mapping: dict,
    min_ssrc_packets: int,
    interval_in_seconds: int,
):
    """
    These packets are recieved by a user, so from the recv_user_POV
    """
    qos_labels: list[QoSLabel] = []
    if len(packets) == 0:
        return qos_labels

    # interval_in_seconds is the nominal interval length; it is the divisor for
    # rate features such as pps and media_coverage_ratio
    ssrc_to_packets = groupPacketsBySSRC(packets)

    # Now checking for each SSRC
    for ssrc, ssrc_packets in ssrc_to_packets.items():
        # start by isolating ssrc and ssrc packets

        if len(ssrc_packets) < min_ssrc_packets:
            continue
        if len(ssrc_packets) / len(packets) < FRACTION_PACKET_THRESHOLD:
            # speacial case to continue when fraction of packets is not enough to make a call
            continue
        if ssrc_packets[-1].timestamp == ssrc_packets[0].timestamp:
            # special case, when time difference between ssrc packets is 0, drop it
            continue

        if ssrc not in recv_user_ssrc_mapping:
            # only SSRCs classified over the whole flow (rtp/ssrcOps.getSSRCs) are labelled
            continue

        recv_media_type = recv_user_ssrc_mapping[ssrc]

        if recv_media_type == "video/screen":

            extractor = QoEExtractor(
                ssrc_packets=ssrc_packets, interval_in_seconds=interval_in_seconds
            )
            # Now appending label for this ssrc
            qos_labels.append(
                QoSLabel(
                    media_type=recv_media_type,
                    fr=extractor.getFrameRate(),
                    disorder_count=extractor.getDisorder(),
                    loss_count=extractor.getLoss(),
                    pps=len(ssrc_packets) / interval_in_seconds,
                    media_coverage_ratio=-1,
                    bitrate=extractor.getBitRate(),
                    ssrc=ssrc,
                    fraction_packets=len(ssrc_packets) / len(packets),
                    ts_diff_top=-1,
                    is_speech=False,
                    average_frame_size=extractor.getAverageFrameSize(),
                    jitter=-1,
                    pixels=extractor.getPixels(),
                    median_frame_size=extractor.getMedianFrameSize(),
                    ppf=extractor.getPPF(),
                )
            )

        if recv_media_type == "audio":
            extractor = QoEExtractor(
                ssrc_packets=ssrc_packets, interval_in_seconds=interval_in_seconds
            )

            qos_labels.append(
                QoSLabel(
                    media_type=recv_media_type,
                    fr=-1,
                    fraction_packets=len(ssrc_packets) / len(packets),
                    ssrc=ssrc,
                    bitrate=extractor.getBitRate(),
                    disorder_count=extractor.getDisorder(),
                    loss_count=extractor.getLoss(),
                    pps=len(ssrc_packets) / interval_in_seconds,
                    media_coverage_ratio=extractor.getAudioDeliveredInSeconds()
                    / interval_in_seconds,
                    ts_diff_top=extractor.getMostCommonTSDiff(),
                    is_speech=False,
                    average_frame_size=-1,
                    jitter=extractor.getNetworkJitter(),
                    pixels=-1,
                    median_frame_size=-1,
                    ppf=-1,
                )
            )

    return qos_labels
