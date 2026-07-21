#!/usr/bin/env python3
"""
Battle of Wits — Server (Host)

Run on the host PC with a GUI window:
    python server.py

Run headless in the terminal instead (no window, no tkinter needed):
    python server.py --cli
    python server.py --cli --port 5555 --min-players 2 --questions 8 --time 15

Opens a GUI (or terminal prompt in --cli mode) where you can set port /
players / questions, see your LAN IP, watch players join, and start the
competition. Clients on other PCs connect with that IP and port.
"""

import argparse
import socket
import sys
import threading
import time
import queue
from pathlib import Path

from protocol import send_json, decode_messages, DEFAULT_PORT, BUFFER_SIZE
from questions import get_questions
from ws_protocol import (
    WSSocket,
    read_request_head,
    is_websocket_upgrade,
    send_handshake_response,
    send_http_page,
)

LOCK = threading.Lock()

_WEB_CLIENT_PATH = Path(__file__).resolve().parent / "Client" / "web_client.html"


def _load_web_client_html() -> bytes:
    try:
        return _WEB_CLIENT_PATH.read_bytes()
    except OSError:
        return (
            b"<h1>Buzz Arena page not found</h1>"
            b"<p>Client/web_client.html is missing from the server's folder.</p>"
        )


def get_local_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return "127.0.0.1"


class Player:
    def __init__(self, conn, addr, player_id):
        self.conn = conn
        self.addr = addr
        self.id = player_id
        self.name = f"Player-{player_id}"
        self.score = 0
        self.connected = True
        self.buffer = b""
        self.current_answer = None
        self.answer_time = None

    def send(self, msg):
        if not self.connected:
            return
        try:
            send_json(self.conn, msg)
        except (BrokenPipeError, OSError, ConnectionResetError):
            self.connected = False


