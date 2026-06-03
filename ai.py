import json
import os
import re
import random
import customtkinter as ctk
from tkinter import filedialog

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

KNOWLEDGE_FILE = "knowledge.json"
MEMORY_FILE    = "memory.json"
DOCS_FILE      = "documents.json"

# ---------------------------------------------------------------------------
# Small talk
# ---------------------------------------------------------------------------
SMALL_TALK = {
    frozenset(["how", "are", "you"]):  "I'm doing great, thanks for asking!",
    frozenset(["your", "name"]):       "I'm a chatbot made by you!",
    frozenset(["how", "old", "are"]): "I was just created, so pretty young!",
    frozenset(["thank", "you"]):       "You're welcome!",
    frozenset(["thanks"]):             "No problem!",
    frozenset(["bye", "goodbye"]):     "Goodbye! Come back soon.",
    frozenset(["hello"]):              "Hey there!",
    frozenset(["hi"]):                 "Hi! How can I help?",
    frozenset(["hey"]):                "Hey! What's up?",
}

# ---------------------------------------------------------------------------
# Mood detection
# ---------------------------------------------------------------------------
MOODS = {
    "frustrated": {
        "words":  {"ugh","stupid","useless","hate","awful","terrible","worst","broken","wrong"},
        "prefix": "I'm sorry about that! "
    },
    "happy": {
        "words":  {"great","awesome","love","amazing","thanks","thank","good","nice","cool"},
        "prefix": "Glad to hear it! "
    },
    "confused": {
        "words":  {"huh","confused","understand","mean","explain"},
        "prefix": "Let me try to help clarify! "
    },
}

# ---------------------------------------------------------------------------
# Stop words (excluded from scoring)
# ---------------------------------------------------------------------------
STOP_WORDS = {
    "a","an","the","is","are","was","were","be","been","being","have","has",
    "had","do","does","did","will","would","could","should","may","might",
    "shall","can","to","of","in","on","at","by","for","with","about","from",
    "and","but","or","nor","so","yet","not","no","i","you","he","she","it",
    "we","they","what","which","who","this","that","these","those","am","its",
    "our","your","also","known","called","as","its","their","then","than",
    "into","up","out","some","such","between","through","during","before",
    "after","all","both","each","few","more","most","other","same","than",
    "too","very","just","because","while","although","however","therefore",
}

# ---------------------------------------------------------------------------
# Broad memory patterns — catches almost any personal statement
# ---------------------------------------------------------------------------
# Each entry: (compiled_regex, category_label)
# The category label is used to group and recall facts later.
MEMORY_PATTERNS = [
    # Specific structured facts (checked first)
    (re.compile(r"my name is (\w+)", re.I),                    "name"),
    (re.compile(r"(?:i'?m|i am) called (\w+)", re.I),          "name"),
    (re.compile(r"call me (\w+)", re.I),                        "name"),
    (re.compile(r"(?:i'?m|i am) (\d+)(?: years? old)?", re.I), "age"),
    (re.compile(r"i live in (.+?)(?:\.|$)", re.I),              "location"),
    (re.compile(r"i'?m from (.+?)(?:\.|$)", re.I),              "origin"),
    (re.compile(r"i work (?:as|at) (.+?)(?:\.|$)", re.I),       "job"),
    (re.compile(r"i'?m (?:a|an) (.+?)(?:\.|$)", re.I),          "job"),
    # Collections — "my friends are X, Y and Z"
    (re.compile(r"my friends? (?:are|is|include) (.+?)(?:\.|$)", re.I),   "friends"),
    (re.compile(r"my famil(?:y|ies) (?:are|is|include) (.+?)(?:\.|$)", re.I), "family"),
    (re.compile(r"my (?:siblings?|brothers?|sisters?) (?:are|is) (.+?)(?:\.|$)", re.I), "siblings"),
    (re.compile(r"my (?:hobbies|interests?) (?:are|include) (.+?)(?:\.|$)", re.I), "hobbies"),
    (re.compile(r"i (?:like|love|enjoy|prefer) (.+?)(?:\.|$)", re.I),    "likes"),
    (re.compile(r"i (?:dislike|hate|don't like) (.+?)(?:\.|$)", re.I),   "dislikes"),
    (re.compile(r"i (?:have|own) (.+?)(?:\.|$)", re.I),                  "possessions"),
    (re.compile(r"my (?:favourite|favorite) (\w+) is (.+?)(?:\.|$)", re.I), "favourite"),
    # Catch-all: anything starting with "my X is/are ..."
    (re.compile(r"my (\w+) (?:is|are|was|were) (.+?)(?:\.|$)", re.I),    "personal"),
]

