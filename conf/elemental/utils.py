from ..dataModels import EventType, ConnectionType


def getEventsToAddOnConnectionType(connection_type: ConnectionType) -> list[EventType]:
    events_to_add = []

    if connection_type == ConnectionType.Video:
        events_to_add = [EventType.VIDEO]
    elif connection_type == ConnectionType.Audio:
        events_to_add = [
            EventType.AUDIO,
            EventType.AUDIO_SILENT,
            EventType.AUDIO_SPEAKING,
        ]
    elif connection_type == ConnectionType.AUDIO_VIDEO:
        events_to_add = [
            EventType.AUDIO,
            EventType.AUDIO_SILENT,
            EventType.AUDIO_SPEAKING,
            EventType.VIDEO,
        ]

    return events_to_add
