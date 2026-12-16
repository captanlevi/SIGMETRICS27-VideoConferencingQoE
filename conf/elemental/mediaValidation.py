from ..utils import convertUNIXToDT
from ..core import PacketInfo
from ..dataModels import EventType
from ..QoE.extractor import QoEExtractor
from ..QoE.labels import QoSLabel
from ..rtp.ssrcOps import groupPacketsBySSRC, getSSRCFromCSRCStream

import logging
import json

# Disagreements between the event logs and the traffic are logged here as one
# JSON object per line; groundtruth.py writes them to a file per session.
logger = logging.getLogger(__name__)


def validateIntervalPacketsAndGetLabels(
    packets: list[PacketInfo],
    events: list[tuple[EventType, str]],  # [(EventType,user_code)]
    send_users_ssrc_mapping: dict,
    recv_user_ssrc_mapping: dict,
    min_ssrc_packets: int,
    interval_in_seconds: int,
    csrc_mapping: (
        dict | None
    ) = None,  # this is a mapping from user csrcs to ("media_type" : , "user")
):
    """
    These packets are recieved by a user, so from the recv_user_POV
    events is [(EventType, user_code)]
    """
    qos_labels: list[QoSLabel] = []
    if len(packets) == 0:
        return qos_labels
    interval = f"{convertUNIXToDT(packets[0].timestamp).time()} --- {convertUNIXToDT(packets[-1].timestamp).time()}"

    # interval_in_seconds is the nominal interval length; it is the divisor for
    # rate features such as pps and media_coverage_ratio

    ssrc_to_packets = groupPacketsBySSRC(packets)

    # There is going to be one label per ssrc
    video_events = [e for e in events if e[0] == EventType.VIDEO]
    audio_events = [
        e
        for e in events
        if e[0] in [EventType.AUDIO, EventType.AUDIO_SILENT, EventType.AUDIO_SPEAKING]
    ]

    num_video_events = len(video_events)

    # Now checking for each SSRC
    for ssrc, ssrc_packets in ssrc_to_packets.items():
        # start by isolating ssrc and ssrc packets

        if len(ssrc_packets) < min_ssrc_packets:
            continue
        if ssrc_packets[-1].timestamp == ssrc_packets[0].timestamp:
            # special case, when time difference between ssrc packets is 0, drop it
            continue

        if ssrc not in recv_user_ssrc_mapping:
            # only SSRCs classified over the whole flow (rtp/ssrcOps.getSSRCs) are labelled
            continue

        recv_media_type = recv_user_ssrc_mapping[ssrc]["media_type"]

        if recv_media_type == "video/screen":

            video_ssrcs = []
            if ssrc not in send_users_ssrc_mapping:
                # Why would this happen ??, seems like the SFU is sending a video/screen ssrc that was never sent by anyone
                # or we should look at CSRC
                video_ssrcs_all = getSSRCFromCSRCStream(packets=ssrc_packets)
                video_ssrcs = list(
                    filter(
                        lambda x: (x in send_users_ssrc_mapping)
                        or (
                            csrc_mapping and x in csrc_mapping
                        ),  # either in the ssrc mapping or in the csrc mapping
                        video_ssrcs_all,
                    )
                )
                if len(video_ssrcs) == 0:
                    logger.warning(
                        json.dumps(
                            {
                                "type": "video_ssrc_not_sent_ever",
                                "recv_ssrc": ssrc,
                                "csrc": video_ssrcs_all,
                                "interval": interval,
                                "events": [(e.name, n) for e, n in video_events],
                            }
                        )
                    )
            else:
                video_ssrcs = [ssrc]
            send_user_codes = []
            for video_ssrc in video_ssrcs:

                if video_ssrc in send_users_ssrc_mapping:
                    send_user_code = send_users_ssrc_mapping[video_ssrc]["user_code"]
                    send_user_media_type = send_users_ssrc_mapping[video_ssrc][
                        "media_type"
                    ]
                else:
                    if csrc_mapping is not None:
                        send_user_code = csrc_mapping[video_ssrc]["user_code"]
                        send_user_media_type = csrc_mapping[video_ssrc]["media_type"]

                if send_user_media_type != recv_media_type:
                    logger.critical(
                        json.dumps(
                            {
                                "type": "media_mismatch",
                                "send_media_type": send_user_media_type,
                                "recv_media_type": recv_media_type,
                                "send_user_code": send_user_code,
                                "interval": interval,
                                "recv_ssrc": ssrc,
                                "events": [(e.name, n) for e, n in video_events],
                            }
                        )
                    )
                    continue

                send_user_codes.append(send_user_code)

                # now checking if the events reflect the sending of the media

                event_reflected = False
                for event_type, user_code in video_events:
                    if user_code == send_user_code:
                        event_reflected = True
                        break

                if event_reflected == False:
                    # in this case we stii go ahead and add the label, but we print a warning
                    # probably due to mislabeling of the events
                    logger.warning(
                        json.dumps(
                            {
                                "type": "media_misalign",
                                "send_media_type": send_user_media_type,
                                "recv_media_type": recv_media_type,
                                "interval": interval,
                                "events": [(e.name, n) for e, n in video_events],
                                "send_user_code": send_user_code,
                            }
                        )
                    )

            extractor = QoEExtractor(
                ssrc_packets=ssrc_packets, interval_in_seconds=interval_in_seconds
            )
            # Now appending label for this ssrc
            qos_labels.append(
                QoSLabel(
                    media_type=recv_media_type,
                    fr=extractor.getFrameRate(),
                    disorder_count=extractor.getDisorder(),
                    loss_count=extractor.getLoss(),
                    pps=len(ssrc_packets) / interval_in_seconds,
                    media_coverage_ratio=-1,
                    bitrate=extractor.getBitRate(),
                    ssrc=ssrc,
                    fraction_packets=len(ssrc_packets) / len(packets),
                    ts_diff_top=-1,
                    is_speech=False,
                    average_frame_size=extractor.getAverageFrameSize(),
                    jitter=-1,
                    pixels=extractor.getPixels(),
                    median_frame_size=extractor.getMedianFrameSize(),
                    ppf=extractor.getPPF(),
                )
            )
            qos_labels[-1].send_users = sorted(set(send_user_codes))

        if recv_media_type == "audio":
            audio_ssrcs = []
            audio_ssrcs_all = []
            if ssrc not in send_users_ssrc_mapping:
                audio_ssrcs_all = getSSRCFromCSRCStream(packets=ssrc_packets)
                audio_ssrcs = list(
                    filter(
                        lambda x: (x in send_users_ssrc_mapping)
                        or (csrc_mapping and x in csrc_mapping),
                        audio_ssrcs_all,
                    )
                )

                if len(audio_ssrcs) == 0:
                    logger.warning(
                        json.dumps(
                            {
                                "type": "audio_ssrc_not_sent_ever",
                                "recv_ssrc": ssrc,
                                "csrc": audio_ssrcs_all,
                                "interval": interval,
                                "events": [(e.name, n) for e, n in audio_events],
                            }
                        )
                    )
            else:
                audio_ssrcs = [ssrc]

            is_speech = False
            send_user_codes = []
            for audio_ssrc in audio_ssrcs:

                if audio_ssrc in send_users_ssrc_mapping:
                    send_user_code = send_users_ssrc_mapping[audio_ssrc]["user_code"]
                    send_user_media_type = send_users_ssrc_mapping[audio_ssrc][
                        "media_type"
                    ]
                else:
                    if csrc_mapping is not None:
                        send_user_code = csrc_mapping[audio_ssrc]["user_code"]
                        send_user_media_type = csrc_mapping[audio_ssrc]["media_type"]

                if send_user_media_type != "audio":
                    logger.critical(
                        json.dumps(
                            {
                                "type": "media_mismatch",
                                "send_media_type": send_user_media_type,
                                "recv_media_type": recv_media_type,
                                "send_user_code": send_user_code,
                                "interval": interval,
                                "recv_ssrc": ssrc,
                                "events": [(e.name, n) for e, n in audio_events],
                            }
                        )
                    )
                    continue

                send_user_codes.append(send_user_code)

                event_reflected = False
                for event_type, user_code in audio_events:
                    if user_code == send_user_code:
                        event_reflected = True
                        # atleast if one of the CSRC is speaking then its speech
                        if event_type == EventType.AUDIO_SPEAKING:
                            is_speech = True
                        break
                if event_reflected == False:
                    # We still go ahead and add the label, but we print a warning
                    # probably due to mislabeling of the events
                    # This is a common issue, so we dont print critical
                    logger.warning(
                        json.dumps(
                            {
                                "type": "media_misalign",
                                "send_media_type": send_user_media_type,
                                "recv_media_type": recv_media_type,
                                "interval": interval,
                                "events": [(e.name, n) for e, n in audio_events],
                                "send_user_code": send_user_code,
                            }
                        )
                    )

            # calculating the most common ts difference in ssrc packets

            extractor = QoEExtractor(
                ssrc_packets=ssrc_packets, interval_in_seconds=interval_in_seconds
            )

            qos_labels.append(
                QoSLabel(
                    media_type=recv_media_type,
                    fr=-1,
                    fraction_packets=len(ssrc_packets) / len(packets),
                    ssrc=ssrc,
                    bitrate=extractor.getBitRate(),
                    disorder_count=extractor.getDisorder(),
                    loss_count=extractor.getLoss(),
                    pps=len(ssrc_packets) / interval_in_seconds,
                    media_coverage_ratio=extractor.getAudioDeliveredInSeconds()
                    / interval_in_seconds,
                    ts_diff_top=extractor.getMostCommonTSDiff(),
                    is_speech=is_speech,
                    average_frame_size=-1,
                    jitter=extractor.getNetworkJitter(),
                    pixels=-1,
                    median_frame_size=-1,
                    ppf=-1,
                )
            )
            qos_labels[-1].send_users = sorted(set(send_user_codes))

    num_video_qos_labels = len(
        [
            qos_label
            for qos_label in qos_labels
            if qos_label.media_type == "video/screen"
        ]
    )

    if num_video_events != num_video_qos_labels:
        logger.critical(
            json.dumps(
                {
                    "type": "num_video_mismatch",
                    "interval": interval,
                    "video_events": [(e.name, n) for e, n in video_events],
                    "num_video_recv": num_video_qos_labels,
                }
            )
        )

    return qos_labels
