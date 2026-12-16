from typing import List, Dict, Any
from ..core import PacketInfo
import collections
import math
import numpy as np

"""
This while module only works for RTP packets
"""

# --- Define Heuristic Thresholds ---
# These values are chosen based on common RTP media stream characteristics.
# They might require fine-tuning based on specific network conditions or codecs.
AUDIO_AVG_PACKET_LENGTH_MAX = 400  # Max average length for audio packets (bytes)
VIDEO_AVG_PACKET_LENGTH_MIN = (
    250  # Min average length for video packets (bytes), cause i found videos this low
)
AUDIO_MARKER_RATIO_MAX = 0.1  # Max ratio of marker bits to total packets for audio
AUDIO_TIMESTAMP_INCREASING_RATIO_MIN = (
    0.9  # Min ratio of timestamps that are increasing for audio
)
VIDEO_MARKER_RATIO_MIN = 0.10  # Min ratio of marker bits to total packets for video
VIDEO_MARKER_TO_UNIQUE_TS_RATIO_MIN = (
    0.6  # Min ratio of markers to unique timestamps for video
)
VIDEO_MARKER_TO_UNIQUE_TS_RATIO_MAX = (
    1.4  # Max ratio of markers to unique timestamps for video
)
VIDEO_TIMES_TIMESTAMP_CHENGED_AFTER_MARKER_RATIO_MIN = (
    0.8  # Min ratio of times timestamp changed after marker for video
)
MIN_UNIQUE_TIMESTAMPS_RATIO_FOR_MEDIA = (
    0.005  # Min ratio of unique timestamps to total packets for media
)
MAX_IAT_FOR_BURST_IN_SECONDS = 3

DOMINANT_AUDIO_TS_DIFF_RATIO_MIN = (
    0.6  # At least 60% of timestamp differences should be the most common one
)
# Typical audio timestamp increments (in RTP clock units) for common clock rates (8kHz, 16kHz, 48kHz)
# and common packetization intervals (20ms, 40ms, 60ms, etc.).
# 8kHz: 20ms -> 160; 40ms -> 320; 60ms -> 480
# 16kHz: 20ms -> 320; 40ms -> 640; 60ms -> 960
# 48kHz: 20ms -> 960; 40ms -> 1920; 60ms -> 2880
TYPICAL_AUDIO_TS_INCREMENTS = {160, 320, 480, 640, 960, 1920, 2880}


class Burst:
    def __init__(self, packets: List[PacketInfo]):
        self.packets = packets

    def addPacket(self, packet: PacketInfo):
        self.packets.append(packet)

    def __len__(self):
        return len(self.packets)

    def __repr__(self):
        return f"Burst(packets={len(self.packets)})"


