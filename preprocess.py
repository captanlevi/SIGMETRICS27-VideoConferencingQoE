#!/usr/bin/env python3
"""
Turn video-conferencing packet captures (Meet, Teams, Zoom) into training units.

    python preprocess.py INPUT OUTPUT [--interval 1] [--keep-intermediate]

INPUT is searched recursively for .pcap / .pcapng files. Every directory with
captures becomes one OUTPUT/<directory>.jsonl with one unit per line: the
packets a participant received in one interval and the labels of the media
channels in it. See docs/units.md for the format.

A directory in which at least two captures have an event log next to them
(<participant>.xlsx or .csv) is treated as a session and labelled with the
help of those logs; any other capture is labelled from its RTP headers alone.
"""
import argparse
import csv
import json
import logging
import sys
import tempfile
import traceback
from pathlib import Path
from typing import Iterator

from network_core import process_pcap

from conf.core import Connection
from conf.elemental.csrcMapping import getCSRCMAppingForConnection
from conf.elemental.dataExtraction import get_packets_events_labels_recv_conn
from conf.elemental.users import RTPUser
from conf.QoE.intervals import packetStreamIterator
from conf.QoE.IO import getUnit
from conf.QoE.utils import MIN_SSRC_PACKETS, getLabelsFromIntervalPackets
from conf.rtp.reading import getMediaConnections
from conf.rtp.ssrcOps import getSSRCs

PCAP_SUFFIXES = (".pcap", ".pcapng")
EVENT_LOG_SUFFIXES = (".xlsx", ".xlsm", ".csv")
FLOW_COLUMNS = ["FlowId", "FiveTuple", "StartTime", "EndTime", "FlowProv"]


# ---------------------------------------------------------------- captures


