"""
Shared networking protocol for the Networked Quiz Game.

Messages are JSON objects, newline-delimited, sent over TCP.
Each message has a "type" field plus a payload of extra fields.

Client -> Server:
    join            {"type": "join", "name": str}
    answer          {"type": "answer", "choice": "A"/"B"/"C"/"D"}

Server -> Client:
    welcome         {"type": "welcome", "player_id": str}
    lobby_update    {"type": "lobby_update", "players": [str, ...]}
    countdown       {"type": "countdown", "seconds": int}
    question        {"type": "question", "index": int, "total": int,
                      "text": str, "choices": {"A":..,"B":..,"C":..,"D":..},
                      "time_limit": int}
    tick            {"type": "tick", "remaining": int}
    reveal          {"type": "reveal", "correct": "A", "your_answer": "B"/None,
                      "points_earned": int, "scores": {name: score, ...}}
    game_over       {"type": "game_over", "scores": {name: score, ...}}
    error           {"type": "error", "message": str}
"""

import json
import socket

ENCODING = "utf-8"
DELIMITER = b"\n"
DEFAULT_PORT = 5555
BUFFER_SIZE = 4096


def encode_message(msg: dict) -> bytes:
    """Serialize a dict message into newline-delimited JSON bytes."""
    return (json.dumps(msg) + "\n").encode(ENCODING)


def decode_messages(buffer: bytes):
    """
    Parse zero or more complete newline-delimited JSON messages from a buffer.
    Returns (list_of_dicts, remaining_partial_buffer).
    """
    messages = []
    while DELIMITER in buffer:
        line, buffer = buffer.split(DELIMITER, 1)
        line = line.strip()
        if not line:
            continue
        try:
            messages.append(json.loads(line.decode(ENCODING)))
        except (json.JSONDecodeError, UnicodeDecodeError):
            continue
    return messages, buffer


def send_json(sock: socket.socket, msg: dict) -> None:
    """Send a dict as a newline-delimited JSON message on a socket."""
    sock.sendall(encode_message(msg))