class QuizServer:
    def __init__(self, host="0.0.0.0", port=DEFAULT_PORT, min_players=2,
                 num_questions=8, time_limit=15, ui_queue=None, ws_port=None):
        self.host = host
        self.port = port
        self.ws_port = ws_port if ws_port is not None else port + 1
        self.min_players = min_players
        self.num_questions = num_questions
        self.time_limit = time_limit
        self.ui_queue = ui_queue or queue.Queue()

        self.server_socket = None
        self.ws_server_socket = None
        self.players = {}
        self._next_id = 1
        self.game_started = False
        self._running = False
        self._manual_start = threading.Event()
        self.questions = []

    def log(self, text):
        self.ui_queue.put(("log", text))

    def notify_lobby(self):
        with LOCK:
            names = [p.name for p in self.players.values() if p.connected]
        self.ui_queue.put(("lobby", names))
        self._broadcast({"type": "lobby_update", "players": names})

    def start_listening(self):
        self.server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.server_socket.bind((self.host, self.port))
        self.server_socket.listen(10)
        self.server_socket.settimeout(1.0)
        self._running = True
        threading.Thread(target=self._accept_loop, daemon=True).start()
        threading.Thread(target=self._game_controller, daemon=True).start()
        self.log(f"Server listening on port {self.port}")
        self.log(f"Share this IP with players: {get_local_ip()}")

        self.ws_server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.ws_server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.ws_server_socket.bind((self.host, self.ws_port))
        self.ws_server_socket.listen(10)
        self.ws_server_socket.settimeout(1.0)
        self._web_client_html = _load_web_client_html()
        threading.Thread(target=self._accept_ws_loop, daemon=True).start()
        self.log(f"Web players — share this link: http://{get_local_ip()}:{self.ws_port}/")

    def stop(self):
        self._running = False
        self._manual_start.set()
        if self.server_socket:
            try:
                self.server_socket.close()
            except OSError:
                pass
        if self.ws_server_socket:
            try:
                self.ws_server_socket.close()
            except OSError:
                pass

    def request_start(self):
        """Called when the host clicks Start Game."""
        with LOCK:
            count = len([p for p in self.players.values() if p.connected])
        if count < 1:
            self.log("Need at least 1 connected player to start.")
            return False
        self._manual_start.set()
        return True

    def _accept_loop(self):
        while self._running:
            try:
                conn, addr = self.server_socket.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            threading.Thread(
                target=self._handle_client, args=(conn, addr), daemon=True
            ).start()

    def _accept_ws_loop(self):
        while self._running:
            try:
                conn, addr = self.ws_server_socket.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            threading.Thread(
                target=self._handle_ws_client, args=(conn, addr), daemon=True
            ).start()

    def _handle_ws_client(self, raw_conn, addr):
        raw_conn.settimeout(10)
        try:
            request = read_request_head(raw_conn)
            if not request:
                raw_conn.close()
                return

            if not is_websocket_upgrade(request):
                # Plain browser GET — serve the Buzz Arena page itself, so
                # players can join with just a link (no file to copy).
                send_http_page(raw_conn, self._web_client_html)
                raw_conn.close()
                return

            ok = send_handshake_response(raw_conn, request)
        except OSError:
            ok = False

        if not ok:
            try:
                raw_conn.close()
            except OSError:
                pass
            return
        raw_conn.settimeout(None)
        # Same Player / message handling as a TCP client — WSSocket makes
        # the WebSocket connection look like a plain blocking socket.
        self._handle_client(WSSocket(raw_conn), addr)

    def _handle_client(self, conn, addr):
        with LOCK:
            if self.game_started:
                try:
                    send_json(conn, {
                        "type": "error",
                        "message": "Game already in progress. Try again later.",
                    })
                except OSError:
                    pass
                conn.close()
                return
            player_id = str(self._next_id)
            self._next_id += 1
            player = Player(conn, addr, player_id)
            self.players[player_id] = player

        player.send({"type": "welcome", "player_id": player_id})
        self.log(f"Connected: {addr} (id {player_id})")

        try:
            while self._running and player.connected:
                data = conn.recv(BUFFER_SIZE)
                if not data:
                    break
                player.buffer += data
                messages, player.buffer = decode_messages(player.buffer)
                for msg in messages:
                    self._process_message(player, msg)
        except (ConnectionResetError, OSError):
            pass
        finally:
            with LOCK:
                player.connected = False
                name = player.name
            self.log(f"Disconnected: {name} ({addr})")
            if not self.game_started:
                self.notify_lobby()

    def _process_message(self, player, msg):
        mtype = msg.get("type")
        if mtype == "join":
            name = str(msg.get("name", "")).strip()[:20] or f"Player-{player.id}"
            with LOCK:
                existing = {p.name for p in self.players.values() if p.id != player.id}
                base = name
                n = 2
                while name in existing:
                    name = f"{base}{n}"
                    n += 1
                player.name = name
            self.log(f"Player joined as '{player.name}'")
            self.notify_lobby()
        elif mtype == "answer":
            choice = msg.get("choice")
            if choice in ("A", "B", "C", "D") and player.current_answer is None:
                player.current_answer = choice
                player.answer_time = time.time()

    def _broadcast(self, msg):
        for p in list(self.players.values()):
            if p.connected:
                p.send(msg)

    def _game_controller(self):
        # Wait until host starts (or auto-start when enough players)
        while self._running and not self._manual_start.is_set():
            with LOCK:
                count = len([p for p in self.players.values() if p.connected])
            if count >= self.min_players:
                self.log(f"{count} players ready — auto-starting in a moment...")
                self._manual_start.set()
                break
            time.sleep(0.4)

        if not self._running:
            return

        # Give late joiners a short window, then countdown
        time.sleep(1)
        for sec in (5, 4, 3, 2, 1):
            if not self._running:
                return
            self._broadcast({"type": "countdown", "seconds": sec})
            self.log(f"Game starts in {sec}...")
            time.sleep(1)

        self._run_game()

    def _run_game(self):
        with LOCK:
            self.game_started = True
            self.questions = get_questions(self.num_questions)

        total = len(self.questions)
        self.log(f"Game started with {total} questions.")
        self.ui_queue.put(("status", "In progress"))

        for index, q in enumerate(self.questions, start=1):
            if not self._running:
                return
            self._run_round(index, total, q)

        self._end_game()

    def _run_round(self, index, total, q):
        with LOCK:
            for p in self.players.values():
                p.current_answer = None
                p.answer_time = None

        self.log(f"Q{index}/{total}: {q['text']}")
        round_start = time.time()
        self._broadcast({
            "type": "question",
            "index": index,
            "total": total,
            "text": q["text"],
            "choices": q["choices"],
            "time_limit": self.time_limit,
        })

        for remaining in range(self.time_limit, 0, -1):
            if not self._running:
                return
            self._broadcast({"type": "tick", "remaining": remaining})
            time.sleep(1)
            with LOCK:
                connected = [p for p in self.players.values() if p.connected]
                all_answered = connected and all(
                    p.current_answer is not None for p in connected
                )
            if all_answered:
                break

        correct = q["correct"]
        with LOCK:
            for p in self.players.values():
                if not p.connected:
                    continue
                if p.current_answer == correct:
                    elapsed = (p.answer_time - round_start) if p.answer_time else self.time_limit
                    elapsed = max(0.0, min(elapsed, float(self.time_limit)))
                    speed_bonus = int(5 * (1 - elapsed / self.time_limit))
                    points = 5 + speed_bonus
                else:
                    points = 0
                p.score += points
                p.send({
                    "type": "reveal",
                    "correct": correct,
                    "your_answer": p.current_answer,
                    "points_earned": points,
                    "scores": self._scores_snapshot(),
                })

        self.log(f"Correct answer: {correct}")
        self.ui_queue.put(("scores", self._scores_snapshot()))
        time.sleep(3)

    def _scores_snapshot(self):
        return {p.name: p.score for p in self.players.values()}

    def _end_game(self):
        scores = self._scores_snapshot()
        self._broadcast({"type": "game_over", "scores": scores})
        self.ui_queue.put(("scores", scores))
        self.ui_queue.put(("status", "Finished"))
        if scores:
            top_score = max(scores.values())
            leaders = [n for n, s in scores.items() if s == top_score]
            self.log("=" * 40)
            if top_score == 0:
                self.log("GAME OVER — Nobody scored. No winner this round.")
            elif len(leaders) > 1:
                self.log(f"GAME OVER — Tie between {', '.join(leaders)} ({top_score} pts each)")
            else:
                self.log(f"GAME OVER — Winner: {leaders[0]} ({top_score} pts)")
            for name, score in sorted(scores.items(), key=lambda kv: -kv[1]):
                self.log(f"  {name}: {score}")
            self.log("=" * 40)
        else:
            self.log("GAME OVER — no scores.")


