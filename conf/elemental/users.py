from typing import List
from .eventManagement import validateAndgetDf, getEventsFromDf, Event
from ..connectionOps import combineConnections, printConns
from ..rtp.reading import getMediaConnections
from ..rtp.ssrcOps import getSSRCs
from ..utils import convertUNIXToDT
from ..core import Connection, PacketInfo
from ..dataModels import ConnectionType, EventType
import datetime


class BaseUser:
    def __init__(
        self,
        user_code: str,
        events_path: str,
        flows_csv_path: str,
        packets_csv_path: str,
    ):
        """
        user_code: name of the participant
        events_path: the participant's event log (Timestamp, Event, Activity)
        flows_csv_path, packets_csv_path: preprocessed capture of the participant
        """
        self.user_code = user_code

        df = validateAndgetDf(path=events_path)
        if df is None:
            raise ValueError(f"Event log validation failed for {events_path}")

        self.user_start_time: datetime.time = df.iloc[0].Timestamp
        self.user_end_time: datetime.time = df.iloc[-1].Timestamp

        self.events: List[Event] = getEventsFromDf(df)
        self.connections: list[Connection] = getMediaConnections(
            flows_csv_path=flows_csv_path, packets_csv_path=packets_csv_path
        )

    def getPacketsConnection(
        self,
        connection: Connection,
        direction: int | None = None,
        ssrcs: set[str] | None = None,
    ) -> List[PacketInfo]:
        """
        Filters packets in a connection based on direction and ssrc
        Can leave filters as None to not apply them
        """
        pkts = []
        for packet in connection.packet_stream:
            if ssrcs is not None:
                rtp_header = packet.rtp_header
                if rtp_header is None or rtp_header["ssrc"] not in ssrcs:
                    continue

            if direction is not None:
                if packet.direction != direction:
                    continue
            pkts.append(packet)
        return pkts

    def assignEventsToPacket(self, packet: PacketInfo, events: List[Event]) -> list:
        """
        We assign based on time only
        """
        event_set = set()
        packet_time = convertUNIXToDT(timestamp=packet.timestamp).time()

        for event in events:
            if event.start_time <= packet_time <= event.end_time:
                event_set.add(event.event_type)
        return list(event_set)


