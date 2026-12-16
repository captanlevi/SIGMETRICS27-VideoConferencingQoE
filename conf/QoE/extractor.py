from ..core import PacketInfo
from collections import Counter, defaultdict
import numpy as np
import math, statistics

"""

| Resolution | Approx. frame size | Packets per frame (≈) |
| ---------- | ------------------ | --------------------- |
| 240p       | ~1 KB/frame        | 1–2 packets           |
| 480p       | ~3 KB/frame        | 2–3 packets           |
| 720p       | ~6–8 KB/frame      | 5–7 packets           |
| 1080p      | ~15 KB/frame       | 10–12 packets         |



"""


def get_ppf_to_res(ppf: float):
    if ppf < 2:
        return "240p"
    elif ppf <= 3:
        return "480p"
    elif ppf <= 7:
        return "720p"
    else:
        return "1080p"


def pixels_to_resolution(num_pixels, snap=False):
    """
    Convert total number of pixels to width and height (16:9 aspect ratio).

    Args:
        num_pixels (float): total number of pixels in the frame
        snap (bool): if True, snap to nearest common resolution

    Returns:
        (W, H) tuple: width and height in pixels
    """
    # Compute continuous width and height from pixels
    ar_w, ar_h = 16, 9
    H = math.sqrt(num_pixels * (ar_h / ar_w))
    W = (ar_w / ar_h) * H
    W, H = int(round(W)), int(round(H))

    if snap:
        # Define common video conferencing resolutions
        common_res = [(320, 240), (640, 360), (960, 540), (1280, 720), (1920, 1080)]
        # Find nearest resolution
        W, H = min(common_res, key=lambda wh: (wh[0] - W) ** 2 + (wh[1] - H) ** 2)

    return W, H


def medianFrameSizeToResolution(size: float):
    bpp = 0.08  # typical conference P-frame compression
    pixels = (size * 8) / bpp
    return pixels_to_resolution(num_pixels=pixels)


def get_video_quality_from_fps(fps: float):
    """
    Categorize video fluidity based on frame rate (fps).
    """
    if fps <= 8:
        return "very_low_video"  # Possibly stalled or frozen
    elif fps <= 15:
        return "low_video"  # Low-motion or bandwidth-constrained
    elif fps <= 25:
        return "good_video"  # Normal conferencing quality
    else:
        return "high_video"  # Smooth, high-quality stream


def get_audio_quality_from_acr(acr: float) -> str:
    """
    Estimate qualitative audio quality from the ACR metric.

    The ACR (Audio Clarity Ratio) is ideally 1.0, representing perfect audio clarity.
    Quality levels degrade proportionally to the deviation from 1.0.
    """
    err = abs(1 - acr)

    if err <= 0.1:
        return "high_audio"  # Near-perfect clarity
    elif err <= 0.2:
        return "normal_audio"  # Minor degradation, acceptable quality
    elif err <= 0.4:
        return "low_audio"  # Noticeable degradation
    else:
        return "bad_audio"  # Poor clarity, heavy distortion


def fps_scorer(fps_quality: str) -> int:
    """
    if fps <= 8:
        return "very_low_video"  # Possibly stalled or frozen
    elif fps <= 15:
        return "low_video"  # Low-motion or bandwidth-constrained
    elif fps <= 25:
        return "good_video"  # Normal conferencing quality
    else:
        return "high_video"  # Smooth, high-quality stream
    """

    if fps_quality == "very_low_video":
        return 0
    elif fps_quality == "low_video":
        return 1
    elif fps_quality == "good_video":
        return 2
    elif fps_quality == "high_video":
        return 3
    else:
        raise ValueError(f"unknown fps quality {fps_quality}")


def res_scorer(res_quality: str) -> int:
    """
    if ppf < 2:
        return "240p"
    elif ppf <= 3:
        return "480p"
    elif ppf <= 7:
        return "720p"
    else:
        return "1080p"
    """

    if res_quality == "240p":
        return 0
    elif res_quality == "480p":
        return 1
    elif res_quality == "720p":
        return 2
    elif res_quality == "1080p":
        return 3
    else:
        raise ValueError(f"unknown res quality {res_quality}")


def acr_scorer(acr_quality: str) -> int:
    """
    if err <= 0.1:
        return "high_audio"  # Near-perfect clarity
    elif err <= 0.2:
        return "normal_audio"  # Minor degradation, acceptable quality
    elif err <= 0.4:
        return "low_audio"  # Noticeable degradation
    else:
        return "bad_audio"  # Poor clarity, heavy distortion

    """

    if acr_quality == "bad_audio":
        return 0
    elif acr_quality == "low_audio":
        return 1
    elif acr_quality == "normal_audio":
        return 2
    elif acr_quality == "high_audio":
        return 3
    else:
        raise ValueError(f"unknown acr quality {acr_quality}")