class ServerApp:
    COLORS = {
        "bg": "#0f2744",
        "panel": "#163a5f",
        "accent": "#2ec4b6",
        "text": "#f4f7fb",
        "muted": "#9db4ce",
        "danger": "#e63946",
        "ok": "#52b788",
    }

    def __init__(self):
        # Imported lazily so --cli mode works on machines without tkinter.
        import tkinter as tk
        from tkinter import messagebox, scrolledtext
        self._tk = tk
        self._messagebox = messagebox
        self._scrolledtext = scrolledtext

        self.root = tk.Tk()
        self.root.title("Battle of Wits — Host Server")
        self.root.geometry("720x560")
        self.root.minsize(640, 480)
        self.root.configure(bg=self.COLORS["bg"])

        self.ui_queue = queue.Queue()
        self.server = None
        self._build_ui()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.after(150, self._poll_queue)

    def _build_ui(self):
        tk = self._tk
        scrolledtext = self._scrolledtext
        c = self.COLORS
        top = tk.Frame(self.root, bg=c["bg"], padx=16, pady=12)
        top.pack(fill="x")

        tk.Label(
            top, text="BATTLE OF WITS",
            font=("Segoe UI", 20, "bold"), fg=c["accent"], bg=c["bg"],
        ).pack(anchor="w")
        tk.Label(
            top, text="Host Server  ·  Group 9",
            font=("Segoe UI", 11), fg=c["muted"], bg=c["bg"],
        ).pack(anchor="w")

        settings = tk.LabelFrame(
            self.root, text=" Server Settings ", font=("Segoe UI", 10, "bold"),
            fg=c["text"], bg=c["panel"], padx=12, pady=10,
        )
        settings.pack(fill="x", padx=16, pady=(4, 8))

        row = tk.Frame(settings, bg=c["panel"])
        row.pack(fill="x")

        self.port_var = tk.StringVar(value=str(DEFAULT_PORT))
        self.players_var = tk.StringVar(value="2")
        self.questions_var = tk.StringVar(value="8")
        self.time_var = tk.StringVar(value="15")

        for label, var, width in (
            ("Port", self.port_var, 8),
            ("Min players (auto-start)", self.players_var, 6),
            ("Questions", self.questions_var, 6),
            ("Seconds / Q", self.time_var, 6),
        ):
            box = tk.Frame(row, bg=c["panel"])
            box.pack(side="left", padx=(0, 14))
            tk.Label(box, text=label, fg=c["muted"], bg=c["panel"],
                     font=("Segoe UI", 9)).pack(anchor="w")
            tk.Entry(box, textvariable=var, width=width, font=("Segoe UI", 11)).pack()

        info = tk.Frame(self.root, bg=c["bg"], padx=16)
        info.pack(fill="x")

        self.ip_label = tk.Label(
            info, text=f"Your LAN IP:  {get_local_ip()}",
            font=("Consolas", 12, "bold"), fg=c["accent"], bg=c["bg"],
        )
        self.ip_label.pack(anchor="w")

        self.status_label = tk.Label(
            info, text="Status: Idle",
            font=("Segoe UI", 10), fg=c["muted"], bg=c["bg"],
        )
        self.status_label.pack(anchor="w", pady=(2, 6))

        btns = tk.Frame(self.root, bg=c["bg"], padx=16)
        btns.pack(fill="x")

        self.start_listen_btn = tk.Button(
            btns, text="Start Listening", font=("Segoe UI", 11, "bold"),
            bg=c["accent"], fg="#083b36", relief="flat", padx=14, pady=8,
            command=self._start_listening,
        )
        self.start_listen_btn.pack(side="left", padx=(0, 8))

        self.start_game_btn = tk.Button(
            btns, text="Start Game Now", font=("Segoe UI", 11, "bold"),
            bg=c["ok"], fg="#062b1d", relief="flat", padx=14, pady=8,
            state="disabled", command=self._start_game,
        )
        self.start_game_btn.pack(side="left")

        mid = tk.Frame(self.root, bg=c["bg"], padx=16, pady=8)
        mid.pack(fill="both", expand=True)

        left = tk.LabelFrame(
            mid, text=" Connected Players ", font=("Segoe UI", 10, "bold"),
            fg=c["text"], bg=c["panel"],
        )
        left.pack(side="left", fill="both", expand=False, padx=(0, 8))
        self.player_list = tk.Listbox(
            left, font=("Segoe UI", 11), bg="#0c223b", fg=c["text"],
            selectbackground=c["accent"], height=8, width=28, relief="flat",
        )
        self.player_list.pack(fill="both", expand=True, padx=8, pady=8)

        right = tk.LabelFrame(
            mid, text=" Scores ", font=("Segoe UI", 10, "bold"),
            fg=c["text"], bg=c["panel"],
        )
        right.pack(side="left", fill="both", expand=True)
        self.score_list = tk.Listbox(
            right, font=("Consolas", 11), bg="#0c223b", fg=c["text"],
            selectbackground=c["accent"], height=8, relief="flat",
        )
        self.score_list.pack(fill="both", expand=True, padx=8, pady=8)

        log_frame = tk.LabelFrame(
            self.root, text=" Server Log ", font=("Segoe UI", 10, "bold"),
            fg=c["text"], bg=c["panel"],
        )
        log_frame.pack(fill="both", expand=True, padx=16, pady=(0, 16))
        self.log_box = scrolledtext.ScrolledText(
            log_frame, height=8, font=("Consolas", 10),
            bg="#0c223b", fg=c["text"], insertbackground=c["text"],
            relief="flat", state="disabled",
        )
        self.log_box.pack(fill="both", expand=True, padx=8, pady=8)

    def _append_log(self, text):
        self.log_box.configure(state="normal")
        self.log_box.insert("end", text + "\n")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    def _start_listening(self):
        messagebox = self._messagebox
        try:
            port = int(self.port_var.get().strip())
            min_players = int(self.players_var.get().strip())
            num_questions = int(self.questions_var.get().strip())
            time_limit = int(self.time_var.get().strip())
        except ValueError:
            messagebox.showerror("Invalid settings", "Port, players, questions, and time must be numbers.")
            return

        if self.server is not None:
            return

        self.server = QuizServer(
            port=port,
            min_players=max(1, min_players),
            num_questions=max(1, num_questions),
            time_limit=max(5, time_limit),
            ui_queue=self.ui_queue,
        )
        try:
            self.server.start_listening()
        except OSError as e:
            messagebox.showerror("Could not start", str(e))
            self.server = None
            return

        self.start_listen_btn.configure(state="disabled")
        self.start_game_btn.configure(state="normal")
        self.status_label.configure(text="Status: Listening for players")
        self.ip_label.configure(
            text=f"Desktop clients — IP: {get_local_ip()}  Port: {port}   |   "
                 f"Web players — open: http://{get_local_ip()}:{self.server.ws_port}/"
        )

    def _start_game(self):
        if self.server and self.server.request_start():
            self.start_game_btn.configure(state="disabled")
            self.status_label.configure(text="Status: Starting...")

    def _poll_queue(self):
        try:
            while True:
                kind, payload = self.ui_queue.get_nowait()
                if kind == "log":
                    self._append_log(payload)
                elif kind == "lobby":
                    self.player_list.delete(0, "end")
                    for name in payload:
                        self.player_list.insert("end", f"  {name}")
                elif kind == "scores":
                    self.score_list.delete(0, "end")
                    ranked = sorted(payload.items(), key=lambda kv: -kv[1])
                    for i, (name, score) in enumerate(ranked, start=1):
                        self.score_list.insert("end", f"  {i}. {name:<18} {score}")
                elif kind == "status":
                    self.status_label.configure(text=f"Status: {payload}")
        except queue.Empty:
            pass
        self.root.after(150, self._poll_queue)

    def _on_close(self):
        if self.server:
            self.server.stop()
        self.root.destroy()

    def run(self):
        self.root.mainloop()