def parsePcap(pcap: Path, flows_csv: Path, packets_csv: Path):
    """
    Runs network_core's extractor with RTP decoding. Keeps its per-packet rows
    of conferencing flows as packets_csv and writes the five tuple and platform
    of those flows to flows_csv; its generic outputs are discarded.
    """
    flows_csv.unlink(missing_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        all_flows_csv = str(Path(tmp) / "flows.csv")
        process_pcap(
            str(pcap),
            all_flows_csv,
            str(Path(tmp) / "packets.csv"),
            rtp_packets_path=str(packets_csv),
        )
        with open(all_flows_csv, newline="") as f:
            all_flows = {row["FlowId"]: row for row in csv.DictReader(f)}

    providers_csv = Path(str(packets_csv) + ".flows.csv")
    with open(providers_csv, newline="") as f, open(flows_csv, "w", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=FLOW_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        for row in csv.DictReader(f):
            writer.writerow({**all_flows[row["FlowId"]], "FlowProv": row["FlowProv"]})
    providers_csv.unlink()


def getFlowProviders(flows_csv: Path) -> dict[str, str]:
    with open(flows_csv, newline="") as f:
        return {row["FlowId"]: row["FlowProv"] for row in csv.DictReader(f)}


def getEventLog(pcap: Path) -> Path | None:
    for suffix in EVENT_LOG_SUFFIXES:
        if pcap.with_suffix(suffix).exists():
            return pcap.with_suffix(suffix)
    return None


# ------------------------------------------------------------------- units


def makeUnit(packets, labels, session, participant, connection: Connection, providers):
    """
    One training unit: packet features of the interval (conf/QoE/IO.getUnit)
    and its labels, tagged with where it comes from.
    """
    unit = getUnit(packet_stream=packets, labels=labels, session=session)
    # audio flows of a participant may have been merged: "<id>|<id>"
    flow_id = str(connection.other_info["flow_id"])
    unit["participant"] = participant
    unit["flow_id"] = flow_id
    unit["provider"] = providers.get(flow_id.split("|")[0], "unk")
    return unit


def headerUnits(pcap: Path, work_dir: Path, session: str, interval: int) -> Iterator[dict]:
    """
    Units of a single capture. Media channels are found and labelled from the
    RTP headers of the packets it received.
    """
    flows_csv = work_dir / f"{pcap.stem}Flows.csv"
    packets_csv = work_dir / f"{pcap.stem}Packets.csv"
    parsePcap(pcap, flows_csv, packets_csv)
    providers = getFlowProviders(flows_csv)

    for connection in getMediaConnections(str(flows_csv), str(packets_csv)):
        packet_stream = connection.getPacketsOfDirection(direction=1)
        ssrc_mapping = getSSRCs(packet_stream)
        for interval_info in packetStreamIterator(
            packet_stream,
            interval_length_in_seconds=interval,
            error_margin_in_seconds=0,
        ):
            packets = interval_info["packets_in_interval"]
            labels = getLabelsFromIntervalPackets(
                packets=packets,
                recv_user_ssrc_mapping=ssrc_mapping,
                min_ssrc_packets=MIN_SSRC_PACKETS,
                interval_in_seconds=interval,
            )
            unit = makeUnit(packets, labels, session, pcap.stem, connection, providers)
            unit["label_source"] = "rtp_headers"
            yield unit


def writeSsrcMapping(users: list[RTPUser], interval: int, path: Path):
    """
    Every RTP SSRC / CSRC of the session, its media type and who sent it.
    """
    sent_mapping = RTPUser.getSSRCMapping(users=users, direction=0)

    with open(path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["participant", "kind", "id", "media_type", "sent_by"])
        for user_id, user in enumerate(users):
            for ssrc, info in RTPUser.getSSRCMapping(users=[user], direction=0).items():
                writer.writerow(
                    [user.user_code, "sent_ssrc", ssrc, info["media_type"], user.user_code]
                )
            for ssrc, info in RTPUser.getSSRCMapping(users=[user], direction=1).items():
                sent_by = sent_mapping[ssrc]["user_code"] if ssrc in sent_mapping else ""
                writer.writerow(
                    [user.user_code, "received_ssrc", ssrc, info["media_type"], sent_by]
                )

            send_users = users[:user_id] + users[user_id + 1 :]
            for connection_id in range(len(user.connections)):
                csrc_mapping = getCSRCMAppingForConnection(
                    recv_user=user,
                    connection_id=connection_id,
                    send_users=send_users,
                    interval_in_seconds=interval,
                )
                for csrc, info in csrc_mapping.items():
                    writer.writerow(
                        [user.user_code, "received_csrc", csrc, info["media_type"], info["user_code"]]
                    )


def sessionUnits(
    pcaps: list[Path], work_dir: Path, session: str, interval: int, keep: bool
) -> Iterator[dict]:
    """
    Units of a session. The participants' captures and event logs are combined:
    a received media channel is traced back to its sender (by SSRC or CSRC) and
    checked against what that participant logged.
    """
    users, providers = [], {}
    for pcap in pcaps:
        flows_csv = work_dir / f"{pcap.stem}Flows.csv"
        packets_csv = work_dir / f"{pcap.stem}Packets.csv"
        parsePcap(pcap, flows_csv, packets_csv)
        providers[pcap.stem] = getFlowProviders(flows_csv)
        users.append(
            RTPUser(
                user_code=pcap.stem,
                events_path=str(getEventLog(pcap)),
                flows_csv_path=str(flows_csv),
                packets_csv_path=str(packets_csv),
            )
        )

    if keep:
        writeSsrcMapping(users, interval, work_dir / "SsrcMapping.csv")

    for user_id, user in enumerate(users):
        for connection_id, connection in enumerate(user.connections):
            packets, events, qos_labels = get_packets_events_labels_recv_conn(
                users=users,
                recv_user_id=user_id,
                connection_id=connection_id,
                interval_length_in_seconds=interval,
            )
            for interval_packets, interval_events, labels in zip(packets, events, qos_labels):
                unit = makeUnit(
                    interval_packets, labels, session, user.user_code, connection,
                    providers[user.user_code],
                )
                unit["label_source"] = "event_logs"
                unit["events"] = [
                    [event_type.name, user_code] for event_type, user_code in interval_events
                ]
                yield unit


# -------------------------------------------------------------------- main


def processDirectory(
    directory: Path, pcaps: list[Path], session: str, units_path: Path,
    work_dir: Path, interval: int, keep: bool,
) -> int:
    logged = [pcap for pcap in pcaps if getEventLog(pcap) is not None]
    num_units = 0

    # mismatches between event logs and traffic, one JSON object per line
    handler = logging.FileHandler(work_dir / "validation_log.jsonl", mode="w")
    handler.setFormatter(logging.Formatter("%(message)s"))
    logging.getLogger("conf").addHandler(handler)
    try:
        with open(units_path, "w") as f:
            if len(logged) >= 2:
                if len(logged) < len(pcaps):
                    print(f"  {len(pcaps) - len(logged)} capture(s) without an event log skipped")
                units = sessionUnits(logged, work_dir, session, interval, keep)
            else:
                units = (
                    unit
                    for pcap in pcaps
                    for unit in headerUnits(pcap, work_dir, session, interval)
                )
            for unit in units:
                f.write(json.dumps(unit) + "\n")
                num_units += 1
    finally:
        logging.getLogger("conf").removeHandler(handler)
        handler.close()
    return num_units


def main():
    arg_parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0].strip())
    arg_parser.add_argument("input", type=Path, help="directory with captures or sessions (searched recursively)")
    arg_parser.add_argument("output", type=Path, help="directory for the .jsonl files")
    arg_parser.add_argument("--interval", type=int, default=1, help="length of a unit in seconds (default: 1)")
    arg_parser.add_argument(
        "--keep-intermediate",
        action="store_true",
        help="also keep the per-packet CSVs, the SSRC mapping and the validation log (docs/intermediate.md)",
    )
    args = arg_parser.parse_args()

    if not args.input.is_dir():
        sys.exit(f"{args.input} is not a directory")
    if args.interval <= 0:
        sys.exit("--interval must be positive")

    directories: dict[Path, list[Path]] = {}
    for pcap in sorted(p for p in args.input.rglob("*") if p.suffix in PCAP_SUFFIXES):
        directories.setdefault(pcap.parent, []).append(pcap)
    if not directories:
        sys.exit(f"No .pcap or .pcapng files found under {args.input}")

    logging.getLogger("conf").propagate = False
    failed = []
    for directory, pcaps in directories.items():
        relative = directory.relative_to(args.input)
        session = str(relative) if relative.parts else args.input.resolve().name
        units_path = args.output / f"{session}.jsonl"
        units_path.parent.mkdir(parents=True, exist_ok=True)
        print(f"{directory} ({len(pcaps)} capture(s))")

        with tempfile.TemporaryDirectory() as tmp:
            work_dir = args.output / session if args.keep_intermediate else Path(tmp)
            work_dir.mkdir(parents=True, exist_ok=True)
            try:
                num_units = processDirectory(
                    directory, pcaps, session, units_path, work_dir,
                    args.interval, args.keep_intermediate,
                )
            except Exception:
                traceback.print_exc()
                units_path.unlink(missing_ok=True)
                failed.append(directory)
                print("  FAILED, see the error above")
                continue
        print(f"  {num_units} units -> {units_path}")

    if failed:
        sys.exit(f"{len(failed)} of {len(directories)} directories failed")


if __name__ == "__main__":
    main()