class Features:
    def __init__(
        self,
        average_packet_length: float,
        num_unique_timestamps: int,
        payload_type_counts: Dict[int, int],
        times_timestamp_changed_after_marker: int,
        num_timestamp_increasing: int,
        num_markers: int,
        num_packets: int,
        timestamp_diff_counts: collections.Counter,
    ):
        self.avg_packet_length = average_packet_length
        self.num_unique_timestamps = num_unique_timestamps
        self.num_markers = num_markers
        self.num_packets = num_packets
        self.timestamp_diff_counts = timestamp_diff_counts

        self.payload_type_counts = payload_type_counts
        self.times_timestamp_changed_after_marker = times_timestamp_changed_after_marker
        self.num_timestamp_increasing = num_timestamp_increasing

    def __repr__(self):
        return (
            f"Features(avg_packet_length={self.avg_packet_length:.2f}, "
            f"num_unique_timestamps={self.num_unique_timestamps}, "
            f"num_markers={self.num_markers}, "
            f"num_packets={self.num_packets}, "
            f"timestamp_diff_counts={self.timestamp_diff_counts.most_common(3)}, "
            f"payload_type_counts={self.payload_type_counts}, "
            f"times_timestamp_changed_after_marker={self.times_timestamp_changed_after_marker})"
        )

    @staticmethod
    def getFeaturesFromPackets(packets: List[PacketInfo]) -> "Features":
        """
        Extracts features from a list of PacketInfo objects belonging to a single SSRC burst.
        It is assumed that packets are from a burst, of the same SSRC, and sorted by timestamp.
        """

        # Initialize feature variables
        timestamps = []
        marker_count = 0
        total_length = 0
        total_packets = 0
        payload_types = collections.defaultdict(int)
        timestamp_diff_counter = collections.Counter()
        times_timestamp_changed_after_marker = 0
        num_timestamp_increasing = 0

        # Tracking variables for sequential analysis
        prev_timestamp = None
        is_prev_marker = False

        for packet in packets:
            rtp_header = packet.rtp_header
            if rtp_header is None:
                # print("[Warning] Packet with missing RTP header, Skipping packet.")
                continue

            # Safely get RTP header fields, providing default values if missing
            timestamp = rtp_header.get("timestamp", None)
            marker = rtp_header.get("marker", 0)  # Default marker to 0 if not present
            payload_type = rtp_header.get(
                "payload_type", -1
            )  # Default payload_type to -1
            length = packet.length

            if timestamp is None:
                # print("[Warning] Packet with RTP header missing timestamp, Skipping packet.")
                continue

            timestamps.append(timestamp)
            marker_count += marker
            total_length += length
            total_packets += 1
            payload_types[payload_type] += 1

            # Check if timestamp changed after a marker bit was set in the previous packet.
            # This is a strong indicator for video frames where a marker often signals
            # the last packet of a frame, and the next frame (and its packets) will have a new timestamp.
            if (
                is_prev_marker
                and prev_timestamp is not None
                and timestamp > prev_timestamp
            ):
                times_timestamp_changed_after_marker += 1

            if prev_timestamp is not None:
                timestamp_diff = timestamp - prev_timestamp
                timestamp_diff_counter[timestamp_diff] += 1
                if timestamp_diff > 0:
                    num_timestamp_increasing += 1
            # Update tracking variables for the next iteration
            prev_timestamp = timestamp
            is_prev_marker = marker == 1  # Ensure boolean comparison

        # Calculate derived features
        unique_timestamps = len(set(timestamps))
        avg_packet_length = total_length / total_packets if total_packets > 0 else 0

        return Features(
            average_packet_length=avg_packet_length,
            num_unique_timestamps=unique_timestamps,
            payload_type_counts=payload_types,
            times_timestamp_changed_after_marker=times_timestamp_changed_after_marker,
            num_markers=marker_count,
            num_packets=total_packets,
            num_timestamp_increasing=num_timestamp_increasing,
            timestamp_diff_counts=timestamp_diff_counter,
        )


