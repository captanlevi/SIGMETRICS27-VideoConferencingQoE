from typing import List
from .dataModels import PacketType, TransPortType


class PacketInfo:
    def __init__(
        self,
        length,
        timestamp,
        direction,
        packet_type: PacketType,
        rtp_header=None,
        udp_payload=None,
    ):
        if packet_type != PacketType.RTP:
            assert rtp_header == None, "RTP Header should be None for non-RTP packets"
        self.length = length
        self.timestamp = timestamp
        self.direction = direction
        self.__packet_type = packet_type
        self.rtp_header = rtp_header
        self.udp_payload = udp_payload

    def getPacketType(self):
        return self.__packet_type


class Connection:
    def __init__(
        self,
        src_ip,
        dst_ip,
        src_port,
        dst_port,
        transport_type: TransPortType,
        other_info=None,
    ):
        self.src_ip = src_ip
        self.dst_ip = dst_ip
        self.src_port = src_port
        self.dst_port = dst_port
        self.transport_type = transport_type
        self.connection_type: set[PacketType] = set()
        self.packet_stream: List[PacketInfo] = []
        self.other_info = other_info

    def addPacket(self, packet: PacketInfo):
        if packet.getPacketType() == PacketType.UNKNOWN:
            assert False, "Packet Type is Unknown"
        self.connection_type.add(packet.getPacketType())
        self.packet_stream.append(packet)

    def __len__(self):
        return len(self.packet_stream)

    def getPacketsOfDirection(self, direction: int) -> list[PacketInfo]:
        return [p for p in self.packet_stream if p.direction == direction]

    def getDuration(self):
        """
        Returns the duration of connection on seconds
        """
        if len(self.packet_stream) == 0:
            return 0

        return self.packet_stream[-1].timestamp - self.packet_stream[0].timestamp