class RTPUser(BaseUser):
    def __init__(
        self,
        user_code: str,
        events_path: str,
        flows_csv_path: str,
        packets_csv_path: str,
    ):
        super().__init__(user_code, events_path, flows_csv_path, packets_csv_path)
        self.ssrc_dicts: list[dict[str, dict]] = [  # type: ignore
            getSSRCs(conn.packet_stream, get_features=True) for conn in self.connections
        ]  # in order of the connections
        self.direction_to_ssrc = self.__getDirectionToSSRC()

        # Now assigning connection types to all the connections
        self.connection_types = []

        for i in range(len(self.connections)):
            is_audio = self.isConnectionAudio(connection_index=i)
            is_video = self.isConnectionVideo(connection_index=i)
            if is_audio and is_video:
                self.connection_types.append(ConnectionType.AUDIO_VIDEO)
            elif is_audio:
                self.connection_types.append(ConnectionType.Audio)
            elif is_video:
                self.connection_types.append(ConnectionType.Video)
            else:
                self.connection_types.append(ConnectionType.NONE)
                print(
                    f"Warning : Connection {i} for user {self.user_code} is neither audio nor video"
                )
        self.combineAudioConns()

    def __getDirectionToSSRC(self):
        # using a set, since there could be multiple connections sequentually with same ssrc maintained
        dct = {1: set(), 0: set()}
        for ssrc_dct in self.ssrc_dicts:
            for ssrc, values in ssrc_dct.items():
                direction = values["directions"][0]
                dct[direction].add(ssrc)
        return dct

    def isConnectionAudio(self, connection_index: int) -> bool:
        for _, value in self.ssrc_dicts[connection_index].items():
            if value["result"] == "audio":
                return True
        return False

    def isConnectionVideo(self, connection_index) -> bool:
        for _, value in self.ssrc_dicts[connection_index].items():
            if value["result"] == "video/screen":
                return True
        return False

    def getAudioSendSSRCs(self):
        all_send_ssrcs = self.direction_to_ssrc[0]
        result = []
        for ssrc in all_send_ssrcs:
            for ssrc_dict in self.ssrc_dicts:
                if ssrc in ssrc_dict and ssrc_dict[ssrc]["result"] == "audio":
                    result.append(ssrc)
        return result

    def getVideoSendSSRCs(self):
        all_send_ssrcs = self.direction_to_ssrc[0]
        result = []
        for ssrc in all_send_ssrcs:
            for ssrc_dict in self.ssrc_dicts:
                if ssrc in ssrc_dict and ssrc_dict[ssrc]["result"] == "video/screen":
                    result.append(ssrc)
        return result

    def assignEventsToConnectionPackets(
        self, connection_id, direction: int | None = None, ssrcs: set | None = None
    ) -> tuple[List[list[Event]], List[PacketInfo]]:
        """
        Returns the EventType of all packets in the connection based on labels.
        This is based on events
        Only use AUDIO connection for AUDIO events
        Only use Video connection for VIDEO events
        """

        connection_type = self.connection_types[connection_id]
        events = []
        if connection_type == ConnectionType.AUDIO_VIDEO:
            events = self.events
        elif connection_type == ConnectionType.Audio:
            events = list(
                filter(
                    lambda e: e.event_type
                    in [
                        EventType.AUDIO,
                        EventType.AUDIO_SPEAKING,
                        EventType.AUDIO_SILENT,
                    ],
                    self.events,
                )
            )
        elif connection_type == ConnectionType.Video:
            events = list(
                filter(lambda e: e.event_type in [EventType.VIDEO], self.events)
            )
        else:
            events = []

        packets = self.getPacketsConnection(
            connection=self.connections[connection_id], direction=direction, ssrcs=ssrcs
        )

        return [
            self.assignEventsToPacket(packet=p, events=events) for p in packets
        ], packets

    def getVideoConnection(self) -> Connection:
        result = []
        for i in range(len(self.connections)):
            if self.connection_types[i] in [
                ConnectionType.Video,
                ConnectionType.AUDIO_VIDEO,
            ]:
                result.append(self.connections[i])

        if len(result) > 1:
            print(
                "CRITICAL : Multiple connections labeled as video connections (First go check the SSRC labeler)"
            )

        return result[0]

    def getAudioConnection(self) -> Connection:
        result = []
        for i in range(len(self.connections)):
            if self.connection_types[i] in [
                ConnectionType.Audio,
                ConnectionType.AUDIO_VIDEO,
            ]:
                result.append(self.connections[i])

        if len(result) > 1:
            print(
                "CRITICAL : Multiple connections labeled as audio connections (First go check the SSRC labeler)"
            )

        return result[0]

    @staticmethod
    def getSSRCMapping(users: List["RTPUser"], direction=0):
        """
        Returns a dict mapping ssrcs to their user_code and media type
        Use this to validate stuff

        direction 0 is sent, 1 is recieved
        """

        user_codes = [user.user_code for user in users]
        ssrcs = dict()
        for user in users:
            sent_ssrcs = user.direction_to_ssrc[direction]
            for sent_ssrc in sent_ssrcs:
                assert (
                    sent_ssrc not in ssrcs
                ), f"SSRC {sent_ssrc} already exists in the mapping for user {ssrcs[sent_ssrc]} now at user {user.user_code}, function ran for users {user_codes}, direction {direction}, this might mean that the capture was started after the meeting started"
                media = "UNK"
                for conn_ssrcs_dict in user.ssrc_dicts:
                    if sent_ssrc in conn_ssrcs_dict:
                        media = conn_ssrcs_dict[sent_ssrc]["result"]
                        break
                ssrcs[sent_ssrc] = {"user_code": user.user_code, "media_type": media}
        return ssrcs

    def combineAudioConns(self):
        audio_only_conns_indices = []
        new_connections = []
        new_ssrc_dicts = []
        new_connection_types = []
        for i, conn_type in enumerate(self.connection_types):
            if conn_type == ConnectionType.Audio:
                audio_only_conns_indices.append(i)
            else:
                new_connections.append(self.connections[i])
                new_connection_types.append(self.connection_types[i])
                new_ssrc_dicts.append(self.ssrc_dicts[i])

        if len(audio_only_conns_indices) > 0:
            audio_conns = [self.connections[i] for i in audio_only_conns_indices]
            audio_conns_ssrc_dicts = [
                self.ssrc_dicts[i] for i in audio_only_conns_indices
            ]
            combined_audio_conn = combineConnections(connections=audio_conns)
            combined_audio_ssrc_dict = dict()
            for audio_conns_ssrc_dict in audio_conns_ssrc_dicts:
                for k, v in audio_conns_ssrc_dict.items():
                    if k in combined_audio_ssrc_dict:
                        print("While merging audio conns the ssrc repeated")
                        printConns(audio_conns)
                    combined_audio_ssrc_dict[k] = v

            new_connections.append(combined_audio_conn)
            new_ssrc_dicts.append(combined_audio_ssrc_dict)
            new_connection_types.append(ConnectionType.Audio)

        self.connection_types = new_connection_types
        self.connections = new_connections
        self.ssrc_dicts = new_ssrc_dicts