def getSSRCType(features: Features, min_packets_per_ssrc_burst: int) -> str:
    """
    Classifies the SSRC type based on the provided features.
    This function uses a combination of heuristics and domain knowledge to
    distinguish between "audio", "video/screen", and "unknown" media streams.

    Args:
        features: An instance of Features containing characteristics of the SSRC's packet stream.

    Returns:
        A string indicating the classified media type: "video/screen", "audio", or "unknown".
    """

    # 1. Basic sanity check: If too few packets in the burst, it's not enough to classify reliably.
    if features.num_packets < min_packets_per_ssrc_burst:
        return "unknown"

    # 2. Calculate derived ratios for easier comparison with thresholds
    # Avoid division by zero by providing default values or checking for zero denominators.
    marker_to_unique_timestamps_ratio = (
        features.num_markers / features.num_unique_timestamps
        if features.num_unique_timestamps > 0
        else float("inf")
    )
    timestamp_increasing_ratio = (
        features.num_timestamp_increasing / features.num_packets
        if features.num_packets > 0
        else 0
    )
    markers_to_num_packets_ratio = (
        features.num_markers / features.num_packets if features.num_packets > 0 else 0
    )
    # Handle case where num_markers is 0 to avoid division by zero
    timestamp_changed_after_marker_ratio = (
        features.times_timestamp_changed_after_marker / features.num_markers
        if features.num_markers > 0
        else 0
    )

    # Get the most common payload type for hinting
    most_common_payload_type = None
    if features.payload_type_counts:
        max_count = 0
        for payload_type, count in features.payload_type_counts.items():
            if count > max_count:
                max_count = count
                most_common_payload_type = payload_type

    total_timestamp_diffs = sum(features.timestamp_diff_counts.values())
    all_diffs = list(features.timestamp_diff_counts.keys())
    most_common_diff, most_common_diff_count = (
        features.timestamp_diff_counts.most_common(1)[0]
    )

    if most_common_diff <= 0:
        # if most common diff is 0, then definately not audio
        most_common_diff_count = 0
    # also include multiples or divisors of current most_common_diff
    if most_common_diff > 0:
        for diff in all_diffs:
            if diff == most_common_diff or diff <= 0:
                continue
            elif diff > most_common_diff:
                if diff % most_common_diff == 0:
                    most_common_diff_count += features.timestamp_diff_counts[diff]
            else:
                if most_common_diff % diff == 0:
                    most_common_diff_count += features.timestamp_diff_counts[diff]

    most_common_diff_ratio = (
        most_common_diff_count / total_timestamp_diffs
        if total_timestamp_diffs > 0
        else 0
    )

    # 3. Define Heuristic-based Classification Logic

    # --- Audio Classification Criteria ---
    # Audio streams typically have:
    # - Small average packet length (e.g., 50-200 bytes for typical codecs).
    # - Very low marker bit frequency (markers usually only at the start of a talk spurt, not every packet).
    # - Timestamps increase regularly with a low standard deviation of differences (e.g., 8kHz or 48kHz clock rates).
    # - High ratio of increasing timestamps (each audio packet typically contains new samples and thus a new timestamp).
    is_audio_candidate = (
        features.avg_packet_length < AUDIO_AVG_PACKET_LENGTH_MAX
        and markers_to_num_packets_ratio < AUDIO_MARKER_RATIO_MAX
        and most_common_diff_ratio > DOMINANT_AUDIO_TS_DIFF_RATIO_MIN
        and timestamp_increasing_ratio > AUDIO_TIMESTAMP_INCREASING_RATIO_MIN
    )

    # very strong indication that its an audio
    is_audio_candidate = is_audio_candidate or (
        (most_common_diff_ratio > DOMINANT_AUDIO_TS_DIFF_RATIO_MIN)
        and (most_common_diff in TYPICAL_AUDIO_TS_INCREMENTS)
    )

    # --- Video/Screen Classification Criteria ---
    # Video streams typically have:
    # - Larger average packet length (frames are larger, split into more packets).
    # - Higher marker bit frequency (often one marker per video frame).
    # - Marker count is usually close to the number of unique timestamps (each marker often denotes a new frame, which has a unique timestamp).
    # - Timestamp changes consistently after a marker (new frame starts with new timestamp).
    is_video_candidate = (
        features.avg_packet_length > VIDEO_AVG_PACKET_LENGTH_MIN
        and markers_to_num_packets_ratio > VIDEO_MARKER_RATIO_MIN
        and VIDEO_MARKER_TO_UNIQUE_TS_RATIO_MIN
        <= marker_to_unique_timestamps_ratio
        <= VIDEO_MARKER_TO_UNIQUE_TS_RATIO_MAX
        and timestamp_changed_after_marker_ratio
        >= VIDEO_TIMES_TIMESTAMP_CHENGED_AFTER_MARKER_RATIO_MIN
    )

    # 4. Prioritize and Refine Classification
    # Give priority to video if characteristics are strong, as video patterns are often more distinct.

    if is_video_candidate:
        # If not a common video payload type, but the heuristics are very strong, classify as video.
        # For example, very large packets and marker-to-unique-TS ratio very close to 1.
        if (
            features.avg_packet_length >= 600
            and marker_to_unique_timestamps_ratio >= 0.9
        ):
            return "video/screen"

    if is_audio_candidate:
        # string audio candidate
        if (
            features.avg_packet_length <= 250
            and markers_to_num_packets_ratio <= 0.01
            and most_common_diff >= 0.9
        ):
            return "audio"

    # 5. Fallback and Edge Cases for "unknown"
    # If no clear classification from the above heuristics, use payload type as a last resort
    # or classify as unknown based on other unusual patterns.

    if is_video_candidate and not is_audio_candidate:
        return "video/screen"
    elif is_audio_candidate and not is_video_candidate:
        return "audio"
    elif is_video_candidate and is_audio_candidate:
        if most_common_payload_type == 111:  # Common Opus audio
            return "audio"
        if most_common_payload_type == 119:  # Common video
            return "video/screen"

    # If the SSRC has very few unique timestamps compared to total packets, it's likely not media.
    # This often catches control streams or malformed streams that send many packets with the same timestamp.
    # I know this is a redundend check, but it helps understanding the logic better
    if (
        features.num_unique_timestamps / features.num_packets
        < MIN_UNIQUE_TIMESTAMPS_RATIO_FOR_MEDIA
    ):
        return "unknown"

    # If none of the above conditions are met, it's unclassifiable with current heuristics.
    return "unknown"


