# Precise Measurement of Real-Time Video Conferencing User Experience with Only Volumetric Characteristics

Rushi Jayeshkumar Babaria, Minzhao Lyu, Vijay Sivaraman.
In Proc. ACM SIGMETRICS, 2027. <!-- TODO: confirm venue string, add DOI and arXiv links -->

```bibtex
@inproceedings{babaria_precise_2027,
  author    = {Babaria, Rushi Jayeshkumar and Lyu, Minzhao and Sivaraman, Vijay},
  title     = {Precise Measurement of Real-Time Video Conferencing User Experience with Only Volumetric Characteristics},
  booktitle = {Proc. ACM SIGMETRICS},
  year      = {2027}
}
```
<!-- TODO: complete the BibTeX entry (month, address, doi) once the paper is published -->

This repo contains the preprocessing scripts for our ground-truth traffic
dataset of Google Meet, Microsoft Teams and Zoom sessions. They turn packet
captures into per-packet CSVs and per-interval media-channel labels (media
type and quality metrics of every audio and video channel in a streaming
flow), and combine a session's captures with the participants' event logs into
ground-truth labels and an SSRC-to-participant mapping.

## Dataset

The dataset covers 56 conferencing sessions (over 60 hours) on Meet, Teams and
Zoom with two to five participants. Each participant followed a timed script
that changed their audio/video status and network bandwidth. It is shared on
our cloud drive: **TODO: dataset link**.

<!-- TODO: confirm this matches the layout on the drive -->
```
data/
├── <platform>/                    Meet | Teams | Zoom
│   ├── session_<N>/
│   │   ├── <participant>.pcapng   traffic captured at this participant
│   │   ├── <participant>.xlsx     this participant's event log (.xlsx or .csv): Timestamp, Event, Activity
│   │   └── ...
│   └── ...
└── ...
```

`sample_data/meet_session_5/` holds one two-participant, audio-only Meet
session in this layout (`fire` was limited to 120 kbps), reduced to its media
flow, for trying the scripts.

## Setup

Needs Python 3.10+ on Linux or macOS.

```bash
pip install -r requirements.txt
```

