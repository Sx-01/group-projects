"""
Minimal, dependency-free WebSocket + tiny static-page server (RFC 6455).

This lets a browser-based client join the exact same game as the desktop
TCP client — no extra pip packages required. It only implements what the
quiz game needs: the opening handshake, one text frame per message, and
basic ping/pong/close handling. Fragmented frames are not supported (not
needed for our small JSON messages).

The same port also serves the Buzz Arena web page itself over plain HTTP
(any request that isn't a WebSocket upgrade), so players can join with a
single link like ``http://<host-ip>:<port>/`` instead of needing a copy
of the HTML file.

A WSSocket wraps a raw, already-accepted `socket.socket` so it can be
passed anywhere the rest of the codebase expects a plain socket: it
exposes `.sendall(bytes)`, `.recv(bufsize)`, and `.close()`.
"""

import base64
import hashlib
import socket

_WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
_MAX_HANDSHAKE_BYTES = 8192


def _recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = b""
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            return b""
        buf += chunk
    return buf


def _header(request_bytes: bytes, name: str):
    text = request_bytes.decode("utf-8", errors="ignore")
    prefix = name.lower() + ":"
    for line in text.split("\r\n"):
        if line.lower().startswith(prefix):
            return line.split(":", 1)[1].strip()
    return None


def read_request_head(raw_sock: socket.socket) -> bytes:
    """Read one HTTP request's headers (up to the blank line)."""
    data = b""
    while b"\r\n\r\n" not in data:
        chunk = raw_sock.recv(2048)
        if not chunk:
            return b""
        data += chunk
        if len(data) > _MAX_HANDSHAKE_BYTES:
            return b""
    return data


def is_websocket_upgrade(request_bytes: bytes) -> bool:
    return _header(request_bytes, "Upgrade") is not None and \
        (_header(request_bytes, "Upgrade") or "").lower() == "websocket"


def send_handshake_response(raw_sock: socket.socket, request_bytes: bytes) -> bool:
    """Reply to an already-read WebSocket upgrade request with a 101."""
    key = _header(request_bytes, "Sec-WebSocket-Key")
    if not key:
        return False
    accept = base64.b64encode(
        hashlib.sha1((key + _WS_GUID).encode()).digest()
    ).decode()
    response = (
        "HTTP/1.1 101 Switching Protocols\r\n"
        "Upgrade: websocket\r\n"
        "Connection: Upgrade\r\n"
        f"Sec-WebSocket-Accept: {accept}\r\n"
        "\r\n"
    )
    raw_sock.sendall(response.encode())
    return True


def send_http_page(raw_sock: socket.socket, html_bytes: bytes) -> None:
    """Reply to a plain (non-upgrade) GET with the web client page."""
    header = (
        "HTTP/1.1 200 OK\r\n"
        "Content-Type: text/html; charset=utf-8\r\n"
        f"Content-Length: {len(html_bytes)}\r\n"
        "Connection: close\r\n"
        "\r\n"
    ).encode()
    try:
        raw_sock.sendall(header + html_bytes)
    except OSError:
        pass


def perform_handshake(raw_sock: socket.socket) -> bool:
    """Back-compat helper: read a request and complete a WS handshake."""
    data = read_request_head(raw_sock)
    if not data:
        return False
    return send_handshake_response(raw_sock, data)


def _encode_frame(opcode: int, payload: bytes) -> bytes:
    header = bytearray()
    header.append(0x80 | opcode)  # FIN=1, no extensions
    length = len(payload)
    if length <= 125:
        header.append(length)
    elif length <= 0xFFFF:
        header.append(126)
        header += length.to_bytes(2, "big")
    else:
        header.append(127)
        header += length.to_bytes(8, "big")
    return bytes(header) + payload


class WSSocket:
    """Adapts an accepted, handshaken WebSocket connection to look like a
    plain blocking socket (sendall/recv/close), so the existing Player /
    QuizServer code can use it without any changes."""

    OP_TEXT = 0x1
    OP_CLOSE = 0x8
    OP_PING = 0x9
    OP_PONG = 0xA

    def __init__(self, raw_sock: socket.socket):
        self.raw = raw_sock

    def sendall(self, data: bytes) -> None:
        self.raw.sendall(_encode_frame(self.OP_TEXT, data))

    def recv(self, bufsize: int = 4096) -> bytes:  # noqa: ARG002 (kept for API parity)
        while True:
            header = _recv_exact(self.raw, 2)
            if len(header) < 2:
                return b""
            b1, b2 = header[0], header[1]
            opcode = b1 & 0x0F
            masked = bool(b2 & 0x80)
            length = b2 & 0x7F

            if length == 126:
                ext = _recv_exact(self.raw, 2)
                if len(ext) < 2:
                    return b""
                length = int.from_bytes(ext, "big")
            elif length == 127:
                ext = _recv_exact(self.raw, 8)
                if len(ext) < 8:
                    return b""
                length = int.from_bytes(ext, "big")

            mask_key = b""
            if masked:
                mask_key = _recv_exact(self.raw, 4)
                if len(mask_key) < 4:
                    return b""

            payload = _recv_exact(self.raw, length) if length else b""
            if masked and payload:
                payload = bytes(
                    byte ^ mask_key[i % 4] for i, byte in enumerate(payload)
                )

            if opcode == self.OP_CLOSE:
                return b""
            if opcode == self.OP_PING:
                try:
                    self.raw.sendall(_encode_frame(self.OP_PONG, payload))
                except OSError:
                    return b""
                continue
            if opcode == self.OP_PONG:
                continue
            # Text (0x1) or binary (0x2) data frame — this is a message.
            return payload

    def close(self) -> None:
        try:
            self.raw.sendall(_encode_frame(self.OP_CLOSE, b""))
        except OSError:
            pass
        try:
            self.raw.close()
        except OSError:
            pass