def getBurstsFromPackets(
    packets: List[PacketInfo],
    ssrc,
    max_iat_seconds: float = MAX_IAT_FOR_BURST_IN_SECONDS,
) -> List[Burst]:
    """
    Groups packets into bursts based on inter-arrival times (IAT).
    A new burst starts if the IAT between consecutive packets exceeds `max_iat_seconds`.

    Args:
        packets: A list of PacketInfo objects for a single SSRC, assumed to be sorted by timestamp.
        max_iat_seconds: The maximum allowed inter-arrival time (in seconds) between two
                         consecutive packets for them to be considered part of the same burst.

    Returns:
        A list of Burst objects.
    """
    bursts: List[Burst] = []

    current_burst = Burst([])
    prev_timestamp = None

    for packet in packets:
        # Using packet.timestamp (UNIX time) for burst detection as clarified by the user.
        current_timestamp = packet.timestamp
        if current_timestamp is None:
            # print(f"[Warning] Packet for SSRC {packet.rtp_header.get('ssrc')} has no timestamp, skipping.")
            continue  # Skip packets without a timestamp

        iat_seconds = 0
        if prev_timestamp is not None:
            # Calculate IAT using UNIX timestamps.
            iat_seconds = current_timestamp - prev_timestamp
            # It's crucial that packets are sorted. If not, this warning helps identify data issues.
            if iat_seconds < 0:
                print(
                    f"[Warning] ssrc = {ssrc} Packets are not strictly sorted by timestamp. IAT: {iat_seconds}"
                )
                # This might indicate data quality issues. The burst logic will proceed,
                # but results might be less reliable for this SSRC.

        # If IAT exceeds the maximum, start a new burst.
        if iat_seconds > max_iat_seconds:
            if len(current_burst.packets) > 0:  # Only append non-empty bursts
                bursts.append(current_burst)
            current_burst = Burst([packet])  # Start a new burst with the current packet
        else:
            current_burst.addPacket(packet)  # Add packet to the current burst

        prev_timestamp = current_timestamp

    # Add the last burst if it contains any packets
    if len(current_burst.packets) > 0:
        bursts.append(current_burst)
    return bursts


def processSingleSSRCPackets(
    ssrc_packets: List[PacketInfo], ssrc, min_packets_per_ssrc_burst
) -> tuple[str, list]:
    """
    Processes all packets for a single SSRC, groups them into bursts,
    extracts features for each burst, and determines the overall SSRC type.

    Args:
        ssrc_packets: List of PacketInfo objects for a single SSRC.
        min_packets_for_ssrc_classification: Minimum total packets an SSRC must have
                                             to be considered for classification.

    Returns:
        A string indicating the classified media type: "video/screen", "audio", or "unknown".
    """

    bursts = getBurstsFromPackets(packets=ssrc_packets, ssrc=ssrc)
    features_lst = []
    bursts = [
        burst for burst in bursts if len(burst.packets) >= min_packets_per_ssrc_burst
    ]  # Filter out bursts that are too small
    # doing this also ensures that when there are multiple classification for same SSRC its legit, and because the burst had too little packets
    if not bursts:  # If no valid bursts are found for this SSRC
        return "unknown", features_lst

    if len(bursts) > 1:
        # print(f"[Warning] SSRC = {ssrc} has {len(bursts)} bursts, which may indicate irregular packet flow or multiple media types.")
        pass
    classification_results = []
    weightage = []

    for burst in bursts:
        if len(burst.packets) > 0:  # Ensure burst is not empty before processing
            features = Features.getFeaturesFromPackets(burst.packets)
            features_lst.append(features)
            classification_results.append(
                getSSRCType(
                    features, min_packets_per_ssrc_burst=min_packets_per_ssrc_burst
                )
            )
            weightage.append(len(burst.packets))

    if (
        not classification_results
    ):  # If no bursts yielded a classification (e.g., all bursts too small)
        return "unknown", features_lst

    # now do a weighted average
    weight_dict = dict()
    total_weight = sum(weightage)
    for classification_result, weight in zip(classification_results, weightage):
        if classification_result not in weight_dict:
            weight_dict[classification_result] = 0
        weight_dict[classification_result] += weight / total_weight

    weight_result = [(w, r) for r, w in weight_dict.items()]
    weight_result.sort(reverse=True)

    results = [r for _, r in weight_result]
    if "video/screen" in results and "audio" in results:
        print(
            "CRITICAL - SSRC bursts are both audio and video for same ssrc, returning unknown"
        )
        return "unknown", features_lst
    return weight_result[0][1], features_lst


