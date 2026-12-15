"""Patient-facing practice identity shared by voice, web, and SMS."""
import os

DEFAULT_PRACTICE_NAME = "Willow Creek Therapy"


def practice_name():
    return " ".join(os.environ.get("EMPATHRA_PRACTICE_NAME", "").split())[:80] or DEFAULT_PRACTICE_NAME
