"""A throw-away key for the update tests (never used for a release — that key is not in the repository).
use() makes core/update_sign.py trust it inside the test process; sign() makes an update.sig."""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
from core import update_sign                                                          # noqa: E402
import sign_update                                                                    # noqa: E402

N = int(
    "9f95c97e9b6ef4c825f8949bc0a86aad06138f59df7a022784fa51dc6243b6716d90a62b9bb869561ac589df5bffcf7d"
    "42e188d8aec212885b512cdf81c6faa67161c01f5fe10d36500d963b8fb2ea357936acd30d45ab25dfe78dfa32c2fe54"
    "d67d24bb90fcd5ce11589acf68fc2242e0ec7b2c098f79f07b3eb8c3f0eb4815b02036ce5d4de58675e414af8e48c079"
    "220f202a1f0157652b9d69286e99b01d75a0f990b69403bd6fec05f53085aa6b3060f6047f4fd365896c419e8fc7fb1a"
    "444b3027a60c824e85b48db0aa122e2f392a5ef8b7c89fc5f7a1f93056d7d7921c4de51c24af93edea1b26904686e197"
    "60e589fb745d4bfd6520136519922be9", 16)
D = int(
    "1ed307d5c9f567428c530a21562d31adb4a6c28c517b7794653dbf376fa389f1e42a89c392932430302b9d088f9f4701"
    "f83bd2a59d31249dec9ad95807f12f28f1c2e27682468364224252ea5e44935de61e86c89d4a5501e925b3697309f1a6"
    "36bd25588ac0cb6b6a33a5c8ba368e9cec6516702dc890d26a7bcaf9cde72447a8702fcc48da0e5055658ec626ddac3b"
    "6e6110998b81a79861fc09c944daa5f5fe04345f1451e5422f1b9cd9e1928b1e10a9ef505013db0e4ed5e547a531ee42"
    "0643013e4064693b67078819d37f3c0aadf567bf09758e115085b0fa2e0ebd03c3e87b1f98c249178c5bc4e9cea733e5"
    "2a20291f46c5e614c0bfa394ed665c1", 16)


def use():
    update_sign.PUBLIC_N = N


def sign(files: dict) -> str:
    """update.sig for {relative path: content as bytes} (with build.json)."""
    return sign_update.make(files, N, D)
