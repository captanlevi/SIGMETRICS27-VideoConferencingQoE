#!/usr/bin/env python3
"""
Ground-truth labels for one conferencing session, from the participants' event logs.

SESSION_DIR holds, for every participant, a capture <participant>.pcap(ng) and
an event log <participant>.csv (or .xlsx/.xlsm) with the columns Timestamp,
Event, Activity. The captures are preprocessed as in preprocess.py and this
writes, into OUTPUT:

    SsrcMapping.csv              every RTP SSRC / CSRC seen in the session, its
                                 media type and the participant who sent it
    <participant>GroundTruth.csv one row per media channel (RTP SSRC) received
                                 by the participant per interval: quality
                                 metrics, senders and their logged activity
    validation_log.jsonl         intervals where event logs and traffic disagree

Usage:
    python groundtruth.py SESSION_DIR OUTPUT [--interval 1]

See README.md for the column definitions.
"""
import argparse
import csv
import logging
import sys
from pathlib import Path

from conf.elemental.csrcMapping import getCSRCMAppingForConnection
from conf.elemental.dataExtraction import get_packets_events_labels_recv_conn
from conf.elemental.users import RTPUser
from preprocess import LABEL_COLUMNS, parsePcap

EVENT_LOG_SUFFIXES = (".csv", ".xlsx", ".xlsm")

MAPPING_HEADER = ["participant", "kind", "id", "media_type", "sent_by"]
HEADER = (
    ["flow_id", "interval_start", "interval_packets", "ssrc"]
    + LABEL_COLUMNS
    + ["is_speech", "send_users", "events"]
)


def loadUsers(session_dir: Path, output_dir: Path) -> list[RTPUser]:
    users = []
    pcaps = sorted(
        p for p in session_dir.iterdir() if p.suffix in (".pcap", ".pcapng")
    )
    for pcap in pcaps:
        event_logs = [
            pcap.with_suffix(suffix)
            for suffix in EVENT_LOG_SUFFIXES
            if pcap.with_suffix(suffix).exists()
        ]
        if not event_logs:
            print(f"{pcap.name}: no event log next to it, participant skipped")
            continue

        print(f"{pcap}")
        flows_csv = output_dir / f"{pcap.stem}Flows.csv"
        packets_csv = output_dir / f"{pcap.stem}Packets.csv"
        parsePcap(pcap, flows_csv, packets_csv)
        users.append(
            RTPUser(
                user_code=pcap.stem,
                events_path=str(event_logs[0]),
                flows_csv_path=str(flows_csv),
                packets_csv_path=str(packets_csv),
            )
        )
    return users


def writeSsrcMapping(users: list[RTPUser], interval_in_seconds: int, path: Path):
    sent_mapping = RTPUser.getSSRCMapping(users=users, direction=0)

    with open(path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(MAPPING_HEADER)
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
                    interval_in_seconds=interval_in_seconds,
                )
                for csrc, info in csrc_mapping.items():
                    writer.writerow(
                        [
                            user.user_code,
                            "received_csrc",
                            csrc,
                            info["media_type"],
                            info["user_code"],
                        ]
                    )


def writeGroundTruth(
    users: list[RTPUser], user_id: int, interval_in_seconds: int, path: Path
) -> int:
    user = users[user_id]
    num_rows = 0
    with open(path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(HEADER)
        for connection_id, connection in enumerate(user.connections):
            packets, events, qos_labels = get_packets_events_labels_recv_conn(
                users=users,
                recv_user_id=user_id,
                connection_id=connection_id,
                interval_length_in_seconds=interval_in_seconds,
            )
            for interval_packets, interval_events, labels in zip(
                packets, events, qos_labels
            ):
                events_str = "|".join(
                    f"{event_type.name}:{user_code}"
                    for event_type, user_code in interval_events
                )
                for label in labels:
                    writer.writerow(
                        [
                            connection.other_info["flow_id"],
                            interval_packets[0].timestamp,
                            len(interval_packets),
                            label.ssrc,
                        ]
                        + [getattr(label, column) for column in LABEL_COLUMNS]
                        + [label.is_speech, "|".join(label.send_users), events_str]
                    )
                    num_rows += 1
    return num_rows


def main():
    arg_parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0].strip())
    arg_parser.add_argument("session_dir", type=Path, help="directory with the session's captures and event logs")
    arg_parser.add_argument("output", type=Path, help="directory for the CSVs")
    arg_parser.add_argument("--interval", type=int, default=1, help="label interval in seconds (default: 1)")
    args = arg_parser.parse_args()

    if not args.session_dir.is_dir():
        sys.exit(f"{args.session_dir} is not a directory")
    if args.interval <= 0:
        sys.exit("--interval must be positive")

    args.output.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.WARNING,
        format="%(message)s",  # one JSON object per line
        filename=args.output / "validation_log.jsonl",
        filemode="w",
    )

    users = loadUsers(args.session_dir, args.output)
    if len(users) < 2:
        sys.exit("A session needs at least two participants with a capture and an event log")

    mapping_csv = args.output / "SsrcMapping.csv"
    writeSsrcMapping(users, args.interval, mapping_csv)
    print(f"SSRC mapping -> {mapping_csv}")

    for user_id, user in enumerate(users):
        ground_truth_csv = args.output / f"{user.user_code}GroundTruth.csv"
        num_rows = writeGroundTruth(users, user_id, args.interval, ground_truth_csv)
        print(f"  {user.user_code}: {num_rows} label rows -> {ground_truth_csv}")


if __name__ == "__main__":
    main()
