from enum import Enum


class PacketType(Enum):
    TLS = 0
    DTLS = 1
    RTP = 2
    RTCP = 3
    STUN = 4
    TURN = 5
    QUIC = 6

    TCP = 7
    UDP = 8
    UNKNOWN = 9


class TransPortType(Enum):
    TCP = 0
    UDP = 1
    UNKNOWN = 2


class EventType(Enum):
    VIDEO = 0
    AUDIO = 1
    AUDIO_SILENT = 2
    AUDIO_SPEAKING = 3


class ConnectionType(Enum):
    Video = 0
    Audio = 1
    AUDIO_VIDEO = 2
    NONE = 3