def groupPacketsBySSRC(stream: List[PacketInfo]) -> Dict[str, List[PacketInfo]]:
    """
    Helper function to group packets from the input stream by their SSRC.

    Args:
        stream: The list of PacketInfo objects.

    Returns:
        A dictionary where keys are SSRCs and values are lists of PacketInfo
        objects belonging to that SSRC.
    """
    ssrc_groups = collections.defaultdict(list)
    for packet in stream:
        rtp_header = packet.rtp_header
        if rtp_header is None:
            continue
        ssrc = rtp_header.get("ssrc")
        if ssrc is not None:
            ssrc_groups[ssrc].append(packet)
    return ssrc_groups


def getSSRCFromCSRCStream(packets: list[PacketInfo]) -> list[str]:
    """
    The problem this function solves is the use of CSRCs
    """

    ssrcs = set()

    for p in packets:
        rtp_header = p.rtp_header
        if rtp_header is None:
            continue
        ssrcs.update(rtp_header["csrc"])
    return list(ssrcs)


def getSSRCHeaderInfoFromPackets(rtp_packet_stream: List[PacketInfo]):
    """
    rtp_packet_stream, always has an rtp_header field
    """
    dct = {
        "timestamps": [],
        "lengths": [],
        "directions": [],
        "packet_timestamps": [],
        "markers": [],
        "payload_types": [],
    }

    for packet in rtp_packet_stream:
        rtp_header = packet.rtp_header
        if rtp_header is None:
            continue
        dct["timestamps"].append(int(rtp_header["timestamp"]))
        dct["lengths"].append(int(packet.length))
        dct["directions"].append(packet.direction)
        dct["packet_timestamps"].append(packet.timestamp)
        dct["markers"].append(
            1 if rtp_header["marker"] in ["True", 1, "yes", "true"] else 0
        )
        dct["payload_types"].append(
            int(rtp_header["payload_type"]) if "payload_type" in rtp_header else -1
        )

    # asserting that all packets have the same direction
    if len(set(dct["directions"])) > 1:
        assert (
            False
        ), "Packets in the stream have different directions, this is not expected for SSRC classification"

    return dct


def getSSRCs(
    packet_stream: List[PacketInfo],
    get_features=False,
    min_packets_per_ssrc: int = 500,
    min_packets_per_ssrc_burst: int = 20,
) -> dict[str, str | dict]:
    """
    Classifies valid SSRCs into either "video/screen", "audio", or "unknown" based on
    RTP packet characteristics.

    Args:
        packet_stream: A list of PacketInfo objects, expected to be sorted by timestamp.

    Returns:
        A dictionary where keys are SSRCs (integers) and values are strings indicating
        the classified media type: "video/screen", "audio", or "unknown".
    """

    ssrc_groups = groupPacketsBySSRC(packet_stream)
    classified_ssrcs = {}
    for ssrc, packets in ssrc_groups.items():
        # All packets here are RTP
        if len(packets) < min_packets_per_ssrc:
            continue
        classification, features = processSingleSSRCPackets(
            packets, ssrc, min_packets_per_ssrc_burst=min_packets_per_ssrc_burst
        )
        if get_features:
            classified_ssrcs[ssrc] = {
                "result": classification,
                "features": features,
                **getSSRCHeaderInfoFromPackets(packets),
            }
        else:
            classified_ssrcs[ssrc] = classification

    return classified_ssrcs