Captures are parsed by [network_core](https://pypi.org/project/network_core/)
(pinned to 0.10.2), which ships its packet extractor as a prebuilt binary, so
no compiler or libpcap is needed.

## Usage

There are two scripts. `preprocess.py` works on any capture and labels media
channels from the RTP headers alone. `groundtruth.py` works on one session of
the dataset and adds what the participants' event logs say.

### `preprocess.py`: packets and per-interval labels

```bash
python preprocess.py <input> <output_dir> [--interval 10] [--direction 1]
```

`<input>` is a `.pcap`/`.pcapng` file or a directory, which is searched
recursively; `<output_dir>` mirrors its layout. For example:

```bash
python preprocess.py sample_data output
```
```
sample_data/meet_session_5/earth.pcap
  1 media flow(s), 0 label rows -> output/meet_session_5/earthLabels.csv
sample_data/meet_session_5/fire.pcap
  1 media flow(s), 60 label rows -> output/meet_session_5/fireLabels.csv
```

(`earth` receives too few packets to label; `--direction 0` labels the audio
it sends instead.)

| Option | Meaning |
| --- | --- |
| `--interval` | Label interval in seconds. Default 10. |
| `--direction` | `1` labels packets received by the capturing client (default), `0` packets it sends. |

### `groundtruth.py`: SSRC mapping and ground-truth labels of a session

```bash
python groundtruth.py <session_dir> <output_dir> [--interval 1]
```

`<session_dir>` holds `<participant>.pcap(ng)` and the event log
`<participant>.csv` (or `.xlsx`/`.xlsm`) of every participant. For example:

```bash
python groundtruth.py sample_data/meet_session_5 output/meet_session_5
```
```
SSRC mapping -> output/meet_session_5/SsrcMapping.csv
  earth: 1 label rows -> output/meet_session_5/earthGroundTruth.csv
  fire: 228 label rows -> output/meet_session_5/fireGroundTruth.csv
```

An event log lists, in local time of day (`Australia/Sydney`), when the
participant changed their media:

| Column | Values |
| --- | --- |
| `Timestamp` | `HH:MM:SS` |
| `Event` | `audio` or `video` |
| `Activity` | `on`, `off`; for audio also `speaking`, `silent` |

## Output

### From `preprocess.py`

**`<name>Flows.csv`**: one row per conferencing flow, i.e. every UDP flow in
which network_core saw STUN or RTP.

| Column | Meaning |
| --- | --- |
| `FlowId` | Flow identifier within the capture |
| `FiveTuple` | `srcIP:srcPort->dstIP:dstPort->(Protocol: 17)` |
| `StartTime`, `EndTime` | Unix time of the first and last packet |
| `FlowProv` | Platform inferred from the flow's STUN attributes and server port: `meet`, `teams`, `zoom` or `unk` |

**`<name>Packets.csv`**: one row per packet of those flows.

| Column | Meaning |
| --- | --- |
| `FlowId` | Flow the packet belongs to |
| `PacketLength` | Captured length in bytes (without TURN framing for relayed RTP) |
| `Timestamp` | Unix capture time |
| `Direction` | `0` from the flow's source to its destination, `1` the reverse |
| `RTP`, `DTLS`, `STUN` | Whether the packet parsed as that protocol |
| `RTPSequenceNumber`, `RTPSSRC`, `RTPTimestamp`, `RTPPayloadType`, `RTPVersion`, `RTPMarker`, `RTPCSRC` | RTP header fields (zero/empty for non-RTP packets; CSRCs are `\|`-separated) |
| `STUNUserNameLength` | Length of the STUN USERNAME attribute, 0 if absent |

**`<name>Labels.csv`**: one row per media channel (RTP SSRC) per interval,
for the media flows of the capture: flows with STUN that have at least 1000
packets and last at least 5 minutes. Each SSRC of a flow is first classified as
`audio` or `video/screen` from its packet sizes, marker bits and RTP timestamp
pattern over the whole flow (`conf/rtp/ssrcOps.py`); its metrics are then
computed in every interval (`conf/QoE/extractor.py`). Metrics that do not
apply to a media type are `-1`.

| Column | Meaning |
| --- | --- |
| `flow_id` | `FlowId` of the flow |
| `interval_start` | Unix time of the first packet in the interval |
| `interval_packets` | Packets of the flow in the interval, in the labelled direction |
| `ssrc` | RTP SSRC of the channel |
| `media_type` | `audio` or `video/screen` |
| `fr` | Video frame rate: distinct RTP timestamps per second |
| `bitrate` | kbps |
| `pps` | Packets per second |
| `fraction_packets` | Channel's share of `interval_packets` |
| `loss_count`, `disorder_count` | Lost and out-of-order packets, from RTP sequence numbers |
| `media_coverage_ratio` | Audio: seconds of audio delivered (RTP timestamp span) per second of interval |
| `jitter` | Audio: standard deviation of packet inter-arrival times, in seconds |
| `ts_diff_top` | Audio: most common RTP timestamp increment |
| `average_frame_size` | Video: mean bytes per frame |
| `median_frame_size` | Video: natural log of the median bytes per frame (clipped to 1..8000) |
| `pixels` | Video: pixels per frame estimated from the median P-frame size at 0.08 bits per pixel |
| `ppf` | Video: packets per frame |

### From `groundtruth.py`

`<participant>Flows.csv` and `<participant>Packets.csv` as above, plus:

**`SsrcMapping.csv`**: every RTP SSRC and CSRC of the session, with its media
type and sender.

| Column | Meaning |
| --- | --- |
| `participant` | Participant whose capture the row comes from |
| `kind` | `sent_ssrc`, `received_ssrc` or `received_csrc` |
| `id` | The SSRC or CSRC |
| `media_type` | `audio`, `video/screen` or `unknown` |
| `sent_by` | Participant the media comes from. For a `received_ssrc` this is set when another participant sends the same SSRC; platforms that rewrite SSRCs leave it empty and identify senders by CSRC instead. A `received_csrc` is assigned to the participant whose logged activity coincides with it most often. |

**`<participant>GroundTruth.csv`**: one row per media channel received by
the participant per interval. It has the columns of `Labels.csv` (here a
`flow_id` joined with `|` covers audio flows that were merged), followed by:

| Column | Meaning |
| --- | --- |
| `is_speech` | Audio: a sender of the channel was logged as speaking |
| `send_users` | Participants the channel's media comes from (by SSRC or CSRC), `\|`-separated |
| `events` | Logged activity of the other participants in the interval, as `VIDEO:<participant>`, `AUDIO_SPEAKING:<participant>` or `AUDIO_SILENT:<participant>`, `\|`-separated |

**`validation_log.jsonl`**: one JSON object for every interval in which the
event logs and the traffic disagree (for example `media_misalign`: a channel
carries media from a participant who is not logged as sending it).

### Notes

- When a flow's source port is a media server port (3478-3482, 8801-8804),
  the capture started mid-flow and the endpoints are swapped while labelling,
  so direction 1 always means "received by the client". `Packets.csv` keeps
  the extractor's original `Direction`.
- An interval is skipped when it has fewer than 10 packets per second, or when
  its first or last packet lies more than 0.1 s from the interval boundary. A
  channel is skipped in an interval where it has fewer than 8 packets (in
  `Labels.csv` also under 8% of the packets), and altogether if it has fewer
  than 500 packets in the flow.
- `groundtruth.py` only covers the time between the first and last entry of
  the receiving participant's event log, and leaves out intervals within 7 s
  of a full minute, where logged state changes take effect.
- Intervals are laid out on the time of day in `Australia/Sydney`, so a capture
  that runs past midnight there is not labelled.

## Contact

For enquiries about the data, please contact the corresponding author Minzhao
Lyu (minzhao.lyu@unsw.edu.au).
