"""Shared deployment key, named for its original use."""

import os

from cryptography.fernet import Fernet


def cipher():
    return Fernet(os.environ["OPENAI_STORAGE_KEY"])
