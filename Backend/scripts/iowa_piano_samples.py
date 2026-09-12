"""Pinned University of Iowa piano subset shared by Stage 4 scripts."""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import quote


SOURCE_PAGE_URL = "https://theremin.music.uiowa.edu/MISPiano.html"
SOURCE_DIRECTORY_URL = (
    "https://theremin.music.uiowa.edu/sound files/MIS/Piano_Other/piano"
)
LICENSE = "University of Iowa MIS: downloadable and usable without restrictions"
DATASET_ID = "iowa-piano-2001-stage4-v1"


@dataclass(frozen=True)
class IowaPianoSample:
    """One immutable source file and its ground-truth key label."""

    filename: str
    label: str
    dynamic: str
    size_bytes: int
    sha256: str


# This is a deterministic 33-file coverage subset, not a random sample: eleven
# pitches from each of pp/mf/ff span the low, middle, and high registers.  The
# hashes pin the exact public AIFF bytes downloaded on 2026-08-02.
SAMPLES = (
    IowaPianoSample(
        "Piano.ff.A0.aiff",
        "A0",
        "ff",
        9484390,
        "74ccd37e4158e41956679512fb9ebe6ac543b4b98fdded5a83f9f67db6a8fdc0",
    ),
    IowaPianoSample(
        "Piano.ff.Gb1.aiff",
        "F#1",
        "ff",
        13533238,
        "c67d90e9f81d35369049db307da863dfcce14a52794aa05c193b4a91fcd74396",
    ),
    IowaPianoSample(
        "Piano.ff.Eb2.aiff",
        "D#2",
        "ff",
        10110462,
        "8ad68651c3a34b69a9c8dd19de84652d55f8bd46c8b965d83d49ba5070a93a85",
    ),
    IowaPianoSample(
        "Piano.ff.C3.aiff",
        "C3",
        "ff",
        8001522,
        "98d381ee558d3ca77393d9596a7c88c580d2f75eed7b3e573108e815ab3afddf",
    ),
    IowaPianoSample(
        "Piano.ff.A3.aiff",
        "A3",
        "ff",
        7523094,
        "99c1f313be9e36fa705177c804c24cc5ac6f48fd6928943f708aceb01011a4e2",
    ),
    IowaPianoSample(
        "Piano.ff.Gb4.aiff",
        "F#4",
        "ff",
        6231086,
        "c60ade09cf1127881b781eee692d64250a9f06ee2118b1a7c539b193644c3c48",
    ),
    IowaPianoSample(
        "Piano.ff.Eb5.aiff",
        "D#5",
        "ff",
        5418214,
        "8bc1cbb02375ce67d316df0aa29807f3f7ca3ed108ee0b2f098bb8f3c174cbcb",
    ),
    IowaPianoSample(
        "Piano.ff.C6.aiff",
        "C6",
        "ff",
        4120198,
        "3c01f95dc0474531fd21db5294399a4568338fb953de9fbebd33d816772e3a17",
    ),
    IowaPianoSample(
        "Piano.ff.A6.aiff",
        "A6",
        "ff",
        2491434,
        "14bcb6466ac0776318ddf44cb0b057930cea6ac32cbfe9947a9546c53f3e5f21",
    ),
    IowaPianoSample(
        "Piano.ff.Gb7.aiff",
        "F#7",
        "ff",
        2437730,
        "af8c679a97e8df1e194ffb5ca60884e5daf45209eceec37034e6ed61790c9a32",
    ),
    IowaPianoSample(
        "Piano.ff.C8.aiff",
        "C8",
        "ff",
        1647674,
        "1aef3a8d865749e0ef258628fc8881477bab970b0ee2f1aa3e37177a5a22ec75",
    ),
    IowaPianoSample(
        "Piano.mf.B0.aiff",
        "B0",
        "mf",
        5549218,
        "9812b67d929a7a2c84a032629ec2682ef9f683a7f74cba54ca2b189b176caa4e",
    ),
    IowaPianoSample(
        "Piano.mf.Ab1.aiff",
        "G#1",
        "mf",
        9699654,
        "a3a36d8d34a550985368e283d5046ddb70afc28fb0ac6644a8d73478c4f94622",
    ),
    IowaPianoSample(
        "Piano.mf.F2.aiff",
        "F2",
        "mf",
        9107482,
        "efc24b0fd24f9c923e0c53865d1c55136aaedaa337a6330eedfa95d9d88d2280",
    ),
    IowaPianoSample(
        "Piano.mf.D3.aiff",
        "D3",
        "mf",
        7811718,
        "16d31f05f130cac5d057cb29c251989fb2f12047245eb33ec09427d07a16557b",
    ),
    IowaPianoSample(
        "Piano.mf.B3.aiff",
        "B3",
        "mf",
        6301554,
        "14b9b21000cead5ae95c25e2c21d9a7920efcefbda2b860715b76ae5d9553221",
    ),
    IowaPianoSample(
        "Piano.mf.Ab4.aiff",
        "G#4",
        "mf",
        4563750,
        "bc773104b9d8b3d5ed25a9c28081c95f7e1c05ad31a4c2f053807b7b2756e547",
    ),
    IowaPianoSample(
        "Piano.mf.F5.aiff",
        "F5",
        "mf",
        3197162,
        "7a2829a68db58b2ca042778acc76fdc47f2ec215df9a739dbaecd1feb090c50a",
    ),
    IowaPianoSample(
        "Piano.mf.D6.aiff",
        "D6",
        "mf",
        2653746,
        "ea88c70c5289721d99702bd9ae655ddb7b4a3bee41d0c66ba47060aaffe66508",
    ),
    IowaPianoSample(
        "Piano.mf.B6.aiff",
        "B6",
        "mf",
        2174454,
        "07a70813dcd0394760bc0d26d56fd4c03ea221e8fd09657516e500d7ade8a287",
    ),
    IowaPianoSample(
        "Piano.mf.Ab7.aiff",
        "G#7",
        "mf",
        1508122,
        "42b311efa851359c867cb6774ead28a0a11a04bdd4deb4fde5fb3f8fe5ac6eb0",
    ),
    IowaPianoSample(
        "Piano.mf.C8.aiff",
        "C8",
        "mf",
        1960138,
        "4b32b00da510fc38359a98061b99334acb4d53b39d7fd0413d26ee9fed5034ef",
    ),
    IowaPianoSample(
        "Piano.pp.Bb0.aiff",
        "A#0",
        "pp",
        6329722,
        "c13a73ef311e30e21bc615641529f485482d212a3c6f250bb45e1ffbbaef0762",
    ),
    IowaPianoSample(
        "Piano.pp.G1.aiff",
        "G1",
        "pp",
        8707866,
        "625304914a9a420ef19e1738ff2c9a3d4b3cda23b37c8ef509e1a3cbfcaf9518",
    ),
    IowaPianoSample(
        "Piano.pp.E2.aiff",
        "E2",
        "pp",
        7380262,
        "fd7b813660275ba81b1b0cfb1a681c671fe2cfe2bbe8fdf61b266d9cbeff5aa7",
    ),
    IowaPianoSample(
        "Piano.pp.Db3.aiff",
        "C#3",
        "pp",
        5134818,
        "37f6d80b92f752fba7038e3951d259fb13d20ee6a7fad7458dff2185f3422ff9",
    ),
    IowaPianoSample(
        "Piano.pp.Bb3.aiff",
        "A#3",
        "pp",
        6053438,
        "097e6fe88ba65bfcb83ab1b5c863cf66760a469ad66dfaff8c601ea71ee35cf7",
    ),
    IowaPianoSample(
        "Piano.pp.G4.aiff",
        "G4",
        "pp",
        4506022,
        "b791b4ee88662169f6b5b33e0fc278a7159a4aa9b3f25af3301af1687f10be90",
    ),
    IowaPianoSample(
        "Piano.pp.E5.aiff",
        "E5",
        "pp",
        3870710,
        "088aa62ec98beb251fa89483bc1b6336b7aa2a5575f6aa2a0bc5700f17f1f1a3",
    ),
    IowaPianoSample(
        "Piano.pp.Db6.aiff",
        "C#6",
        "pp",
        2383442,
        "fd30db38ec1ba1be2f7f46789547bc56c23d0b998c3542d8487817ea1293aa3b",
    ),
    IowaPianoSample(
        "Piano.pp.Bb6.aiff",
        "A#6",
        "pp",
        1570650,
        "238a36904d049774136244dc82cedd6c1e26bf678ec80c1b4e9870b87548b4a8",
    ),
    IowaPianoSample(
        "Piano.pp.G7.aiff",
        "G7",
        "pp",
        1502882,
        "e09a6701027eaa01c49894f665ea560e99fd59dda74401a9416e2e65b746d6d7",
    ),
    IowaPianoSample(
        "Piano.pp.C8.aiff",
        "C8",
        "pp",
        1188262,
        "7455c023a74f26e6feb71616b94253fc1cad98529b365aca791b41794589e942",
    ),
)


def source_url(sample: IowaPianoSample) -> str:
    """Return a URL safe for spaces while retaining a readable filename."""
    return f"{quote(SOURCE_DIRECTORY_URL, safe=':/')}/{quote(sample.filename)}"
