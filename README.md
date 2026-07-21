# Battle of Wits

**Course:** Network and Distributed Programming  
**Group:** 9  
**Topic:** Enterprise Application and Distributed Programming  

A multiplayer quiz competition where a **server** hosts questions and **clients** on other PCs compete in real time over the network.

## Features

- Client–server architecture using Python `socket` + `threading`
- JSON-over-TCP protocol (newline-delimited messages)
- Graphical interfaces for both host and players (tkinter — built into Python)
- Synchronized questions, per-round timer, speed-based scoring
- Live lobby, answer reveal, and final leaderboard
- Runs across two (or more) personal computers on the same LAN

## Requirements

- Python 3.8+ (Windows, macOS, or Linux)
- No extra packages — uses only the standard library (`socket`, `threading`, `tkinter`, `json`)

## Project files

| File | Role |
|------|------|
| `server.py` | Host application (GUI + game server) |
| `client.py` | Player application (GUI) |
| `protocol.py` | Shared message encode/decode helpers |
| `questions.py` | Question bank |

## How to run on two PCs

### PC 1 — Host (server)

1. Copy this project folder to the host PC (or share it on OneDrive / USB).
2. Open a terminal in the project folder and run:

```bash
python server.py
```

3. Click **Start Listening**.
4. Note the **LAN IP** shown in the window (example: `192.168.1.45`) and the **port** (default `5555`).
5. Optional: click **Start Game Now** once players have joined, or wait for the minimum-player auto-start.

#### Terminal-only mode (no GUI window)

Prefer running the server headless in the terminal? Use `--cli`:

```bash
python server.py --cli
python server.py --cli --port 5555 --min-players 2 --questions 8 --time 15
```

This prints the LAN IP, port, and a live log to the terminal. Type `start`
and press Enter to begin the game early, or `quit` to shut the server down.
It still auto-starts once the minimum number of players has joined. This mode
doesn't require tkinter at all, so it also works on machines without a
display (e.g. a headless Linux box acting as the host).

### Playing from a browser — Battle of Wits web client

Players can also join from any phone or laptop browser on the same network —
no Python install, and no file to send them. Whenever the server starts
(GUI or `--cli`), it opens a second listener one port above the main one
(e.g. desktop port `5555` → web port `5556`) that serves the web app itself
*and* handles the live game connection on that same port.

1. Start the server as usual — the log/status bar will show a link like:
   `Web players — share this link: http://192.168.1.45:5556/`
2. Share that link with players any way you like (text, chat, QR code, etc).
3. They open it in any browser on the same network — the host IP and port
   are filled in automatically, so they just type their name and hit
   **Connect**.

They'll get the same game — lobby, countdown, timed questions, live
scoring, and a final podium — as the desktop client, just with an animated
game-show-style interface (countdown ring, color/shape-coded answer
buttons, reveal animations, confetti + a "YOU WON!" celebration for the
winner).

If someone would rather open the file directly instead of using the link
(e.g. no server running yet), `Client/web_client.html` still works standalone
— they just need to type the host IP and port in manually.

### PC 2 — Player (client)

1. Copy the same project folder to the second PC.
2. Run:

```bash
python client.py
```

3. Enter your **name**, the host’s **Server IP**, and the **port**.
4. Click **Connect**.
5. Wait in the lobby — when the game starts, answer with the colored buttons (or keys `1`–`4` / `A`–`D`).

You can open more clients on additional PCs (or extra windows on the same PC) the same way.

### Same PC (local test)

Use IP `127.0.0.1` in the client. Start the server, then open two client windows with different names.

## Firewall tip (Windows)

If the second PC cannot connect, allow Python through Windows Firewall on the host, or temporarily allow inbound TCP on port `5555`.

## Scoring

- Correct answer: **5–10** points (faster answers earn more)
- Wrong / no answer: **0** points
- Winner = highest total score after all questions

## Customizing questions

Edit `questions.py` and add dicts shaped like:

```python
{
    "text": "Your question?",
    "choices": {"A": "...", "B": "...", "C": "...", "D": "..."},
    "correct": "A",
}
```

## Architecture (brief)

1. Server binds to `0.0.0.0:port` and accepts TCP clients (one thread each).
2. Clients send `join` / `answer` messages; server broadcasts `question`, `tick`, `reveal`, and `game_over`.
3. All players see the same question at the same time; the server scores answers when the timer ends (or everyone has answered).
