#!/usr/bin/env python3
"""
Battle of Wits — Client (Player)

Run on each player's PC:
    python client.py

Enter your name + the host PC's IP and port, then compete in real time.
"""

import queue
import socket
import threading
import tkinter as tk
from tkinter import messagebox

from protocol import send_json, decode_messages, DEFAULT_PORT, BUFFER_SIZE


class NetworkClient:
    def __init__(self, host, port, incoming):
        self.host = host
        self.port = port
        self.incoming = incoming
        self.sock = None
        self._buffer = b""
        self._running = False

    def connect(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.settimeout(8)
        self.sock.connect((self.host, self.port))
        self.sock.settimeout(None)
        self._running = True
        threading.Thread(target=self._recv_loop, daemon=True).start()

    def _recv_loop(self):
        while self._running:
            try:
                data = self.sock.recv(BUFFER_SIZE)
            except OSError:
                break
            if not data:
                break
            self._buffer += data
            messages, self._buffer = decode_messages(self._buffer)
            for msg in messages:
                self.incoming.put(msg)
        self.incoming.put({"type": "_disconnected"})

    def send(self, msg):
        if self.sock:
            try:
                send_json(self.sock, msg)
            except OSError:
                pass

    def close(self):
        self._running = False
        if self.sock:
            try:
                self.sock.close()
            except OSError:
                pass


class QuizClientApp:
    COLORS = {
        "bg": "#101820",
        "panel": "#1c2b3a",
        "card": "#243447",
        "accent": "#f4a261",
        "accent2": "#2a9d8f",
        "text": "#f1faee",
        "muted": "#8da1b5",
        "danger": "#e76f51",
        "ok": "#2a9d8f",
        "a": "#e76f51",
        "b": "#e9c46a",
        "c": "#2a9d8f",
        "d": "#457b9d",
    }

    def __init__(self):
        self.root = tk.Tk()
        self.root.title("Battle of Wits — Player")
        self.root.geometry("760x580")
        self.root.minsize(680, 520)
        self.root.configure(bg=self.COLORS["bg"])

        self.incoming = queue.Queue()
        self.net = None
        self.my_name = "Player"
        self.my_score = 0
        self.answered = False
        self.choice_buttons = {}

        self.frames = {}
        self._build_join()
        self._build_lobby()
        self._build_game()
        self._build_reveal()
        self._build_end()
        self._show("join")

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.after(100, self._poll_incoming)

    # ------------------------------------------------------------------ #
    # Frame builders
    # ------------------------------------------------------------------ #
    def _show(self, name):
        for f in self.frames.values():
            f.pack_forget()
        self.frames[name].pack(fill="both", expand=True)

    def _build_join(self):
        c = self.COLORS
        frame = tk.Frame(self.root, bg=c["bg"], padx=24, pady=24)
        self.frames["join"] = frame

        card = tk.Frame(frame, bg=c["panel"], padx=32, pady=28)
        card.place(relx=0.5, rely=0.5, anchor="center")

        tk.Label(
            card, text="BATTLE OF WITS",
            font=("Segoe UI", 22, "bold"), fg=c["accent"], bg=c["panel"],
        ).pack()
        tk.Label(
            card, text="Join a live multiplayer competition",
            font=("Segoe UI", 11), fg=c["muted"], bg=c["panel"],
        ).pack(pady=(4, 18))

        self.name_var = tk.StringVar()
        self.ip_var = tk.StringVar(value="127.0.0.1")
        self.port_var = tk.StringVar(value=str(DEFAULT_PORT))

        for label, var in (
            ("Your Name", self.name_var),
            ("Server IP (host PC)", self.ip_var),
            ("Port", self.port_var),
        ):
            tk.Label(card, text=label, font=("Segoe UI", 9),
                     fg=c["muted"], bg=c["panel"]).pack(anchor="w")
            tk.Entry(
                card, textvariable=var, font=("Segoe UI", 12),
                width=34, relief="flat",
            ).pack(anchor="w", pady=(2, 10), ipady=6)

        self.join_status = tk.Label(
            card, text="", font=("Segoe UI", 10), fg=c["danger"], bg=c["panel"],
        )
        self.join_status.pack(pady=(0, 8))

        tk.Button(
            card, text="Connect", font=("Segoe UI", 12, "bold"),
            bg=c["accent"], fg="#1b1208", relief="flat", padx=20, pady=10,
            command=self._connect,
        ).pack(fill="x")

    def _build_lobby(self):
        c = self.COLORS
        frame = tk.Frame(self.root, bg=c["bg"], padx=24, pady=24)
        self.frames["lobby"] = frame

        tk.Label(
            frame, text="WAITING ROOM",
            font=("Segoe UI", 22, "bold"), fg=c["accent"], bg=c["bg"],
        ).pack(pady=(20, 4))
        self.lobby_sub = tk.Label(
            frame, text="Waiting for more players / host to start...",
            font=("Segoe UI", 11), fg=c["muted"], bg=c["bg"],
        )
        self.lobby_sub.pack()

        self.lobby_players = tk.Listbox(
            frame, font=("Segoe UI", 13), bg=c["panel"], fg=c["text"],
            selectbackground=c["accent2"], relief="flat", height=10,
            highlightthickness=0,
        )
        self.lobby_players.pack(fill="both", expand=True, pady=20, padx=60)

        self.countdown_label = tk.Label(
            frame, text="", font=("Segoe UI", 16, "bold"),
            fg=c["danger"], bg=c["bg"],
        )
        self.countdown_label.pack(pady=(0, 20))

    def _build_game(self):
        c = self.COLORS
        frame = tk.Frame(self.root, bg=c["bg"], padx=20, pady=16)
        self.frames["game"] = frame

        self.game_header = tk.Label(
            frame, text="Round 1/8  |  Score: 0",
            font=("Segoe UI", 12, "bold"), fg=c["text"], bg=c["accent2"],
            pady=10,
        )
        self.game_header.pack(fill="x")

        self.question_label = tk.Label(
            frame, text="", font=("Segoe UI", 15, "bold"),
            fg=c["text"], bg=c["panel"], wraplength=680, justify="center",
            padx=20, pady=24,
        )
        self.question_label.pack(fill="x", pady=(14, 8))

        self.timer_canvas = tk.Canvas(
            frame, height=18, bg=c["card"], highlightthickness=0,
        )
        self.timer_canvas.pack(fill="x", pady=(0, 6))
        self.timer_rect = self.timer_canvas.create_rectangle(
            0, 0, 700, 18, fill=c["accent"], outline="",
        )
        self.timer_text = tk.Label(
            frame, text="15s", font=("Segoe UI", 10), fg=c["muted"], bg=c["bg"],
        )
        self.timer_text.pack()

        grid = tk.Frame(frame, bg=c["bg"])
        grid.pack(fill="both", expand=True, pady=10)
        grid.columnconfigure(0, weight=1)
        grid.columnconfigure(1, weight=1)

        self.choice_buttons = {}
        positions = [("A", 0, 0, c["a"]), ("B", 0, 1, c["b"]),
                     ("C", 1, 0, c["c"]), ("D", 1, 1, c["d"])]
        for letter, r, col, color in positions:
            btn = tk.Button(
                grid, text=f"{letter})", font=("Segoe UI", 12, "bold"),
                bg=color, fg="#101820", relief="flat", wraplength=300,
                justify="left", padx=12, pady=18,
                command=lambda L=letter: self._submit_answer(L),
            )
            btn.grid(row=r, column=col, sticky="nsew", padx=6, pady=6)
            self.choice_buttons[letter] = btn

        self.feedback_label = tk.Label(
            frame, text="", font=("Segoe UI", 11, "bold"),
            fg=c["accent"], bg=c["bg"],
        )
        self.feedback_label.pack(pady=(4, 0))

        self.root.bind("<Key-1>", lambda e: self._hotkey("A"))
        self.root.bind("<Key-2>", lambda e: self._hotkey("B"))
        self.root.bind("<Key-3>", lambda e: self._hotkey("C"))
        self.root.bind("<Key-4>", lambda e: self._hotkey("D"))
        for key in ("a", "b", "c", "d", "A", "B", "C", "D"):
            self.root.bind(f"<Key-{key}>", lambda e, k=key.upper(): self._hotkey(k))

    def _build_reveal(self):
        c = self.COLORS
        frame = tk.Frame(self.root, bg=c["bg"], padx=24, pady=24)
        self.frames["reveal"] = frame

        self.reveal_title = tk.Label(
            frame, text="", font=("Segoe UI", 18, "bold"),
            fg=c["accent"], bg=c["bg"],
        )
        self.reveal_title.pack(pady=(30, 8))
        self.reveal_detail = tk.Label(
            frame, text="", font=("Segoe UI", 12), fg=c["muted"], bg=c["bg"],
        )
        self.reveal_detail.pack()

        self.reveal_scores = tk.Listbox(
            frame, font=("Consolas", 13), bg=c["panel"], fg=c["text"],
            relief="flat", height=10, highlightthickness=0,
        )
        self.reveal_scores.pack(fill="both", expand=True, pady=20, padx=80)

    def _build_end(self):
        c = self.COLORS
        frame = tk.Frame(self.root, bg=c["bg"], padx=24, pady=24)
        self.frames["end"] = frame

        tk.Label(
            frame, text="FINAL RESULTS",
            font=("Segoe UI", 22, "bold"), fg=c["accent"], bg=c["bg"],
        ).pack(pady=(20, 8))
        self.winner_label = tk.Label(
            frame, text="", font=("Segoe UI", 14, "bold"),
            fg=c["ok"], bg=c["bg"],
        )
        self.winner_label.pack()

        self.end_scores = tk.Listbox(
            frame, font=("Consolas", 14), bg=c["panel"], fg=c["text"],
            relief="flat", height=10, highlightthickness=0,
        )
        self.end_scores.pack(fill="both", expand=True, pady=20, padx=80)

        tk.Button(
            frame, text="Quit", font=("Segoe UI", 12, "bold"),
            bg=c["danger"], fg="white", relief="flat", padx=18, pady=8,
            command=self._on_close,
        ).pack()

    # ------------------------------------------------------------------ #
    # Networking / actions
    # ------------------------------------------------------------------ #
    def _connect(self):
        name = self.name_var.get().strip() or "Player"
        ip = self.ip_var.get().strip() or "127.0.0.1"
        try:
            port = int(self.port_var.get().strip() or DEFAULT_PORT)
        except ValueError:
            self.join_status.configure(text="Port must be a number.")
            return

        self.my_name = name
        self.join_status.configure(text="Connecting...", fg=self.COLORS["muted"])
        self.incoming = queue.Queue()
        self.net = NetworkClient(ip, port, self.incoming)

        def worker():
            try:
                self.net.connect()
                self.net.send({"type": "join", "name": name})
                self.root.after(0, lambda: self._show("lobby"))
            except OSError as e:
                self.root.after(
                    0,
                    lambda: self.join_status.configure(
                        text=f"Connection failed: {e}", fg=self.COLORS["danger"]
                    ),
                )

        threading.Thread(target=worker, daemon=True).start()

    def _hotkey(self, choice):
        if self.frames["game"].winfo_ismapped() and not self.answered:
            self._submit_answer(choice)

    def _submit_answer(self, choice):
        if self.answered or not self.net:
            return
        self.answered = True
        self.net.send({"type": "answer", "choice": choice})
        for letter, btn in self.choice_buttons.items():
            btn.configure(state="disabled")
        self.feedback_label.configure(
            text=f"You answered {choice}. Waiting for the round to end..."
        )

    def _set_timer_bar(self, remaining, total):
        self.timer_canvas.update_idletasks()
        width = max(self.timer_canvas.winfo_width(), 100)
        frac = max(0.0, min(1.0, remaining / float(total or 1)))
        self.timer_canvas.coords(self.timer_rect, 0, 0, width * frac, 18)
        color = self.COLORS["ok"] if remaining > total * 0.4 else (
            self.COLORS["accent"] if remaining > total * 0.2 else self.COLORS["danger"]
        )
        self.timer_canvas.itemconfigure(self.timer_rect, fill=color)
        self.timer_text.configure(text=f"{remaining}s remaining")

    def _poll_incoming(self):
        try:
            while True:
                msg = self.incoming.get_nowait()
                self._handle_message(msg)
        except queue.Empty:
            pass
        self.root.after(100, self._poll_incoming)

    def _handle_message(self, msg):
        mtype = msg.get("type")

        if mtype == "lobby_update":
            self.lobby_players.delete(0, "end")
            for i, name in enumerate(msg.get("players", []), start=1):
                me = "  (you)" if name == self.my_name else ""
                self.lobby_players.insert("end", f"  {i}. {name}{me}")

        elif mtype == "countdown":
            sec = msg.get("seconds", 0)
            self.countdown_label.configure(text=f"Game starts in {sec}...")

        elif mtype == "question":
            self.answered = False
            self.my_time_limit = msg.get("time_limit", 15)
            self.game_header.configure(
                text=f"Round {msg['index']}/{msg['total']}   |   Your Score: {self.my_score}"
            )
            self.question_label.configure(text=msg["text"])
            self.feedback_label.configure(text="")
            choices = msg.get("choices", {})
            for letter, btn in self.choice_buttons.items():
                btn.configure(
                    text=f"{letter})  {choices.get(letter, '')}",
                    state="normal",
                )
            self._set_timer_bar(self.my_time_limit, self.my_time_limit)
            self._show("game")

        elif mtype == "tick":
            remaining = msg.get("remaining", 0)
            total = getattr(self, "my_time_limit", 15)
            self._set_timer_bar(remaining, total)

        elif mtype == "reveal":
            scores = msg.get("scores", {})
            self.my_score = scores.get(self.my_name, self.my_score)
            correct = msg.get("correct")
            yours = msg.get("your_answer")
            points = msg.get("points_earned", 0)

            if yours == correct:
                title = f"Correct!  Answer was {correct}"
                color = self.COLORS["ok"]
            elif yours is None:
                title = f"Too slow!  Answer was {correct}"
                color = self.COLORS["accent"]
            else:
                title = f"Wrong!  Answer was {correct}"
                color = self.COLORS["danger"]

            self.reveal_title.configure(text=title, fg=color)
            self.reveal_detail.configure(text=f"You earned +{points} points")
            self.reveal_scores.delete(0, "end")
            ranked = sorted(scores.items(), key=lambda kv: -kv[1])
            for i, (name, score) in enumerate(ranked, start=1):
                mark = " *" if name == self.my_name else ""
                self.reveal_scores.insert("end", f"  {i}. {name}{mark:<12} {score}")
            self._show("reveal")

        elif mtype == "game_over":
            scores = msg.get("scores", {})
            ranked = sorted(scores.items(), key=lambda kv: -kv[1])
            if ranked:
                top_score = ranked[0][1]
                leaders = [name for name, score in ranked if score == top_score]
                if top_score == 0:
                    self.winner_label.configure(
                        text="No winner — nobody scored!",
                        font=("Segoe UI", 14, "bold"), fg=self.COLORS["muted"],
                    )
                elif len(leaders) > 1:
                    self.winner_label.configure(
                        text=f"It's a tie! {', '.join(leaders)} — {top_score} pts each",
                        font=("Segoe UI", 14, "bold"), fg=self.COLORS["accent"],
                    )
                    if self.my_name in leaders:
                        self._celebrate_win()
                else:
                    winner = leaders[0]
                    if winner == self.my_name:
                        self.winner_label.configure(
                            text="🎉 YOU WON! 🎉", font=("Segoe UI", 22, "bold")
                        )
                        self._celebrate_win()
                    else:
                        self.winner_label.configure(
                            text=f"{winner} wins with {top_score} points!",
                            font=("Segoe UI", 14, "bold"), fg=self.COLORS["ok"],
                        )
            self.end_scores.delete(0, "end")
            medals = ["1st", "2nd", "3rd"]
            for i, (name, score) in enumerate(ranked, start=1):
                medal = medals[i - 1] if i <= 3 else f"{i}."
                you = " (you)" if name == self.my_name else ""
                self.end_scores.insert("end", f"  {medal}  {name}{you:<14} {score}")
            self._show("end")

        elif mtype == "error":
            messagebox.showwarning("Server", msg.get("message", "Error from server"))

        elif mtype == "_disconnected":
            if self.frames["end"].winfo_ismapped():
                return
            messagebox.showinfo("Disconnected", "Lost connection to the server.")

    def _celebrate_win(self):
        """Flash the winner label through a few colors as a little celebration."""
        colors = [self.COLORS["accent"], self.COLORS["ok"], "#ffd60a", self.COLORS["accent"]]

        def flash(step=0):
            if not self.winner_label.winfo_exists():
                return
            self.winner_label.configure(fg=colors[step % len(colors)])
            if step < 10:
                self.root.after(220, lambda: flash(step + 1))

        flash()

    def _on_close(self):
        if self.net:
            self.net.close()
        self.root.destroy()

    def run(self):
        self.root.mainloop()


def main():
    QuizClientApp().run()


if __name__ == "__main__":
    main()
