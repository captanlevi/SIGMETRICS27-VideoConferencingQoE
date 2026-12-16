#!/usr/bin/env python3
"""
Preprocess video-conferencing packet captures (Meet, Teams, Zoom).

For every .pcap / .pcapng under INPUT this writes, into OUTPUT:

    <name>Flows.csv    one row per conferencing flow       (network_core)
    <name>Packets.csv  one row per packet of those flows   (network_core)
    <name>Labels.csv   one row per media channel (RTP SSRC) per interval,
                       with its media type and quality metrics (conf)

Usage:
    python preprocess.py INPUT OUTPUT [--interval 10] [--direction 1]

See README.md for the column definitions.
"""
import argparse
import csv
import sys
import tempfile
from pathlib import Path

from network_core import process_pcap

from conf.core import Connection
from conf.QoE.intervals import packetStreamIterator
from conf.QoE.utils import MIN_SSRC_PACKETS, getLabelsFromIntervalPackets
from conf.rtp.reading import getMediaConnections
from conf.rtp.ssrcOps import getSSRCs

FLOW_COLUMNS = ["FlowId", "FiveTuple", "StartTime", "EndTime", "FlowProv"]
LABEL_COLUMNS = [
    "media_type",
    "fr",
    "bitrate",
    "pps",
    "fraction_packets",
    "loss_count",
    "disorder_count",
    "media_coverage_ratio",
    "jitter",
    "ts_diff_top",
    "average_frame_size",
    "median_frame_size",
    "pixels",
    "ppf",
]
HEADER = ["flow_id", "interval_start", "interval_packets", "ssrc"] + LABEL_COLUMNS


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


def labelConnection(conn: Connection, interval_in_seconds: int, direction: int):
    packet_stream = conn.getPacketsOfDirection(direction=direction)
    ssrc_mapping = getSSRCs(packet_stream)

    for interval_info in packetStreamIterator(
        packet_stream,
        interval_length_in_seconds=interval_in_seconds,
        error_margin_in_seconds=0,
    ):
        packets_in_interval = interval_info["packets_in_interval"]
        labels = getLabelsFromIntervalPackets(
            packets=packets_in_interval,
            recv_user_ssrc_mapping=ssrc_mapping,
            min_ssrc_packets=MIN_SSRC_PACKETS,
            interval_in_seconds=interval_in_seconds,
        )
        for label in labels:
            yield [
                conn.other_info["flow_id"],
                packets_in_interval[0].timestamp,
                len(packets_in_interval),
                label.ssrc,
            ] + [getattr(label, column) for column in LABEL_COLUMNS]


def labelCapture(
    flows_csv: Path,
    packets_csv: Path,
    labels_csv: Path,
    interval_in_seconds: int,
    direction: int,
):
    connections = getMediaConnections(
        flows_csv_path=str(flows_csv), packets_csv_path=str(packets_csv)
    )

    num_rows = 0
    with open(labels_csv, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(HEADER)
        for conn in connections:
            for row in labelConnection(conn, interval_in_seconds, direction):
                writer.writerow(row)
                num_rows += 1
    return len(connections), num_rows


def findPcaps(input_path: Path) -> list[Path]:
    if input_path.is_file():
        return [input_path]
    return sorted(
        p for p in input_path.rglob("*") if p.suffix in (".pcap", ".pcapng")
    )


def main():
    arg_parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0].strip())
    arg_parser.add_argument("input", type=Path, help="a capture, or a directory searched recursively")
    arg_parser.add_argument("output", type=Path, help="directory for the CSVs (mirrors the input layout)")
    arg_parser.add_argument("--interval", type=int, default=10, help="label interval in seconds (default: 10)")
    arg_parser.add_argument(
        "--direction",
        type=int,
        choices=[0, 1],
        default=1,
        help="1 = packets received by the client (default), 0 = packets sent by it",
    )
    args = arg_parser.parse_args()

    if not args.input.exists():
        sys.exit(f"{args.input} does not exist")
    if args.interval <= 0:
        sys.exit("--interval must be positive")
    pcaps = findPcaps(args.input)
    if not pcaps:
        sys.exit(f"No .pcap or .pcapng files found under {args.input}")

    base = args.input if args.input.is_dir() else args.input.parent

    for pcap in pcaps:
        out_dir = args.output / pcap.parent.relative_to(base)
        out_dir.mkdir(parents=True, exist_ok=True)
        flows_csv = out_dir / f"{pcap.stem}Flows.csv"
        packets_csv = out_dir / f"{pcap.stem}Packets.csv"
        labels_csv = out_dir / f"{pcap.stem}Labels.csv"

        print(f"{pcap}")
        parsePcap(pcap, flows_csv, packets_csv)
        num_flows, num_rows = labelCapture(
            flows_csv, packets_csv, labels_csv, args.interval, args.direction
        )
        print(f"  {num_flows} media flow(s), {num_rows} label rows -> {labels_csv}")


if __name__ == "__main__":
    main()
