import csv
import datetime
import pytz
from typing import Dict


def convertUNIXToDT(timestamp: float, timezone="Australia/Sydney") -> datetime.datetime:
    australian_timezone = pytz.timezone(timezone)
    utc_dt = datetime.datetime.fromtimestamp(timestamp, tz=pytz.utc)
    return utc_dt.astimezone(australian_timezone)


def getDatetimeFromTime(time: datetime.time) -> datetime.datetime:
    return datetime.datetime.combine(datetime.datetime.today(), time=time)


def addBufferToTime(time: datetime.time, buffer_in_seconds: float) -> datetime.time:
    delta = datetime.timedelta(seconds=buffer_in_seconds)
    return (getDatetimeFromTime(time=time) + delta).time()


def getFiveTupleFromString(tuple_str: str):
    five_tuple = tuple_str.split("->")
    src = five_tuple[0].strip()
    dst = five_tuple[1].strip()
    src_port = src.split(":")[-1]
    dst_port = dst.split(":")[-1]
    src_ip = ":".join(src.split(":")[:-1])
    dst_ip = ":".join(dst.split(":")[:-1])
    return dict(src_ip=src_ip, dst_ip=dst_ip, src_port=src_port, dst_port=dst_port)


def getFiveTupleMap(flows_csv_path: str) -> Dict[str, Dict[str, str]]:
    """
    Reads a Flows.csv and maps FlowId -> five tuple.
    """
    five_tuple_mp = {}
    with open(flows_csv_path, newline="") as f:
        for row in csv.DictReader(f):
            five_tuple_mp[str(row["FlowId"])] = getFiveTupleFromString(
                tuple_str=row["FiveTuple"]
            )
    return five_tuple_mp
