# Precise Measurement of Real-Time Video Conferencing User Experience with Only Volumetric Characteristics

Rushi Jayeshkumar Babaria, Minzhao Lyu, Vijay Sivaraman.
Proceedings of the ACM on Measurement and Analysis of Computing Systems (ACM SIGMETRICS), 2027.

```bibtex
@article{babaria2027videoconferencing,
  title = {Precise Measurement of Real-Time Video Conferencing User Experience with Only Volumetric Characteristics},
  author = {Babaria, Rushi Jayeshkumar and Lyu, Minzhao and Sivaraman, Vijay},
  journal = {Proceedings of the ACM on Measurement and Analysis of Computing Systems},
  volume = {11},
  number = {1},
  pages = {1--29},
  year = {2027},
}
```

This repo turns packet captures of Google Meet, Microsoft Teams and Zoom
sessions into labelled units for training and testing models: the packets a
participant received in one interval, with the media type and quality of every
audio and video channel in it.

## Dataset

54 conferencing sessions with two to five participants, each following a timed
script. Download them from our
[dataset page](https://minzhaolyu.github.io/dataset/MultimediaNetworkTrafficDataset),
under "Video Conferencing".

```
data/
├── <platform>/                    GoogleMeet | Teams | Zoom
│   ├── session_<N>/
│   │   ├── <participant>.pcapng   traffic captured at this participant
│   │   ├── <participant>.csv      what this participant did and when
│   │   └── ...
```

## Usage

Needs Python 3.10+ on Linux or macOS.

```bash
pip install -r requirements.txt
python preprocess.py <data_dir> <output_dir>
```

Every session becomes one `.jsonl` file with one unit per line. To try it on
the session bundled in `sample_data/`:

```bash
python preprocess.py sample_data output      # writes output/meet_session_5.jsonl
```

```python
import json

units = [json.loads(line) for line in open("output/meet_session_5.jsonl")]
unit = units[0]
unit["lengths"], unit["iats"]   # model input: size and inter-arrival time of each packet
unit["labels"]                  # target: one entry per audio/video channel in the interval
```

Units are 1 second long by default; change it with `--interval <seconds>`.
Your own captures work too: a capture without a participant log is labelled
from its RTP headers.

## More detail

- [docs/units.md](docs/units.md): every field of a unit and its labels.
- [docs/intermediate.md](docs/intermediate.md): `--keep-intermediate` also
  keeps the per-packet CSVs, the SSRC-to-participant mapping and a log of
  disagreements between participant logs and traffic.

## Contact

For enquiries about the data, please contact the corresponding author Minzhao
Lyu (minzhao.lyu@unsw.edu.au).
