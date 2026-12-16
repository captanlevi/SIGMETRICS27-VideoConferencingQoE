from ..core import PacketInfo
from .labels import QoSLabel
from ..connectionOps import normalizePacketStream


def getUnit(
    packet_stream: list[PacketInfo],
    labels: list[QoSLabel],
    session: str | None = None,
    provider: str | None = None,
) -> dict:
    unit = normalizePacketStream(packet_stream=packet_stream)
    label_dicts = []
    for label in labels:
        label_dicts.append(label.ser())

    unit["labels"] = label_dicts
    if session is not None:
        unit["session"] = session
    if provider is not None:
        unit["provider"] = provider
    return unit
