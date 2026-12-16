import datetime
from collections import defaultdict
from ..dataModels import EventType


from ..core import PacketInfo
from ..rtp.ssrcOps import groupPacketsBySSRC
from ..QoE.intervals import packetStreamIterator
from .utils import getEventsToAddOnConnectionType
from .users import RTPUser
from .userOps import enumerateIntervalEvents
from typing import List, cast


def build_csrc_user_media_mapping(csrc_event_user_counts):
    mapping = {}

    for csrc, event_user_dict in csrc_event_user_counts.items():
        eventtype_user_counts = defaultdict(lambda: defaultdict(int))

        # Organize counts by event_type → user
        for (event_type, user), count in event_user_dict.items():
            eventtype_user_counts[event_type][user] += count

        # Choose the most dominant (event_type, user) combo
        best_event, best_user, max_count = None, None, 0
        for event_type, user_counts in eventtype_user_counts.items():
            for user, count in user_counts.items():
                if count > max_count:
                    best_event, best_user, max_count = event_type, user, count

        if best_event is None:
            continue  # skip if no counts

        # Map EventType to a readable string
        if (
            best_event == EventType.AUDIO_SPEAKING
            or best_event == EventType.AUDIO_SILENT
        ):
            media = "audio"
        elif best_event == EventType.VIDEO:
            media = "video/screen"
        else:
            media = "unknown"

        mapping[csrc] = {"user_code": best_user, "media_type": media}

    return mapping


def getCSRCMAppingForConnection(
    recv_user: RTPUser,
    connection_id: int,
    send_users: list[RTPUser],
    interval_in_seconds: float,
):

    connection = recv_user.connections[connection_id]
    connection_type = recv_user.connection_types[connection_id]
    events_to_add = getEventsToAddOnConnectionType(connection_type=connection_type)
    packet_stream = connection.getPacketsOfDirection(
        direction=1
    )  # get the recieved packets

    recv_ssrc_mapping = RTPUser.getSSRCMapping(users=[recv_user], direction=1)

    csrc_mapping = defaultdict(lambda: defaultdict(int))
    # This maps csrc to dicts of ((event_type,user) : count)

    for interval_dict in packetStreamIterator(
        packet_stream=packet_stream,
        start_time=recv_user.user_start_time,
        end_time=recv_user.user_end_time,
        interval_length_in_seconds=interval_in_seconds,
    ):
        packets_in_interval: List[PacketInfo] = cast(
            List[PacketInfo], interval_dict["packets_in_interval"]
        )
        packets_in_interval = [
            p
            for p in packets_in_interval
            if p.rtp_header is not None
            and p.rtp_header["ssrc"] in recv_ssrc_mapping
            and len(p.rtp_header["csrc"]) > 0
        ]
        # now we only have rtp packets with csrcs present and ssrcs recognized by the recv_ssrc_mapping
        start_time, end_time = cast(datetime.time, interval_dict["start_time"]), cast(
            datetime.time, interval_dict["end_time"]
        )
        events_in_interval = enumerateIntervalEvents(
            start_time=start_time, end_time=end_time, users=send_users
        )
        events_in_interval = list(
            filter(lambda x: x[0] in events_to_add, events_in_interval)
        )

        # Now we calculate the csrc to user-type mapping

        ssrc_to_packets = groupPacketsBySSRC(stream=packets_in_interval)

        for ssrc, packets in ssrc_to_packets.items():

            media_type = recv_ssrc_mapping[ssrc]["media_type"]
            if media_type == "video/screen":
                events = [
                    event
                    for event in events_in_interval
                    if event[0] in [EventType.VIDEO]
                ]
            elif media_type == "audio":
                events = [
                    event
                    for event in events_in_interval
                    if event[0]
                    in [
                        EventType.AUDIO,
                        EventType.AUDIO_SILENT,
                        EventType.AUDIO_SPEAKING,
                    ]
                ]
            else:
                continue

            for p in packets:
                if p.rtp_header is None:
                    continue

                csrcs = p.rtp_header["csrc"]

                for csrc in csrcs:

                    for event in events:
                        if event[0] == EventType.AUDIO_SILENT:
                            # Dont care about silent audio events, since it is less likely to emit the csrc
                            continue
                        csrc_mapping[csrc][(event[0], event[1])] += 1

    return build_csrc_user_media_mapping(csrc_mapping)
