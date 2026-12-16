import pandas as pd
import datetime
from typing import List
from ..dataModels import EventType


class Event:
    def __init__(self, event_type: EventType, start_time, end_time):
        self.event_type = event_type
        self.start_time = start_time
        self.end_time = end_time

    def __repr__(self):
        return f"Event(event_type={self.event_type.name}, start_time={self.start_time}, end_time={self.end_time})"


def validateAndgetDf(path: str) -> pd.DataFrame | None:
    """
    Returns None of validation fails, else returns Dataframe
    """

    # for user air check this
    df: pd.DataFrame | None = None
    if path.endswith(".xlsm"):
        df = pd.read_excel(path, engine="openpyxl", sheet_name="Sheet1")
    elif path.endswith(".xlsx"):
        df = pd.read_excel(path, sheet_name="Sheet1")
    elif path.endswith(".csv"):
        df = pd.read_csv(path)
    else:
        print("Unsupported file format. Please provide a .xlsx, .xlsm or .csv file.")
        return None

    if df is None:
        print("failed to read the file")
        return

    # checking for required columns
    required_columns = ["Timestamp", "Event", "Activity"]
    for col in required_columns:
        if col not in df.columns:
            print(f"Missing required column: {col}")
            return None
    drop_columns = []

    for col in df.columns:
        if col not in required_columns:
            drop_columns.append(col)

    df.drop(columns=drop_columns, inplace=True)
    # removing NaN rows
    df = df.dropna(axis="index")

    df.Timestamp = pd.to_datetime(
        df.Timestamp, format="%H:%M:%S"
    ).dt.time  # Convert to time only

    # lowercasing
    df["Event"] = df["Event"].apply(lambda x: x.lower().strip())
    df["Activity"] = df["Activity"].apply(lambda x: x.lower().strip())

    # converting start to on and end to off
    df["Activity"] = df["Activity"].replace(
        {"start": "on", "end": "off", "speak": "speaking", "slient": "silent"}
    )
    # checking for correct data in the Event column

    valid_events = ["video", "audio"]
    if not all(event in valid_events for event in df["Event"]):
        print("Invalid event type found. Valid events are: video, audio")
        return None

    # checking for correct data in Activity column
    video_valid_activities = ["on", "off"]
    audio_valid_activities = ["on", "off", "speaking", "silent"]

    video_df = df[df["Event"] == "video"]
    audio_df = df[df["Event"] == "audio"]
    if not all(activity in video_valid_activities for activity in video_df["Activity"]):
        print("Invalid activity for video event. Valid activities are: on, off")
        return None
    if not all(activity in audio_valid_activities for activity in audio_df["Activity"]):
        print(
            "Invalid activity for audio event. Valid activities are: on, off, speaking, silent"
        )
        return None

    for i in range(len(df)):
        row = df.iloc[i]
        if isinstance(row.Timestamp, datetime.time) == False:
            print("Data entered in the wrong format should be HH:MM or HH:MM:SS")
            return None

    # now checking for non decreasing order
    for i in range(1, len(df)):
        if df.iloc[i].Timestamp > df.iloc[i - 1].Timestamp == False:
            print("Data not in non decreasing order")
            return None

    # now testing for events
    video_state = "off"
    audio_state = "off"
    audio_speaking = False

    for i in range(len(df)):
        row = df.iloc[i]
        if row.Event == "video":
            if row.Activity == "on":
                if video_state == "on":
                    print("Video already on")
                    return None
                video_state = "on"
            elif row.Activity == "off":
                if video_state == "off":
                    print("Video already off")
                    return None
                video_state = "off"
            else:
                print("Invalid activity for video event")
                return None
        elif row.Event == "audio":
            if row.Activity == "on":
                if audio_state == "on":
                    print(f"Audio already on at row {i}")
                    continue
                    # return None
                audio_state = "on"
                audio_speaking = False  # Assume audio is silent when turned on
            elif row.Activity == "off":
                if audio_state == "off":
                    print("Audio already off")
                    return None
                audio_state = "off"
            elif row.Activity == "speaking":
                if audio_state != "on":
                    print("Audio must be on to speak")
                    return None
                if audio_speaking:
                    print("Audio already speaking")
                    return None
                audio_speaking = True
            elif row.Activity == "silent":
                if audio_state != "on":
                    print("Audio must be on to be silent")
                    return None
                if not audio_speaking:
                    print("Audio not speaking, so can't apply silent state")
                    return None
                audio_speaking = False
            else:
                print("Invalid activity for audio event")
                return None

    # Now checking if either Video or Audio is on, then we add another row to off it

    if video_state == "on" or audio_state == "on":
        last_time = df.iloc[-1]["Timestamp"]
        last_timestamp = datetime.datetime.combine(
            datetime.datetime.today(), time=last_time
        )
        next_timestamp = last_timestamp + datetime.timedelta(
            seconds=5
        )  # Assuming a 2 second gap for the next event
        next_time = next_timestamp.time()

        if video_state == "on":
            new_row = {"Timestamp": next_time, "Event": "video", "Activity": "off"}
            df.loc[len(df)] = pd.Series(new_row)
            video_state = "off"
        if audio_state == "on":
            new_row = {"Timestamp": next_time, "Event": "audio", "Activity": "off"}
            df.loc[len(df)] = pd.Series(new_row)
            audio_state = "off"

    assert (
        video_state == "off" and audio_state == "off"
    ), f"Both video and audio must be off in the end to get correct events, found video_state = {video_state}, audio_state = {audio_state}"

    return df