class ServerCLI:
    """Headless terminal version of ServerApp — same QuizServer, no tkinter."""

    def __init__(self, port, min_players, num_questions, time_limit):
        self.ui_queue = queue.Queue()
        self.server = QuizServer(
            port=port,
            min_players=max(1, min_players),
            num_questions=max(1, num_questions),
            time_limit=max(5, time_limit),
            ui_queue=self.ui_queue,
        )

    def _print_queue_forever(self):
        while True:
            kind, payload = self.ui_queue.get()
            if kind == "log":
                print(payload)
            elif kind == "lobby":
                names = ", ".join(payload) if payload else "(none yet)"
                print(f"[lobby] Connected players: {names}")
            elif kind == "scores":
                ranked = sorted(payload.items(), key=lambda kv: -kv[1])
                line = "  ".join(f"{name}: {score}" for name, score in ranked)
                print(f"[scores] {line}")
            elif kind == "status":
                print(f"[status] {payload}")

    def run(self):
        try:
            self.server.start_listening()
        except OSError as e:
            print(f"Could not start server: {e}")
            return

        print("=" * 40)
        print("  BATTLE OF WITS — Host Server (terminal mode)")
        print("=" * 40)
        print(f"Desktop client — IP: {get_local_ip()}   Port: {self.server.port}")
        print(f"Web players — just open this link in a browser: http://{get_local_ip()}:{self.server.ws_port}/")
        print("Players can now connect. Type 'start' to begin the game early,")
        print("or 'quit' to shut the server down. It auto-starts once "
              f"{self.server.min_players} player(s) have joined.\n")

        threading.Thread(target=self._print_queue_forever, daemon=True).start()

        try:
            while True:
                cmd = input("> ").strip().lower()
                if cmd in ("start", "s"):
                    if self.server.request_start():
                        print("Starting game...")
                elif cmd in ("quit", "q", "exit"):
                    break
                elif cmd:
                    print("Commands: 'start' to begin now, 'quit' to stop the server.")
        except (EOFError, KeyboardInterrupt):
            pass
        finally:
            print("Shutting down server...")
            self.server.stop()


def parse_args():
    parser = argparse.ArgumentParser(description="Battle of Wits — Server (Host)")
    parser.add_argument(
        "--cli", action="store_true",
        help="Run headless in the terminal instead of opening a GUI window.",
    )
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--min-players", type=int, default=2)
    parser.add_argument("--questions", type=int, default=8)
    parser.add_argument("--time", type=int, default=15, help="Seconds per question.")
    return parser.parse_args()


def main():
    args = parse_args()
    if args.cli:
        ServerCLI(
            port=args.port,
            min_players=args.min_players,
            num_questions=args.questions,
            time_limit=args.time,
        ).run()
        return

    try:
        ServerApp().run()
    except Exception as e:
        # No display / tkinter unavailable — fall back to terminal mode.
        print(f"Could not start GUI ({e}). Falling back to --cli mode.\n")
        ServerCLI(
            port=args.port,
            min_players=args.min_players,
            num_questions=args.questions,
            time_limit=args.time,
        ).run()


if __name__ == "__main__":
    main()