class QoEExtractor:
    """
    This class takes in as input packets of a particular SSRC
    AGAIN REMEMBER ALL PACKETS ARE ASSUMED TO COME FROM THE SAME SSRC
    """

    def __init__(self, ssrc_packets: list[PacketInfo], interval_in_seconds: float):
        self.timestamps = []
        self.sequence_numbers = []
        self.sizes = []
        self.network_timestamps = [packet.timestamp for packet in ssrc_packets]

        self.interval_in_seconds = interval_in_seconds
        assert (
            self.interval_in_seconds > 0
        ), f"found time interval as {self.interval_in_seconds}, num_packets = {len(ssrc_packets)}, timestamps = {[p.timestamp for p in ssrc_packets]}"

        self._initialize(sorted(ssrc_packets, key=lambda x: x.timestamp))

    def _initialize(self, packets: list[PacketInfo]):
        ssrc_set = set()
        self.num_markers: int = 0
        for p in packets:
            rtp_header = p.rtp_header
            if rtp_header is None:
                continue

            ssrc = rtp_header["ssrc"]
            ssrc_set.add(ssrc)

            if len(ssrc_set) > 1:
                assert False, "QoSExtractor must recieve packets of one ssrc only"

            self.timestamps.append(rtp_header["timestamp"])
            self.sequence_numbers.append(rtp_header["sequence_number"])
            self.sizes.append(p.length)

            if rtp_header["marker"] == 1:
                self.num_markers += 1

        self.num_unique_timestamps: int = len(set(self.timestamps))
        self.loss, self.disorder = lossAndDisorder(
            sequence_numbers=self.sequence_numbers
        )
        self.most_common_ts_diff: int = Counter(
            [
                self.timestamps[i] - self.timestamps[i - 1]
                for i in range(1, len(self.timestamps))
            ]
        ).most_common(1)[0][0]

    def getFrameRate(self) -> float:
        return self.num_unique_timestamps / self.interval_in_seconds

    def getPPF(self) -> float:
        # literally number of ssrc packets / number of frames
        return (
            len(self.sizes) / self.num_unique_timestamps
            if self.num_unique_timestamps > 0
            else 0
        )

    def getLoss(self) -> int:
        return self.loss

    def getDisorder(self) -> int:
        return self.disorder

    def getMostCommonTSDiff(self) -> int:
        return self.most_common_ts_diff

    def getSampleRateAndFrameDurationAudio(self):
        """
        This function is specifically for audio,
        The assumed sample rate is not for video, so dont use it for video please
        """
        most_common_ts_diff = self.getMostCommonTSDiff()

        if most_common_ts_diff % 960 == 0:
            sample_rate = 48000
        elif most_common_ts_diff % 160 == 0:
            sample_rate = 8000
        else:
            print(
                f"⚠️ WARNING: Unusual timestamp diff {most_common_ts_diff}, assuming 48000Hz"
            )
            sample_rate = 48000  # default to Opus

        # frame_duration = samples / sample_rate
        frame_duration = most_common_ts_diff / sample_rate

        return sample_rate, frame_duration

    def getAudioDeliveredInSeconds(self) -> float:
        sample_rate, _ = self.getSampleRateAndFrameDurationAudio()
        audio_delivered_in_seconds = (
            max(self.timestamps) - min(self.timestamps)
        ) / sample_rate
        return audio_delivered_in_seconds

    def getAverageFrameSize(self) -> float:
        """
        Problem here is that i am also including the I frames
        """
        timestamp_to_sizes = dict()
        for timestamp, size in zip(self.timestamps, self.sizes):
            if timestamp not in timestamp_to_sizes:
                timestamp_to_sizes[timestamp] = []
            timestamp_to_sizes[timestamp].append(size)

        sums = [sum(x) for x in list(timestamp_to_sizes.values())]

        return sum(sums) / len(sums)

    def getAverageSize(self) -> float:
        # in bytes
        return sum(self.sizes) / len(self.sizes) if len(self.sizes) > 0 else 0

    def getTotalBytes(self) -> int:
        return sum(self.sizes)

    def getBitRate(self) -> float:
        # in kbps
        return ((sum(self.sizes) * 8) / self.interval_in_seconds) / 1000

    def getNetworkJitter(self) -> float:
        """
        Calculates jitter from a list of received packet timestamps.
        Returns:
            float: The calculated jitter value (standard deviation of inter-arrival times).
        """
        if len(self.network_timestamps) < 2:
            return 0.0  # Not enough packets to calculate jitter

        # 1. Calculate the inter-arrival times
        # This is the time difference between consecutive packets.
        inter_arrival_times = [
            self.network_timestamps[i] - self.network_timestamps[i - 1]
            for i in range(1, len(self.network_timestamps))
        ]

        # 2. Calculate jitter as the standard deviation of the inter-arrival times
        # A higher standard deviation indicates greater variation and thus higher jitter.
        # We use numpy for a straightforward calculation.
        # The standard deviation is a direct measure of the spread of the data.
        jitter = np.std(inter_arrival_times)
        return jitter.item()

    def getMedianFrameSize(self) -> float:
        frame_sizes = defaultdict(int)
        for size, ts in zip(self.sizes, self.timestamps):
            frame_sizes[ts] += size  # accumulate total bytes for each frame

        median = statistics.median(sorted(list(frame_sizes.values())))
        median = min(median, 8000)
        median = max(1, median)
        return math.log(median)

    def getPixels(self) -> float:
        """
        Estimate the video resolution based on RTP packet sizes and timestamps.
        Returns a single best guess (snapped to common resolution).
        Assumes all packets belong to the same SSRC.
        """

        # --- Step 1: group packets by RTP timestamp (frame boundary) ---
        frame_sizes = defaultdict(int)
        for size, ts in zip(self.sizes, self.timestamps):
            frame_sizes[ts] += size  # accumulate total bytes for each frame

        if not frame_sizes:
            return -1

        frame_bytes = list(frame_sizes.values())
        if len(frame_bytes) < 3:
            return -1

        # --- Step 2: detect P-frames vs I-frames ---
        median_size = statistics.median(frame_bytes)
        p_frames = [b for b in frame_bytes if b <= 3 * median_size]

        median_p_bytes = statistics.median(p_frames) if p_frames else median_size

        # --- Step 3: convert to pixels using a typical bpp ---
        bpp = 0.08  # typical conference P-frame compression
        pixels = (median_p_bytes * 8) / bpp
        return pixels