def getEventsFromDf(df: pd.DataFrame) -> List[Event]:
    video_df = df[df["Event"] == "video"]
    audio_df = df[df["Event"] == "audio"]

    video_events, audio_events = [], []

    video_spans = []

    temp_start = None
    for i in range(len(video_df)):
        row = video_df.iloc[i]
        activity = row["Activity"]
        if activity == "on":
            temp_start = row["Timestamp"]
        elif activity == "off":
            assert (
                temp_start is not None
            ), "off without on, validation code should have handled this"
            video_spans.append((temp_start, row["Timestamp"]))
            temp_start = None

    for start, end in video_spans:
        video_events.append(
            Event(event_type=EventType.VIDEO, start_time=start, end_time=end)
        )

    # Now handle audio events
    speaking_spans = []
    silent_spans = []
    audio_spans = []
    temp_start = None
    temp_start_speaking = None
    temp_start_silent = None
    for i in range(len(audio_df)):
        row = audio_df.iloc[i]
        activity = row["Activity"]
        if activity == "on":
            # On start of audio, we assume it is silent
            temp_start_silent = row["Timestamp"]
            temp_start = row["Timestamp"]
        elif activity == "speaking":
            assert (
                temp_start_silent is not None
            ), "speaking without silent, validation code should have handled this"
            silent_spans.append((temp_start_silent, row["Timestamp"]))
            temp_start_silent = None
            temp_start_speaking = row["Timestamp"]
        elif activity == "silent":
            assert (
                temp_start_speaking is not None
            ), "silent without speaking, validation code should have handled this"
            speaking_spans.append((temp_start_speaking, row["Timestamp"]))
            temp_start_speaking = None
            temp_start_silent = row["Timestamp"]
        elif activity == "off":
            # what ever is on we turn it off
            if temp_start_speaking is not None:
                speaking_spans.append((temp_start_speaking, row["Timestamp"]))
                temp_start_speaking = None
            if temp_start_silent is not None:
                silent_spans.append((temp_start_silent, row["Timestamp"]))
                temp_start_silent = None

            assert (
                temp_start is not None
            ), "off without on, validation code should have handled this"
            audio_spans.append((temp_start, row["Timestamp"]))
            temp_start = None

        assert (
            temp_start_speaking is None or temp_start_silent is None
        ), "Both speaking and silent are on at the same time, validation code should have handled this"

    for start, end in speaking_spans:
        audio_events.append(
            Event(event_type=EventType.AUDIO_SPEAKING, start_time=start, end_time=end)
        )
    for start, end in silent_spans:
        audio_events.append(
            Event(event_type=EventType.AUDIO_SILENT, start_time=start, end_time=end)
        )
    for start, end in audio_spans:
        audio_events.append(
            Event(event_type=EventType.AUDIO, start_time=start, end_time=end)
        )

    return video_events + audio_events
