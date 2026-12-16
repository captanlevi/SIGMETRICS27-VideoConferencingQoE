class QoSLabel:
    def __init__(
        self,
        media_type: str,
        fr: float,
        fraction_packets: float,
        ts_diff_top: int,
        disorder_count: int,
        media_coverage_ratio: float,
        pps: float,
        is_speech: bool,
        average_frame_size: float,
        bitrate: float,
        loss_count: float,
        jitter: float,
        pixels: float,
        median_frame_size: float,
        ppf: float,
        ssrc: str = "unk",
    ):
        self.media_type = media_type
        self.fr = fr
        self.fraction_packets = fraction_packets
        self.ts_diff_top = ts_diff_top
        self.is_speech = is_speech
        self.disorder_count = disorder_count
        self.loss_count = loss_count
        self.ssrc = ssrc
        self.media_coverage_ratio = media_coverage_ratio
        self.pps = pps
        self.average_frame_size = average_frame_size
        self.bitrate = bitrate  # in kbps
        self.jitter = jitter
        self.pixels = pixels
        self.median_frame_size = median_frame_size
        self.ppf = ppf

    def __repr__(self):
        return (
            f"QoSLabel(media_type='{self.media_type}', fr={self.fr:.2f}, average_frame_size = {self.average_frame_size}, bitrate = {self.bitrate}, loss_count = {self.loss_count} "
            f"fraction_packets={self.fraction_packets:.2f}, ts_diff_top={self.ts_diff_top}, media_coverage_ratio = {self.media_coverage_ratio}, pps = {self.pps} "
            f"is_speech={self.is_speech}, disorder_count = {self.disorder_count} ,jitter = {self.jitter},ssrc = {self.ssrc}, ppf = {self.ppf})"
        )

    def ser(self):
        return self.__dict__
