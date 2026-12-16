from .core import Connection, PacketInfo
from typing import List
from .dataModels import PacketType
from .utils import convertUNIXToDT

import datetime


def filterConnections(
    connections: List[Connection],
    connection_types: List[PacketType],
    min_packets: int | None = None,
    min_duration_in_seconds: float | None = None,
):
    """
    filter connections by connection types, the connection must have atleast one packet of the types in the connection_types
    :param connections: List of connections to filter
    :param connection_types: List of connection types to filter by
    :return: Filtered connections
    """

    def doesContainConnectionTypes(
        connection: Connection, connection_types: List[PacketType]
    ):
        for connection_type in connection_types:
            if connection_type not in connection.connection_type:
                return False
        return True

    f_connections = [
        connection
        for connection in connections
        if doesContainConnectionTypes(connection, connection_types)
    ]

    if min_packets is not None:
        f_connections = [
            connection for connection in f_connections if len(connection) >= min_packets
        ]
    if min_duration_in_seconds is not None:
        f_connections = [
            connection
            for connection in f_connections
            if connection.getDuration() >= min_duration_in_seconds
        ]
    return f_connections


def combineConnections(connections: List[Connection], enforce_transport=False):
    """
    Combine connections with the same src_ip, src_port, dst_ip, dst_port and transport_type in the end. The first connection's ip and port will be used
    :param connections: List of connections to combine
    :param enforce_transport: If True, enforce that all connections have the same transport_type
    :return: Combined connection sorted by timestamp
    """
    if len(connections) == 0:
        return None
    if len(connections) == 1:
        return connections[0]
    combined_connection = Connection(
        src_ip=connections[0].src_ip,
        src_port=connections[0].src_port,
        dst_ip=connections[0].dst_ip,
        dst_port=connections[0].dst_port,
        transport_type=connections[0].transport_type,
        other_info={
            "flow_id": "|".join(str(c.other_info["flow_id"]) for c in connections)
        },
    )
    for connection in connections:
        if len(connection) == 0:
            continue
        if enforce_transport:
            assert (
                connection.transport_type == combined_connection.transport_type
            ), f"{connection.transport_type}, {combined_connection.transport_type}, {len(connection)}"
        for packet in connection.packet_stream:
            combined_connection.addPacket(packet)
    # important to sort it in order of timestamp
    combined_connection.packet_stream = sorted(
        combined_connection.packet_stream, key=lambda x: x.timestamp
    )
    return combined_connection


def printConns(connections: List[Connection]):
    """
    Utility to print connections
    """
    for conn in connections:
        print(
            conn.src_ip,
            conn.src_port,
            conn.dst_ip,
            conn.dst_port,
            conn.getDuration(),
            conn.connection_type,
            len(conn),
        )


def getPacketsInInterval(
    packet_stream: list[PacketInfo], start_time: datetime.time, end_time: datetime.time
) -> list[PacketInfo]:
    """
    packet_stream is assumed to be sorted, by timestamp
    Also, ideally packet_stream should contain packets from the same direction.

    Returns packets from  just right of start_time to just right of end_time
    It then becomes the function user's responsibility to validate if there are enough packets in the interval.
    """

    def bSearch(time: datetime.time):
        start = 0
        end = len(packet_stream) - 1
        just_left_of_time, just_right_of_time = None, None
        while start <= end:
            mid = (start + end) // 2
            mid_time = convertUNIXToDT(packet_stream[mid].timestamp).time()
            if mid_time > time:
                just_right_of_time = mid
                end = mid - 1
            elif mid_time < time:
                just_left_of_time = mid
                start = mid + 1
            else:
                return mid, mid

        return just_left_of_time, just_right_of_time

    _, left = bSearch(time=start_time)
    right, _ = bSearch(time=end_time)

    if (left is None or right is None) or left >= right:
        return []

    return packet_stream[left : right + 1]