# How the bot naturally uses memories in replies (35% chance)
MEMORY_INJECTIONS = {
    "name":        ["Hope that helps, {val}!", "Let me know if that answers it, {val}.",
                    "Great question, {val}!"],
    "location":    ["Interesting — I'll keep in mind you're from {val}!"],
    "likes":       ["I know you're into {val} — fun!"],
    "job":         ["That makes sense given you work as {val}."],
    "hobbies":     ["Given your interest in {val}, you might find this cool."],
    "friends":     ["Say hi to {val} for me!"],
}

# Recall triggers — phrases that signal the user wants a stored fact back
RECALL_TRIGGERS = {
    "friends":     ["my friends", "friends are", "friends' names", "name.*friend"],
    "family":      ["my family", "family members"],
    "siblings":    ["my siblings", "brothers", "sisters"],
    "hobbies":     ["my hobbies", "what do i like", "my interests"],
    "likes":       ["what do i like", "things i like", "my likes"],
    "dislikes":    ["what do i dislike", "things i hate", "my dislikes"],
    "name":        ["my name", "what.*my name"],
    "age":         ["my age", "how old am i"],
    "location":    ["where.*i live", "my location", "where am i from"],
    "job":         ["my job", "what.*i do", "my work", "my profession"],
    "possessions": ["what.*i have", "my possessions", "what.*i own"],
}

# ---------------------------------------------------------------------------
# Core helpers
# ---------------------------------------------------------------------------

def load_json(path, default):
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    return default

def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

def tokenize(text):
    return set(re.findall(r'\b\w+\b', text.lower()))

def similarity(a, b):
    if not a or not b:
        return 0
    return len(a & b) / len(a | b)

# ---------------------------------------------------------------------------
# Memory — extract and recall
# ---------------------------------------------------------------------------

def extract_memory(text):
    """
    Try every pattern. Return list of (category, value) tuples found,
    so one sentence can store multiple facts.
    """
    found = []
    for pattern, category in MEMORY_PATTERNS:
        m = pattern.search(text)
        if m:
            # "favourite X is Y" gives two groups
            if len(m.groups()) == 2:
                value = f"{m.group(1).strip()}: {m.group(2).strip().rstrip('.,!?')}"
            else:
                value = m.group(1).strip().rstrip(".,!?")
            if len(value) > 1:   # ignore single-char noise
                found.append((category, value))
            break   # one pattern match per sentence is enough
    return found

def check_recall(user_input, memory):
    """
    Check if the user is asking for a stored memory fact.
    Returns a response string if a match is found, else None.
    """
    low = user_input.lower()
    for category, triggers in RECALL_TRIGGERS.items():
        for trigger in triggers:
            if re.search(trigger, low):
                # Gather all facts for this category
                facts = [v for k, v in memory.items() if k.startswith(category)]
                if facts:
                    joined = ", ".join(facts)
                    labels = {
                        "friends": "Your friends are",   "family":  "Your family includes",
                        "siblings":"Your siblings are",  "hobbies": "Your hobbies are",
                        "likes":   "You like",           "dislikes":"You dislike",
                        "name":    "Your name is",       "age":     "You are",
                        "location":"You live in",        "job":     "You work as",
                        "possessions": "You have",
                    }
                    label = labels.get(category, "I remember")
                    suffix = " years old" if category == "age" else ""
                    return f"{label}: {joined}{suffix}."
    return None