def lossAndDisorder(sequence_numbers: list[int]) -> tuple[int, int]:
    received_16bit_seq_nums = set()

    last_received_16bit_seq_num = (
        None  # The raw 16-bit sequence number of the last packet
    )
    # processed (effectively the highest one encountered)
    highest_extended_seq_num: int = (
        -1
    )  # The highest *extended* sequence number seen so far.
    # Initialized to -1 to ensure the first packet sets it.
    rollover_count: int = (
        0  # Counts how many times the 16-bit sequence number has wrapped.
    )

    # Counters for the results
    total_detected_loss: int = 0
    total_detected_disorder: int = 0

    # A set to keep track of received 16-bit sequence numbers for duplicate detection.
    # This ensures that if a retransmission or true duplicate arrives, it doesn't
    # falsely increment disorder or total received.
    received_16bit_seq_nums: set = set()

    for current_16bit_seq in sequence_numbers:
        # --- Handle First Valid Packet in the Stream ---
        if last_received_16bit_seq_num is None:
            last_received_16bit_seq_num = current_16bit_seq
            highest_extended_seq_num = (
                current_16bit_seq  # ESN for the first packet is its raw seq num
            )
            received_16bit_seq_nums.add(current_16bit_seq)
            continue

        # --- Duplicate Packet Check ---
        # If this 16-bit sequence number has already been seen and processed.
        if current_16bit_seq in received_16bit_seq_nums:
            continue  # Ignore duplicates for loss/disorder calculation

        # --- Extended Sequence Number (ESN) Calculation ---
        # This logic correctly handles the 16-bit wrap-around (0 to 65535).
        # A jump backward of more than half the sequence space (32768)
        # typically indicates a wrap-around has occurred.
        if (
            current_16bit_seq < last_received_16bit_seq_num
            and (last_received_16bit_seq_num - current_16bit_seq) > 32768
        ):
            rollover_count += 1
        # No else-if for detecting huge forward jumps to reset rollover_count
        # because we always increment highest_extended_seq_num below.
        # A huge forward jump typically means loss, not a new rollover.

        current_extended_seq = (rollover_count * 65536) + current_16bit_seq

        # --- Disorder Detection ---
        # If the current packet's ESN is less than the highest ESN observed so far,
        # it means it arrived out of order.
        if current_extended_seq < highest_extended_seq_num:
            total_detected_disorder += 1
            # Do NOT update highest_extended_seq_num or last_received_16bit_seq_num here.
            # We are measuring the *reception* order relative to the highest ESN seen.
            # We still add it to received_16bit_seq_nums to prevent future duplicate counts.
            received_16bit_seq_nums.add(current_16bit_seq)

        # --- Loss Detection & Update Highest ESN ---
        # If the current packet's ESN is greater than the highest ESN observed so far,
        # then we have a new highest ESN. We also check for gaps.
        elif current_extended_seq > highest_extended_seq_num:
            # Calculate the number of lost packets in the gap
            gap = current_extended_seq - highest_extended_seq_num - 1
            if gap > 0:
                total_detected_loss += gap

            # Update the highest extended sequence number observed
            highest_extended_seq_num = current_extended_seq
            # Update the last received 16-bit sequence number for wrap-around detection in next iteration
            last_received_16bit_seq_num = current_16bit_seq
            received_16bit_seq_nums.add(
                current_16bit_seq
            )  # Mark this 16-bit sequence as received

        # If current_extended_seq == highest_extended_seq_num, it's a perfectly in-order
        # packet that arrived as the highest one seen so far. Nothing to do for loss/disorder here.
        # It's already been added to received_16bit_seq_nums when its ESN was compared.

    return total_detected_loss, total_detected_disorder
