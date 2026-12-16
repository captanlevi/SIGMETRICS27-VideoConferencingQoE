# Units

`preprocess.py` writes one `.jsonl` file per directory of captures, named
after the directory. Each line is one unit: the packets one participant
received on one media flow during one interval.

## Fields

| Field | Meaning |
| --- | --- |
| `lengths` | Size of each packet, divided by 1500 |
| `iats` | Inter-arrival time of each packet: milliseconds/10, capped at 200, then `log(1 + x) / log(201)`; the first is 0 |
| `timestamps` | Unix capture time of each packet |
| `ssrcs`, `rtp_timestamps` | RTP SSRC and timestamp of each packet (`"unk"` / `-1` for non-RTP packets). They identify the channel a packet belongs to; not a model input |
| `mean_size`, `std_size` | Mean and standard deviation of the packet sizes in bytes |
| `burstiness` | (largest - smallest packet size) / mean size |
| `mean_iat`, `std_iat` | Mean and standard deviation of the inter-arrival times, in units of 10 ms |
| `packet_count`, `unique_sizes` | Number of packets and of distinct packet sizes |
| `labels` | One entry per media channel in the interval, see below |
| `session` | Directory the unit comes from, relative to the input |
| `participant` | Capture the unit comes from (file name without extension) |
| `flow_id` | Flow within the capture; `a\|b` when a participant's audio flows were merged |
| `provider` | `meet`, `teams`, `zoom` or `unk`, inferred from the flow's STUN attributes and server port |
| `label_source` | `event_logs` or `rtp_headers`, see "How units are labelled" |
| `events` | Only with `event_logs`: what the other participants logged for this interval, as `[activity, participant]` with activity `VIDEO`, `AUDIO_SPEAKING` or `AUDIO_SILENT` |

## Labels

Each entry of `labels` describes one media channel (one RTP SSRC). Metrics
that do not apply to the channel's media type are `-1`.

| Field | Meaning |
| --- | --- |
| `media_type` | `audio` or `video/screen` |
| `ssrc` | RTP SSRC of the channel |
| `fraction_packets` | Channel's share of the unit's packets |
| `fr` | Video frame rate: distinct RTP timestamps per second |
| `bitrate` | kbps |
| `pps` | Packets per second |
| `loss_count`, `disorder_count` | Lost and out-of-order packets, from RTP sequence numbers |
| `media_coverage_ratio` | Audio: seconds of audio delivered (RTP timestamp span) per second of interval |
| `jitter` | Audio: standard deviation of packet inter-arrival times, in seconds |
| `ts_diff_top` | Audio: most common RTP timestamp increment |
| `average_frame_size` | Video: mean bytes per frame |
| `median_frame_size` | Video: natural log of the median bytes per frame (clipped to 1..8000) |
| `pixels` | Video: pixels per frame estimated from the median P-frame size at 0.08 bits per pixel |
| `ppf` | Video: packets per frame |
| `is_speech` | Audio, `event_logs` only: a sender of the channel was logged as speaking |
| `send_users` | `event_logs` only: participants the channel's media comes from |

## How units are labelled

Captures are parsed with [network_core](https://pypi.org/project/network_core/).
Only media flows are used: UDP flows with STUN, at least 1000 packets and at
least 5 minutes long. In both cases below, each SSRC of a flow is first
classified as audio or video from its packet sizes, marker bits and RTP
timestamp pattern over the whole flow (`conf/rtp/ssrcOps.py`), and its metrics
are then computed per interval (`conf/QoE/extractor.py`).

**`event_logs`**: a directory in which at least two captures have a
participant log next to them is treated as a session (`conf/elemental/`). A
received channel is traced back to the participant who sent it, by SSRC or,
where the platform rewrites SSRCs, by CSRC, and compared with what that
participant logged. This adds `is_speech`, `send_users` and `events`. Units
cover the time between the first and last entry of the receiving participant's
log, except within 7 s of a full minute, where logged changes take effect.

**`rtp_headers`**: any other capture is labelled on its own
(`conf/QoE/utils.py`). A channel also needs at least 8% of the unit's packets.

In both cases an interval yields no unit when it has fewer than 10 packets per
second, and a channel is left out of a unit where it has fewer than 8 packets
or if it has fewer than 500 packets in the whole flow.

## Participant logs

A log lists when the participant changed their media, in local time of day
(`Australia/Sydney`):

| Column | Values |
| --- | --- |
| `Timestamp` | `HH:MM:SS` |
| `Event` | `audio` or `video` |
| `Activity` | `on`, `off`; for audio also `speaking`, `silent` |

Intervals are laid out on the same time of day, so a capture that runs past
midnight there produces no units.