def maybe_inject_memory(memory, response):
    """Occasionally append a personalised phrase."""
    if not memory or random.random() > 0.35:
        return response
    available = [k for k in MEMORY_INJECTIONS if any(
        mk.startswith(k) for mk in memory)]
    if not available:
        return response
    key      = random.choice(available)
    val_key  = next((mk for mk in memory if mk.startswith(key)), None)
    if not val_key:
        return response
    val      = memory[val_key].split(":")[0].strip()  # first item of lists
    template = random.choice(MEMORY_INJECTIONS[key])
    return f"{response} {template.format(val=val)}"

# ---------------------------------------------------------------------------
# Document QA — smarter scoring
# ---------------------------------------------------------------------------

def split_sentences(text):
    return [s.strip() for s in re.split(r'(?<=[.!?])\s+', text) if len(s.strip()) > 10]

def smart_score(query_tokens, sentence, doc_title):
    """
    Score a sentence with three components:
      1. Positive score  — fraction of query keywords found in sentence
      2. Title bonus     — bonus if the document title words appear in query
      3. Negative penalty— penalise sentences that contain prominent
                           non-query nouns (proper-noun-like words) that
                           the user did NOT ask about (stops country mix-ups)
    """
    sent_tokens  = tokenize(sentence)
    query_kw     = query_tokens - STOP_WORDS
    if not query_kw:
        return 0

    # 1. Positive: how many query keywords are in this sentence
    hits         = query_kw & sent_tokens
    pos_score    = len(hits) / len(query_kw)

    # 2. Title bonus: reward sentences from the right document
    title_tokens = tokenize(doc_title) - STOP_WORDS
    title_hits   = title_tokens & query_kw
    title_bonus  = 0.25 * (len(title_hits) / len(title_tokens)) if title_tokens else 0

    # 3. Negative penalty: capitalised words in sentence not present in query
    #    These are likely proper nouns (city names, country names, etc.)
    proper_nouns_in_sent = set(re.findall(r'\b[A-Z][a-z]{2,}\b', sentence))
    query_original       = set(re.findall(r'\b[A-Z][a-z]{2,}\b',
                                          " ".join(query_tokens)))  # won't find any (already lower)
    # Compare lowercase versions
    proper_lower  = {w.lower() for w in proper_nouns_in_sent}
    penalty_words = proper_lower - query_kw   # proper nouns NOT asked about
    penalty       = 0.15 * len(penalty_words)  # each alien proper noun costs 0.15

    final = pos_score + title_bonus - penalty
    return max(final, 0)

def search_documents(user_input, documents, threshold=0.25):
    """Return (best_sentence, doc_title) or None."""
    if not documents:
        return None

    query_tokens = tokenize(user_input)
    best_score   = 0
    best_sent    = None
    best_title   = None

    for title, text in documents.items():
        for sent in split_sentences(text):
            score = smart_score(query_tokens, sent, title)
            if score > best_score:
                best_score  = score
                best_sent   = sent
                best_title  = title

    if best_score >= threshold:
        return best_sent, best_title
    return None

# ---------------------------------------------------------------------------
# Trained knowledge matching
# ---------------------------------------------------------------------------

def check_small_talk(user_input):
    tokens = tokenize(user_input)
    for key_set, response in SMALL_TALK.items():
        if key_set & tokens:
            return response
    return None

def detect_mood(user_input):
    tokens = tokenize(user_input)
    for mood, data in MOODS.items():
        if tokens & data["words"]:
            return data["prefix"]
    return ""

def confidence_label(score):
    if score >= 0.7: return "high",   "#2ecc71"
    if score >= 0.5: return "medium", "#f39c12"
    return                   "low",   "#e74c3c"

def find_best_match(user_input, knowledge, history, threshold=0.3):
    if not knowledge:
        return None, 0
    combined    = " ".join(history[-4:]) + " " + user_input
    in_tok      = tokenize(user_input)
    comb_tok    = tokenize(combined)
    best, key   = 0, None
    for k in knowledge:
        kt    = tokenize(k)
        score = max(similarity(in_tok, kt), similarity(comb_tok, kt) * 0.8)
        if score > best:
            best, key = score, k
    return (knowledge[key], best) if best >= threshold else (None, 0)

