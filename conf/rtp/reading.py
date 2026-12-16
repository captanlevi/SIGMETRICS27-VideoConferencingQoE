from typing import List
from ..core import Connection, PacketType, TransPortType, PacketInfo
from ..connectionOps import filterConnections
from ..utils import getFiveTupleMap

import csv

"""
This module reads the per-packet CSV written by network_core's RTP decoding
(one row per packet of every conferencing flow)
"""

# A flow is used only if it carries STUN and is at least this large.
MIN_FLOW_PACKETS = 1000
MIN_FLOW_DURATION_IN_SECONDS = 5 * 60

# Server-side media ports (STUN/TURN 3478-3482, Zoom 8801-8804). The client is
# expected to be the source of a flow; see getConnectionsFromCSV.
SERVER_MEDIA_PORTS = [
    "3478",
    "3479",
    "3480",
    "3481",
    "3482",
    "8801",
    "8802",
    "8803",
    "8804",
]


def getPacketInfoFromDict(row: dict) -> PacketInfo:
    """
    Parsing the row of an packet.csv data
    """
    length = int(row["PacketLength"])
    timestamp = float(row["Timestamp"])  # unix seconds

    direction = int(row["Direction"])

    # build RTP header if present
    rtp_header = None
    if row["RTP"].lower() in ("1", "true", "yes"):
        rtp_header = {
            "version": int(row["RTPVersion"]),
            "marker": 1 if row["RTPMarker"] in ("1", "true", "yes") else 0,
            "payload_type": int(row["RTPPayloadType"]),
            "sequence_number": int(row["RTPSequenceNumber"]),
            "timestamp": int(row["RTPTimestamp"]),
            "ssrc": f"0x{int(row['RTPSSRC']):08x}",
            "csrc": (
                list(map(lambda x: f"0x{int(x):08x}", row["RTPCSRC"].split("|")))
                if "RTPCSRC" in row and row["RTPCSRC"] != ""
                else []
            ),
        }

    # choose packet type
    if row["RTP"].lower() in ("1", "true", "yes"):
        packet_type = PacketType.RTP
    elif row["STUN"].lower() in ("1", "true", "yes"):
        packet_type = PacketType.STUN
    elif row["DTLS"].lower() in ("1", "true", "yes"):
        packet_type = PacketType.DTLS
    else:
        packet_type = PacketType.UDP

    return PacketInfo(
        length=length,
        timestamp=timestamp,
        direction=direction,
        rtp_header=rtp_header,
        packet_type=packet_type,
    )


def getConnectionsFromCSV(
    csv_path: str, five_tuple_mp: dict | None = None
) -> List[Connection]:
    """
    Reads a Packets.csv into one Connection per FlowId, packets sorted by
    timestamp. The FlowId is kept in Connection.other_info["flow_id"].
    """
    conns: dict[str, Connection] = {}

    with open(csv_path, newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            flow_id: str = row["FlowId"]  # type: ignore
            if flow_id not in conns:
                five_tuple = (
                    {} if five_tuple_mp is None else five_tuple_mp[flow_id]
                )
                conns[flow_id] = Connection(
                    src_ip=five_tuple.get("src_ip"),
                    dst_ip=five_tuple.get("dst_ip"),
                    src_port=five_tuple.get("src_port"),
                    dst_port=five_tuple.get("dst_port"),
                    transport_type=TransPortType.UDP,
                    other_info={"flow_id": flow_id},
                )

            packet = getPacketInfoFromDict(row)
            conns[flow_id].addPacket(packet)

    # now sort each connection's packets by timestamp
    for _, conn in conns.items():
        conn.packet_stream.sort(key=lambda p: p.timestamp)

        # the extractor takes the sender of the first packet it sees as the flow
        # source. When that is the server (the capture started mid-flow), swap
        # the endpoints so that direction 1 always means "received by the client".
        if str(conn.src_port) in SERVER_MEDIA_PORTS:
            for p in conn.packet_stream:
                p.direction = 1 - p.direction

            conn.src_ip, conn.dst_ip = conn.dst_ip, conn.src_ip
            conn.src_port, conn.dst_port = conn.dst_port, conn.src_port

    return list(conns.values())


def getMediaConnections(flows_csv_path: str, packets_csv_path: str) -> List[Connection]:
    """
    The conferencing media flows of a capture: flows with STUN, at least
    MIN_FLOW_PACKETS packets and MIN_FLOW_DURATION_IN_SECONDS long.
    """
    connections = getConnectionsFromCSV(
        csv_path=packets_csv_path, five_tuple_mp=getFiveTupleMap(flows_csv_path)
    )
    return filterConnections(
        connections,
        [PacketType.STUN],
        min_packets=MIN_FLOW_PACKETS,
        min_duration_in_seconds=MIN_FLOW_DURATION_IN_SECONDS,
    )
