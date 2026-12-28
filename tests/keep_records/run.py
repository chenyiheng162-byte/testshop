#!/usr/bin/env python3
"""Offline test compiling real neroshop SQLite, KeyMapper, protobuf_process, Node, Cart,
Seller, User, and ValueLoader code to reproduce and verify keep-records behavior.
Usage: python3 tests/keep_records/run.py
"""
import pathlib
import re
import shutil
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
REPO = HERE.parent.parent
WORK = HERE / ".build"
WORK.mkdir(parents=True, exist_ok=True)


def extract_functions(path: pathlib.Path, signatures: list[str]) -> str:
    src = path.read_text()
    chunks = []
    close_re = re.compile(r"^\}[ \t]*$", re.MULTILINE)
    for sig in signatures:
        needle = "\n" + sig
        i = src.find(needle)
        if i < 0:
            raise RuntimeError(f"Could not find {sig!r} in {path}")
        m = close_re.search(src, i + len(needle))
        if not m:
            raise RuntimeError(f"Could not find closing brace for {sig!r} in {path}")
        chunks.append(src[i : m.end()] + "\n")
    return "\n".join(chunks)


def main() -> int:
    # 1. Extract real Node methods from src/core/protocol/p2p/node.cpp
    node_cpp = REPO / "src/core/protocol/p2p/node.cpp"
    node_src = node_cpp.read_text()
    node_sigs = [
        "bool Node::put(",
        "bool Node::store(",
        "std::string Node::get(",
        "bool Node::remove(",
        "bool Node::remove_all(",
        "void Node::map(",
        "bool Node::set(",
        "void Node::add_provider(",
        "void Node::remove_providers(",
        "void Node::remove_provider(",
        "std::deque<Peer> Node::get_providers(",
        "std::string Node::send_get(",
        "std::deque<Peer> Node::send_get_providers(",
        "bool Node::validate(",
        "bool Node::validate_fields(",
        "void Node::expire(",
        "int Node::cache(",
        "std::string Node::get_cached(",
        "bool Node::has_key(",
        "bool Node::has_key_cached(",
        "bool Node::is_value_publishable(",
    ]
    # Include optional helper methods if present on the fixed branch.
    for opt in ["void Node::erase_local(", "bool Node::prune_if_stale("]:
        if "\n" + opt in node_src:
            node_sigs.insert(0, opt)

    if "std::string Node::get_local(" in node_src:
        node_sigs.append("std::string Node::get_local(")
    if "static bool is_misplaced(" in node_src:
        node_sigs[:0] = ["static bool is_order_or_message(", "static bool is_misplaced("]
    node_body = extract_functions(node_cpp, node_sigs)
    if "order_seal::is_shallow" in node_body:
        seal = REPO / "src/core/market/order_seal.cpp"
        node_body = ("namespace order_seal {\n" + extract_functions(seal, ["bool is_shallow("])
                     + "}\n" + node_body)
    # Speed up provider timeout in send_get from 5000ms to 20ms for fast deterministic tests.
    node_body = node_body.replace(
        "std::chrono::milliseconds(NEROSHOP_DHT_RECV_TIMEOUT)",
        "std::chrono::milliseconds(20)",
    )
    (WORK / "node_real.inc").write_text(node_body)

    # Exercise the production date parser without pulling in the Boost duration writer.
    timestamp = REPO / "src/core/tools/timestamp.cpp"
    dates = ["bool is_expired("]
    if "int age_in_days(" in timestamp.read_text():
        dates.extend(["time_t utc_to_unix_timestamp(", "int age_in_days("])
    (WORK / "timestamp_real.inc").write_text(extract_functions(timestamp, dates))

    # 2. Extract real Seller::delist_item and Seller::set_stock_quantity from seller.cpp
    seller_cpp = REPO / "src/core/market/seller.cpp"
    seller_body = extract_functions(
        seller_cpp,
        [
            "void Seller::delist_item(",
            "void Seller::set_stock_quantity(",
        ],
    )
    (WORK / "seller_real.inc").write_text(seller_body)

    # 3. Extract real User::rate_seller, User::rate_item, User::get_account_age from user.cpp
    user_cpp = REPO / "src/core/market/user.cpp"
    rating_result = "bool" if "bool User::rate_seller(" in user_cpp.read_text() else "void"
    user_body = extract_functions(
        user_cpp,
        [
            rating_result + " User::rate_seller(",
            rating_result + " User::rate_item(",
            "int User::get_account_age(",
        ],
    )
    (WORK / "user_real.inc").write_text(user_body)

    # 4. Compile bundled SQLite3 with FTS5 (cached in WORK)
    sqlite_o = WORK / "sqlite3.o"
    if not sqlite_o.exists():
        subprocess.check_call(
            [
                "cc",
                "-c",
                "-O2",
                "-DSQLITE_ENABLE_FTS5",
                str(REPO / "external/sqlite/sqlite3.c"),
                "-o",
                str(sqlite_o),
            ]
        )

    # 5. Compile real core + test sources
    has_get_value = (REPO / "src/core/protocol/transport/get_value.hpp").exists()
    common_flags = [
        "-std=c++17",
        "-O1",
        "-w",
        "-DNEROSHOP_USE_PROTOBUF",
        "-DFMT_HEADER_ONLY",
        f"-I{WORK}",
        f"-I{REPO / 'external/sqlite'}",
        f"-I{REPO / 'external/json/include'}",
        f"-I{REPO / 'external/fmt/include'}",
        f"-I{REPO / 'external/stduuid/include'}",
        f"-I{REPO / 'external/stduuid'}",
        f"-I{REPO / 'external/subprocess.h'}",
        f"-include",
        str(HERE / "proto_shim.hpp"),
    ]
    if "static Node* instance;" in node_cpp.with_suffix(".hpp").read_text():
        common_flags.append("-DHAS_NODE_INSTANCE")
    common_flags.append("-DRATING_RESULT=" + rating_result)
    if has_get_value:
        common_flags.append("-DHAS_GET_VALUE_HPP")

    exe = WORK / "keep_records_test"
    cmd = (
        ["c++"]
        + common_flags
        + [
            str(HERE / "keep_records_test.cpp"),
            str(REPO / "src/core/database/sqlite3/sqlite3.cpp"),
            str(REPO / "src/core/protocol/p2p/key_mapper.cpp"),
            str(REPO / "src/core/protocol/rpc/protobuf.cpp"),
            str(REPO / "src/core/market/cart.cpp"),
            str(REPO / "src/gui/value_loader.cpp"),
            str(sqlite_o),
            "-lpthread",
            "-o",
            str(exe),
        ]
    )
    subprocess.check_call(cmd)
    return subprocess.call([str(exe)])


if __name__ == "__main__":
    sys.exit(main())
