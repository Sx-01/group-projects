"""
Question bank for the Networked Quiz Game.

Each question:
    {
        "text": "...",
        "choices": {"A": "...", "B": "...", "C": "...", "D": "..."},
        "correct": "A"
    }
"""

import random

QUESTION_BANK = [
    {
        "text": "What does CPU stand for?",
        "choices": {
            "A": "Central Processing Unit",
            "B": "Computer Personal Unit",
            "C": "Central Program Utility",
            "D": "Control Processing Unit",
        },
        "correct": "A",
    },
    {
        "text": "Which data structure uses LIFO (Last In, First Out)?",
        "choices": {"A": "Queue", "B": "Stack", "C": "Linked List", "D": "Tree"},
        "correct": "B",
    },
    {
        "text": "What is the time complexity of binary search?",
        "choices": {"A": "O(n)", "B": "O(n^2)", "C": "O(log n)", "D": "O(1)"},
        "correct": "C",
    },
    {
        "text": "Which Python keyword is used to define a function?",
        "choices": {"A": "func", "B": "def", "C": "function", "D": "lambda"},
        "correct": "B",
    },
    {
        "text": "In networking, what does TCP guarantee that UDP does not?",
        "choices": {
            "A": "Lower latency",
            "B": "Multicast support",
            "C": "Reliable, ordered delivery",
            "D": "Smaller packet size",
        },
        "correct": "C",
    },
    {
        "text": "What does HTTP stand for?",
        "choices": {
            "A": "HyperText Transfer Protocol",
            "B": "High Transfer Text Protocol",
            "C": "HyperText Transmission Process",
            "D": "Host Transfer Text Protocol",
        },
        "correct": "A",
    },
    {
        "text": "Which sorting algorithm has O(n log n) average time complexity?",
        "choices": {
            "A": "Bubble Sort",
            "B": "Insertion Sort",
            "C": "Merge Sort",
            "D": "Selection Sort",
        },
        "correct": "C",
    },
    {
        "text": "What symbol starts a comment in Python?",
        "choices": {"A": "//", "B": "<!-- -->", "C": "#", "D": "/* */"},
        "correct": "C",
    },
    {
        "text": "Which of these is NOT a Python built-in data type?",
        "choices": {"A": "list", "B": "dict", "C": "array", "D": "tuple"},
        "correct": "C",
    },
    {
        "text": "What does IP stand for in IP address?",
        "choices": {
            "A": "Internet Protocol",
            "B": "Internal Process",
            "C": "Information Packet",
            "D": "Interconnected Port",
        },
        "correct": "A",
    },
    {
        "text": "Which OSI layer handles routing between networks?",
        "choices": {"A": "Physical", "B": "Data Link", "C": "Network", "D": "Session"},
        "correct": "C",
    },
    {
        "text": "What is the output of print(2 ** 3) in Python?",
        "choices": {"A": "6", "B": "8", "C": "9", "D": "23"},
        "correct": "B",
    },
    {
        "text": "What socket type provides connection-oriented communication?",
        "choices": {
            "A": "SOCK_DGRAM (UDP)",
            "B": "SOCK_STREAM (TCP)",
            "C": "SOCK_RAW",
            "D": "SOCK_SEQPACKET only",
        },
        "correct": "B",
    },
    {
        "text": "In a client-server model, which side typically listens for connections?",
        "choices": {"A": "Client", "B": "Server", "C": "Router", "D": "DNS"},
        "correct": "B",
    },
    {
        "text": "What does DNS stand for?",
        "choices": {
            "A": "Domain Name System",
            "B": "Data Network Service",
            "C": "Digital Naming Standard",
            "D": "Distributed Node Server",
        },
        "correct": "A",
    },
]


def get_questions(count=None, shuffle=True):
    """Return questions from the bank (optionally shuffled and truncated)."""
    pool = list(QUESTION_BANK)
    if shuffle:
        random.shuffle(pool)
    if count is not None:
        pool = pool[: max(1, min(count, len(pool)))]
    return pool
