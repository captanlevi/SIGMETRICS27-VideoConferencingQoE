from ..core import PacketInfo, Connection
from ..dataModels import EventType
from ..QoE.intervals import packetStreamIterator
from ..QoE.labels import QoSLabel
from ..QoE.utils import MIN_SSRC_PACKETS

from .users import RTPUser
from .userOps import enumerateIntervalEvents
from .mediaValidation import validateIntervalPacketsAndGetLabels
from .utils import getEventsToAddOnConnectionType
from .csrcMapping import getCSRCMAppingForConnection

from typing import cast, List
import datetime


def get_packets_events_labels_recv_conn(
    users: list[RTPUser],
    recv_user_id,
    connection_id: int,
    interval_length_in_seconds,
    error_margin_in_seconds=7,
    buffer_in_seconds=0.1,
    min_packets_per_second=10,
    min_ssrc_packets=MIN_SSRC_PACKETS,
):
    recv_user: RTPUser = users[recv_user_id]
    send_users: list[RTPUser] = users[:recv_user_id] + users[recv_user_id + 1 :]
    connection: Connection = recv_user.connections[connection_id]

    send_users_ssrc_mapping = RTPUser.getSSRCMapping(
        users=send_users, direction=0
    )  # send
    recv_user_ssrc_mapping = RTPUser.getSSRCMapping(
        users=[recv_user], direction=1
    )  # recv

    recv_user_csrc_mapping = getCSRCMAppingForConnection(
        recv_user=recv_user,
        connection_id=connection_id,
        send_users=send_users,
        interval_in_seconds=interval_length_in_seconds,
    )
    events_to_add = getEventsToAddOnConnectionType(
        connection_type=recv_user.connection_types[connection_id]
    )

    packet_intervals: List[List[PacketInfo]] = []
    event_intervals: List[List[tuple[EventType, str]]] = []
    qos_labels_intervals: List[List[QoSLabel]] = []

    for interval_dict in packetStreamIterator(
        packet_stream=connection.getPacketsOfDirection(direction=1),
        start_time=recv_user.user_start_time,
        end_time=recv_user.user_end_time,
        buffer_in_seconds=buffer_in_seconds,
        error_margin_in_seconds=error_margin_in_seconds,
        min_packets_per_second=min_packets_per_second,
        interval_length_in_seconds=interval_length_in_seconds,
    ):
        packets_in_interval = cast(
            List[PacketInfo], interval_dict["packets_in_interval"]
        )
        start_time, end_time = (
            cast(datetime.time, interval_dict["start_time"]),
            cast(datetime.time, interval_dict["end_time"]),
        )
        events_in_interval = enumerateIntervalEvents(
            start_time=start_time, end_time=end_time, users=send_users
        )

        events_in_interval = list(
            filter(lambda x: x[0] in events_to_add, events_in_interval)
        )

        # grouping packets by recieved ssrcs
        qos_labels = validateIntervalPacketsAndGetLabels(
            packets=packets_in_interval,
            events=events_in_interval,
            send_users_ssrc_mapping=send_users_ssrc_mapping,
            recv_user_ssrc_mapping=recv_user_ssrc_mapping,
            min_ssrc_packets=min_ssrc_packets,
            csrc_mapping=recv_user_csrc_mapping,
            interval_in_seconds=interval_length_in_seconds,
        )

        packet_intervals.append(packets_in_interval)
        event_intervals.append(events_in_interval)
        qos_labels_intervals.append(qos_labels)

    return packet_intervals, event_intervals, qos_labels_intervals
