"""Enforce the loopback-only guest and the packaged wallet network contract."""

import json
import os
from pathlib import Path
import socket
import sys


RPC = 38081
HOST = "127.0.0.1"
MAX_BODY = 65536


class Rejected(Exception):
    """Only fixed, non-sensitive diagnostics may be exposed to CI."""


def decode(data):
    def unique(fields):
        obj = dict(fields)
        if len(obj) != len(fields):
            raise Rejected("Duplicate RPC field")
        return obj

    try:
        obj = json.loads(data, object_pairs_hook=unique)
    except (ValueError, RecursionError):
        raise Rejected("Malformed RPC JSON") from None
    if not isinstance(obj, dict):
        raise Rejected("Expected an RPC object")
    return obj


def check_info(status, body, wrapped=False):
    """Apply the same identity checks as wallet.cpp and require a live tip."""
    if status != 200 or len(body) > MAX_BODY:
        raise Rejected("Unexpected HTTP status or response size")
    data = decode(body)
    if wrapped:
        data = data.get("result")
    if not (isinstance(data, dict) and data.get("status") == "OK"
            and data.get("nettype") == "stagenet" and data.get("stagenet") is True
            and data.get("mainnet") is False and data.get("testnet") is False):
        raise Rejected("Missing or conflicting stagenet identity")
    if (data.get("synchronized") is not True or data.get("offline", False) is not False
            or type(data.get("height")) is not int or data["height"] <= 1):
        raise Rejected("Expected a synchronized public stagenet node")
    return data["height"]


def _private_stack():
    if Path("/.dockerenv").is_file():
        return True
    # WSL may deny a non-root user access to PID 1's namespace. The privileged
    # launcher compares it before setuid and passes the new namespace inode.
    proof = os.environ.get("CROSS_UNSHARED_NETNS")
    if proof:
        return proof == os.readlink("/proc/self/ns/net")
    return not os.path.samefile("/proc/self/ns/net", "/proc/1/ns/net")


def _check_isolation():
    if (sys.platform != "linux" or os.geteuid() == 0
            or {name for _, name in socket.if_nameindex()} != {"lo"}
            or not _private_stack()):
        raise Rejected("Run unprivileged in a fresh Linux network namespace with only lo")