# ---------------------------------------------------------------------------
# Teach dialog
# ---------------------------------------------------------------------------

class TeachDialog(ctk.CTkToplevel):
    def __init__(self, parent, user_input, on_save):
        super().__init__(parent)
        self.title("Teach the Bot")
        self.geometry("420x200")
        self.resizable(False, False)
        self.grab_set()
        self.on_save = on_save
        ctk.CTkLabel(self, text="I don't know that yet. What should I say?",
                     font=("Courier", 13), wraplength=380).pack(pady=(20,6), padx=20)
        ctk.CTkLabel(self, text=f'When someone says: "{user_input}"',
                     font=("Courier", 11, "italic"), text_color="#888").pack(padx=20)
        self.entry = ctk.CTkEntry(self, placeholder_text="Type a response...",
                                  font=("Courier", 13), width=360)
        self.entry.pack(pady=12, padx=20)
        self.entry.bind("<Return>", lambda e: self._save())
        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack()
        ctk.CTkButton(row, text="Save",  width=100, command=self._save).pack(side="left", padx=6)
        ctk.CTkButton(row, text="Skip",  width=100, fg_color="#555",
                      hover_color="#444", command=self.destroy).pack(side="left", padx=6)

    def _save(self):
        t = self.entry.get().strip()
        if t: self.on_save(t)
        self.destroy()

# ---------------------------------------------------------------------------
# Add Document dialog
# ---------------------------------------------------------------------------

class AddDocDialog(ctk.CTkToplevel):
    def __init__(self, parent, on_save):
        super().__init__(parent)
        self.title("Add Knowledge Document")
        self.geometry("540x420")
        self.resizable(False, False)
        self.grab_set()
        self.on_save = on_save
        ctk.CTkLabel(self, text="Give this document a title:",
                     font=("Courier", 12)).pack(pady=(16,4), padx=20, anchor="w")
        self.title_entry = ctk.CTkEntry(self, placeholder_text="e.g. World War 2",
                                        font=("Courier", 12), width=500)
        self.title_entry.pack(padx=20)
        ctk.CTkLabel(self, text="Paste text below (or load a .txt file):",
                     font=("Courier", 12)).pack(pady=(12,4), padx=20, anchor="w")
        self.text_box = ctk.CTkTextbox(self, font=("Courier", 12), height=220, width=500)
        self.text_box.pack(padx=20)
        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(pady=10)
        ctk.CTkButton(row, text="Load .txt", width=110, fg_color="#333",
                      hover_color="#444", command=self._load_file).pack(side="left", padx=6)
        ctk.CTkButton(row, text="Save",   width=100, command=self._save).pack(side="left", padx=6)
        ctk.CTkButton(row, text="Cancel", width=100, fg_color="#555",
                      hover_color="#444", command=self.destroy).pack(side="left", padx=6)

    def _load_file(self):
        path = filedialog.askopenfilename(filetypes=[("Text files", "*.txt")])
        if path:
            with open(path, "r", encoding="utf-8", errors="ignore") as f:
                self.text_box.delete("1.0", "end")
                self.text_box.insert("1.0", f.read())
            if not self.title_entry.get().strip():
                self.title_entry.insert(0, os.path.basename(path))

    def _save(self):
        title = self.title_entry.get().strip()
        text  = self.text_box.get("1.0", "end").strip()
        if title and text:
            self.on_save(title, text)
        self.destroy()

# ---------------------------------------------------------------------------
# Main App
# ---------------------------------------------------------------------------

class ChatbotApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("My Chatbot")
        self.geometry("760x640")
        self.minsize(560, 440)

        self.knowledge      = load_json(KNOWLEDGE_FILE, {})
        self.memory         = load_json(MEMORY_FILE,    {})
        self.documents      = load_json(DOCS_FILE,      {})
        self.history        = []
        self._pending_input = None
        self._thinking      = False
        self._busy          = False

        self._build_ui()
        self._typewrite(
            [("Bot  ›  ", "bot")],
            "Hey! Tell me about yourself — your name, friends, hobbies, anything.\n"
            "Load documents and I'll answer questions from them too.\n"
            "Commands: !stats  |  !memory  |  !docs  |  !forget  |  !history  |  !clear",
            speed=14
        )

    # ── UI ────────────────────────────────────────────────────────────────────

    def _build_ui(self):
        top = ctk.CTkFrame(self, fg_color="#1a1a2e", corner_radius=0, height=50)
        top.pack(fill="x")
        top.pack_propagate(False)
        ctk.CTkLabel(top, text="⬡  My Chatbot", font=("Courier", 16, "bold"),
                     text_color="#7eb8f7").pack(side="left", padx=16, pady=10)
        btn_cfg = dict(width=90, height=28, font=("Courier", 11),
                       corner_radius=6, fg_color="#252540", hover_color="#303058")
        ctk.CTkButton(top, text="+ Document", **btn_cfg,
                      command=self._open_add_doc).pack(side="right", padx=(0,10), pady=10)
        ctk.CTkButton(top, text="Memory", **btn_cfg,
                      command=lambda: self._send_cmd("!memory")).pack(side="right", padx=4, pady=10)
        ctk.CTkButton(top, text="Docs", **btn_cfg,
                      command=lambda: self._send_cmd("!docs")).pack(side="right", padx=4, pady=10)
        self.stats_label = ctk.CTkLabel(top, text=self._stats_text(),
                                        font=("Courier", 11), text_color="#555")
        self.stats_label.pack(side="right", padx=10)

        self.chat_box = ctk.CTkTextbox(self, font=("Courier", 13), wrap="word",
                                       state="disabled", fg_color="#0f0f1a",
                                       text_color="#d0d0e8", border_width=0, corner_radius=0)
        self.chat_box.pack(fill="both", expand=True)
        self.chat_box.tag_config("user",   foreground="#7eb8f7")
        self.chat_box.tag_config("bot",    foreground="#d0d0e8")
        self.chat_box.tag_config("system", foreground="#555")
        self.chat_box.tag_config("source", foreground="#4a9eff")
        self.chat_box.tag_config("high",   foreground="#2ecc71")
        self.chat_box.tag_config("medium", foreground="#f39c12")
        self.chat_box.tag_config("low",    foreground="#e74c3c")

        bottom = ctk.CTkFrame(self, fg_color="#12121f", corner_radius=0, height=60)
        bottom.pack(fill="x")
        bottom.pack_propagate(False)
        self.entry = ctk.CTkEntry(bottom, placeholder_text="Type a message...",
                                  font=("Courier", 13), fg_color="#1e1e30",
                                  border_color="#2a2a45", border_width=1, corner_radius=8)
        self.entry.pack(side="left", fill="both", expand=True, padx=(12,6), pady=10)
        self.entry.bind("<Return>", lambda e: self._send())
        self.send_btn = ctk.CTkButton(bottom, text="Send", width=80,
                                      font=("Courier", 13, "bold"),
                                      fg_color="#2a5caa", hover_color="#3a7cd5",
                                      corner_radius=8, command=self._send)
        self.send_btn.pack(side="right", padx=(0,12), pady=10)

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _stats_text(self):
        return f"知識:{len(self.knowledge)}  🧠{len(self.memory)}  📄{len(self.documents)}"

    def _refresh_stats(self):
        self.stats_label.configure(text=self._stats_text())

    def _append(self, text, tag="bot"):
        self.chat_box.configure(state="normal")
        self.chat_box.insert("end", text, tag)
        self.chat_box.configure(state="disabled")
        self.chat_box.see("end")

    def _post_system(self, text, tag="system"):
        self._append(f"       {text}\n", tag)

    def _set_busy(self, busy):
        self._busy = busy
        s = "disabled" if busy else "normal"
        self.send_btn.configure(state=s)
        self.entry.configure(state=s)

    def _send_cmd(self, cmd):
        self.entry.delete(0, "end")
        self.entry.insert(0, cmd)
        self._send()

    # ── Thinking animation ────────────────────────────────────────────────────

    SPINNERS = ["⠋","⠙","⠹","⠸","⠼","⠴","⠦","⠧","⠇","⠏"]

    def _start_thinking(self, callback):
        self._thinking    = True
        self._think_idx   = 0
        self._think_count = 0
        self._think_total = random.randint(8, 18)
        self.chat_box.configure(state="normal")
        self.chat_box.insert("end", "\nBot  ›  ", "bot")
        self.chat_box.insert("end", "⠋ thinking...", "system")
        self._think_mark = self.chat_box.index("end-1c linestart")
        self.chat_box.configure(state="disabled")
        self.chat_box.see("end")
        self._animate_think(callback)

    def _animate_think(self, callback):
        if not self._thinking: return
        spinner = self.SPINNERS[self._think_idx % len(self.SPINNERS)]
        self._think_idx += 1; self._think_count += 1
        self.chat_box.configure(state="normal")
        self.chat_box.delete(self._think_mark, f"{self._think_mark} lineend")
        self.chat_box.insert(self._think_mark, f"{spinner} thinking...", "system")
        self.chat_box.configure(state="disabled")
        self.chat_box.see("end")
        if self._think_count < self._think_total:
            self.after(80, lambda: self._animate_think(callback))
        else:
            self._stop_thinking(callback)

    def _stop_thinking(self, callback):
        self._thinking = False
        self.chat_box.configure(state="normal")
        self.chat_box.delete(f"{self._think_mark} linestart -1c",
                             f"{self._think_mark} lineend")
        self.chat_box.configure(state="disabled")
        callback()

    # ── Typewriter ────────────────────────────────────────────────────────────

    def _typewrite(self, prefix_parts, text, end_callback=None, speed=28):
        self._append("\n", "bot")
        for pt, tag in prefix_parts:
            self._append(pt, tag)
        self._type_text     = text
        self._type_idx      = 0
        self._type_speed    = speed
        self._type_callback = end_callback
        self._type_next()

    def _type_next(self):
        if self._type_idx < len(self._type_text):
            ch = self._type_text[self._type_idx]
            self._append(ch, "bot")
            self._type_idx += 1
            delay = self._type_speed * 4 if ch in ".!?\n" else \
                    self._type_speed * 2 if ch in ","      else \
                    self._type_speed
            self.after(delay, self._type_next)
        else:
            self._append("\n", "bot")
            self._set_busy(False)
            if self._type_callback:
                self._type_callback()

    # ── Send ──────────────────────────────────────────────────────────────────

    def _send(self):
        if self._busy: return
        user_input = self.entry.get().strip()
        if not user_input: return
        self.entry.delete(0, "end")
        self._append(f"\nYou  ›  {user_input}\n", "user")

        # Commands
        if user_input == "!stats":
            self._post_system(f"Trained responses: {len(self.knowledge)}")
            self._post_system(f"Memories stored:   {len(self.memory)}")
            self._post_system(f"Documents loaded:  {len(self.documents)}")
            return
        if user_input == "!memory":
            if self.memory:
                self._post_system("What I remember about you:", "source")
                for k, v in self.memory.items():
                    self._post_system(f"  {k}: {v}")
            else:
                self._post_system("I don't know anything about you yet!")
            return
        if user_input == "!docs":
            if self.documents:
                self._post_system("Documents I can search:", "source")
                for t in self.documents:
                    self._post_system(f"  📄 {t}  ({len(self.documents[t].split())} words)")
            else:
                self._post_system("No documents loaded. Use the '+ Document' button!")
            return
        if user_input == "!history":
            for line in (self.history[-10:] or ["No history yet."]):
                self._post_system(line)
            return
        if user_input == "!clear":
            self.chat_box.configure(state="normal")
            self.chat_box.delete("1.0", "end")
            self.chat_box.configure(state="disabled")
            self._typewrite([("Bot  ›  ", "bot")], "Chat cleared!")
            return
        if user_input == "!forget":
            self._open_forget_dialog()
            return

        # Try to extract personal facts
        facts = extract_memory(user_input)
        if facts:
            for category, value in facts:
                # Use a unique key per category entry so lists don't overwrite
                key = f"{category}_{len([k for k in self.memory if k.startswith(category)])}"
                self.memory[key] = value
            save_json(MEMORY_FILE, self.memory)
            self._refresh_stats()
            summary = ", ".join(f"{cat}: {val}" for cat, val in facts)
            self._typewrite([("Bot  ›  ", "bot")],
                            f"Got it! I'll remember that. ({summary})")
            return

        # Log and think
        self.history.append(f"User: {user_input}")
        if len(self.history) > 10:
            self.history.pop(0)
        self._set_busy(True)
        self._start_thinking(lambda: self._respond(user_input))

    def _respond(self, user_input):

        # 1. Check if user is asking for a stored memory
        recall = check_recall(user_input, self.memory)
        if recall:
            recall = maybe_inject_memory(self.memory, recall)
            self.history.append(f"Bot: {recall}")
            self._typewrite([("Bot  ›  ", "bot")], recall)
            return

        # 2. Small talk
        st = check_small_talk(user_input)
        if st:
            response = maybe_inject_memory(self.memory, f"{detect_mood(user_input)}{st}")
            self.history.append(f"Bot: {response}")
            self._typewrite([("Bot  ›  ", "bot")], response)
            return

        # 3. Document search
        doc_result = search_documents(user_input, self.documents)
        if doc_result:
            answer, title = doc_result
            answer = maybe_inject_memory(self.memory, answer)
            self.history.append(f"Bot: {answer}")
            self._typewrite(
                [("Bot  ›  ", "bot")], answer,
                end_callback=lambda: self._post_system(f"(source: {title})", "source")
            )
            return

        # 4. Trained knowledge
        response, score = find_best_match(user_input, self.knowledge, self.history)
        if response:
            full      = maybe_inject_memory(self.memory,
                                            f"{detect_mood(user_input)}{response}")
            clabel, _ = confidence_label(score)
            self.history.append(f"Bot: {full}")
            self._typewrite(
                [("Bot  ›  ", "bot"), (f"[{clabel} confidence]  ", clabel)],
                full, end_callback=self._refresh_stats
            )
            return

        # 5. Teach mode
        self._pending_input = user_input
        self._typewrite(
            [("Bot  ›  ", "bot")],
            "I don't know how to respond to that.",
            end_callback=lambda: TeachDialog(self, user_input, self._on_teach)
        )

    # ── Callbacks ─────────────────────────────────────────────────────────────

    def _on_teach(self, teach_text):
        if self._pending_input and teach_text:
            self.knowledge[self._pending_input] = teach_text
            save_json(KNOWLEDGE_FILE, self.knowledge)
            self._post_system("Got it! I'll remember that.")
            self.history.append(f"Bot: {teach_text}")
            self._refresh_stats()
        self._pending_input = None

    def _open_forget_dialog(self):
        dialog = ctk.CTkInputDialog(text="What should I forget?", title="Forget")
        value  = dialog.get_input()
        if value and value.strip() in self.knowledge:
            del self.knowledge[value.strip()]
            save_json(KNOWLEDGE_FILE, self.knowledge)
            self._post_system(f"Forgotten: '{value.strip()}'")
            self._refresh_stats()
        elif value:
            self._post_system(f"I don't know '{value.strip()}' anyway.")

    def _open_add_doc(self):
        AddDocDialog(self, self._on_doc_save)

    def _on_doc_save(self, title, text):
        self.documents[title] = text
        save_json(DOCS_FILE, self.documents)
        self._refresh_stats()
        self._post_system(f"📄 Document added: '{title}'  ({len(text.split())} words)", "source")


# ---------------------------------------------------------------------------
if __name__ == "__main__":
    app = ChatbotApp()
    app.mainloop()