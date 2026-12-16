# Intermediate files

```bash
python preprocess.py <data_dir> <output_dir> --keep-intermediate
```

also keeps, in `<output_dir>/<session>/`, the files the units are built from.

## `<participant>Flows.csv`

One row per conferencing flow of the capture: every UDP flow in which
network_core saw STUN or RTP.

| Column | Meaning |
| --- | --- |
| `FlowId` | Flow identifier within the capture |
| `FiveTuple` | `srcIP:srcPort->dstIP:dstPort->(Protocol: 17)` |
| `StartTime`, `EndTime` | Unix time of the first and last packet |
| `FlowProv` | `meet`, `teams`, `zoom` or `unk` |

## `<participant>Packets.csv`

One row per packet of those flows.

| Column | Meaning |
| --- | --- |
| `FlowId` | Flow the packet belongs to |
| `PacketLength` | Captured length in bytes (without TURN framing for relayed RTP) |
| `Timestamp` | Unix capture time |
| `Direction` | `0` from the flow's source to its destination, `1` the reverse |
| `RTP`, `DTLS`, `STUN` | Whether the packet parsed as that protocol |
| `RTPSequenceNumber`, `RTPSSRC`, `RTPTimestamp`, `RTPPayloadType`, `RTPVersion`, `RTPMarker`, `RTPCSRC` | RTP header fields (zero/empty for non-RTP packets; CSRCs are `\|`-separated) |
| `STUNUserNameLength` | Length of the STUN USERNAME attribute, 0 if absent |

When a flow's source port is a media server port (3478-3482, 8801-8804), the
capture started mid-flow. The units are then built with the endpoints swapped,
so that they always hold the packets received by the client; this file keeps
the original `Direction`.

## `SsrcMapping.csv` (sessions only)

Every RTP SSRC and CSRC of the session, with its media type and sender.

| Column | Meaning |
| --- | --- |
| `participant` | Participant whose capture the row comes from |
| `kind` | `sent_ssrc`, `received_ssrc` or `received_csrc` |
| `id` | The SSRC or CSRC |
| `media_type` | `audio`, `video/screen` or `unknown` |
| `sent_by` | Participant the media comes from. For a `received_ssrc` this is set when another participant sends the same SSRC; platforms that rewrite SSRCs leave it empty and identify senders by CSRC instead. A `received_csrc` is assigned to the participant whose logged activity coincides with it most often. |

## `validation_log.jsonl` (sessions only)

One JSON object for every interval in which the participant logs and the
traffic disagree, for example `media_misalign`: a channel carries media from a
participant who is not logged as sending it.
