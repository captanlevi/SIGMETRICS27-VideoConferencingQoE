import datetime
from ..dataModels import EventType
from .users import BaseUser

from typing import Sequence


def enumerateIntervalEvents(
    start_time: datetime.time,
    end_time: datetime.time,
    users: Sequence[BaseUser],
    buffer_div=4,
) -> list[tuple[EventType, str]]:
    """
    This function enumerate the labeled events happening from the users in a given interval
    As we use a buffer, there could be some partial events happening as well. But this returns the least number of events
    So logically the interval should be much smaller than actual events duration

    returns a list of (event_type, user_code)


    WE SKIP OVER AUDIO EVENT SINCE IT IS covered in AUDIO_SILENT and AUDIO_SPEAKING
    """
    assert start_time < end_time
    start_timestamp = datetime.datetime.combine(
        datetime.datetime.today(), time=start_time
    )
    end_timestamp = datetime.datetime.combine(datetime.datetime.today(), time=end_time)
    buffer = datetime.timedelta(
        seconds=((end_timestamp - start_timestamp).seconds) / buffer_div
    )
    events_happening = []
    for user in users:
        for event in user.events:
            if event.event_type == EventType.AUDIO:
                # Since we need AUDIO_SPEAKING and AUDIO_SILENT
                continue
            event_start_timestamp = datetime.datetime.combine(
                datetime.datetime.today(), time=event.start_time
            )
            event_end_timestamp = datetime.datetime.combine(
                datetime.datetime.today(), time=event.end_time
            )

            if (
                event_start_timestamp > end_timestamp
                or event_end_timestamp < start_timestamp
            ):
                # Totally out of bounds
                continue
            if event_end_timestamp < end_timestamp - buffer:
                # event ending before the buffer period
                continue
            if event_start_timestamp > start_timestamp + buffer:
                # event starting after the buffer period
                continue

            # In this case the event has a lot of overlap with the start_time and end_time provided
            events_happening.append((event.event_type, user.user_code))

    return events_happening
