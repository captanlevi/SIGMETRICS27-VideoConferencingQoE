from ..core import PacketInfo
from ..utils import convertUNIXToDT, addBufferToTime, getDatetimeFromTime
from ..connectionOps import getPacketsInInterval

import datetime
from typing import List, Iterator, Dict, Union

IntervalResult = Dict[str, Union[List["PacketInfo"], datetime.time]]


def packetStreamIterator(
    packet_stream: list[PacketInfo],
    interval_length_in_seconds: float,
    start_time: datetime.time | None = None,
    end_time: datetime.time | None = None,
    error_margin_in_seconds=5,
    buffer_in_seconds=0.1,  # max how far off is the first packet from the interval start, and same for end packet in the interval.
    min_packets_per_second: int = 10,
    widen_interval_in_second: float = 0,  # in case we want to get packets from a wider intervals, useful in mitigating the latency effect
) -> Iterator[IntervalResult]:
    """
    This function iterates over the connection and gets validated intervals of packets
    Returns the valid intervals and packetinfo found within the interval
    """

    if not packet_stream:
        return iter(())
    # If start time and end time are not given, then use the full range
    if start_time is None:
        start_time = convertUNIXToDT(packet_stream[0].timestamp).time()
    if end_time is None:
        end_time = convertUNIXToDT(packet_stream[-1].timestamp).time()

    start_timestamp = getDatetimeFromTime(time=start_time)
    end_timestamp = getDatetimeFromTime(time=end_time)
    min_packets = int(min_packets_per_second * interval_length_in_seconds)
    buffer = datetime.timedelta(seconds=buffer_in_seconds)

    # only collect while the connection is active
    start_timestamp = max(
        start_timestamp,
        getDatetimeFromTime(time=convertUNIXToDT(packet_stream[0].timestamp).time()),
    )
    end_timestamp = min(
        end_timestamp,
        getDatetimeFromTime(time=convertUNIXToDT(packet_stream[-1].timestamp).time()),
    )

    curr_start_timestamp = start_timestamp
    while (
        curr_start_timestamp + datetime.timedelta(seconds=interval_length_in_seconds)
        < end_timestamp
    ):

        curr_start_time = curr_start_timestamp.time()
        curr_end_timestamp = curr_start_timestamp + datetime.timedelta(
            seconds=interval_length_in_seconds
        )
        curr_end_time = curr_end_timestamp.time()

        if (
            curr_start_time.second >= (60 - error_margin_in_seconds)
            or curr_end_time.second <= error_margin_in_seconds
        ):
            curr_start_timestamp = curr_end_timestamp
            continue

        packets_in_interval = getPacketsInInterval(
            packet_stream=packet_stream,
            start_time=addBufferToTime(
                time=curr_start_time, buffer_in_seconds=-widen_interval_in_second
            ),
            end_time=addBufferToTime(
                time=curr_end_time, buffer_in_seconds=widen_interval_in_second
            ),
        )
        if len(packets_in_interval) < min_packets:
            curr_start_timestamp = curr_end_timestamp
            continue

        # checking for packet interval consistency
        packet_interval_start_time = convertUNIXToDT(
            packets_in_interval[0].timestamp
        ).time()
        packet_interval_end_time = convertUNIXToDT(
            packets_in_interval[-1].timestamp
        ).time()

        packet_interval_start_timestamp = getDatetimeFromTime(
            time=packet_interval_start_time
        )
        packet_interval_end_timestamp = getDatetimeFromTime(
            time=packet_interval_end_time
        )

        if (abs(packet_interval_start_timestamp - curr_start_timestamp) > buffer) or (
            abs(curr_end_timestamp - packet_interval_end_timestamp) > buffer
        ):
            # in case the packet starttime is too off from the curr_start_timestamp, or the same with end timestamp
            curr_start_timestamp = curr_end_timestamp
            continue

        yield dict(
            packets_in_interval=packets_in_interval,
            start_time=curr_start_time,
            end_time=curr_end_time,
        )

        curr_start_timestamp = curr_end_timestamp
