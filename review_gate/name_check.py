# The Controller's code checks on the cover letter's model-written text: names the
# model wasn't given, and words stronger than the facts. No LLM, no files -- see
# README.md.

import re
from typing import TypedDict

# A sentence ends at . ! or ? followed by whitespace, so the dot in "Node.js"
# doesn't end one, and neither do "e.g." and "i.e.". A blank line ends one too.
_SENTENCE_END = re.compile(r"(?<=[.!?])(?<!e\.g\.)(?<!i\.e\.)\s+|\n\s*\n")

# A letter, then letters/digits; dots only with something after them ("Node.js",
# but "Rust" from "Rust."); a trailing + or # ("C++", "C#"). Slashes, hyphens and
# apostrophes separate words: "CI/CD" is CI and CD, "Go-based" is Go and based.
# Not right after a digit: the MB in "800MB" is a unit.
_WORD = re.compile(r"(?<!\w)[^\W\d_]\w*(?:\.\w+)*[+#]*")

# shaped like names, but never one
_NOT_NAMES = {"I", "e.g", "i.e"}

# Name-like words that say nothing about which technology was used, so they're
# always allowed: a flag costs the letter a sentence, and honest letters use these.
# Only add terms this general -- never a product, language or tool.
_GENERIC = {"API", "HTTP", "JSON", "CRUD", "CLI", "DB"}

# Other spellings of a real name (lowercase -> as the profile spells it). One
# counts only if the real name is known: "Golang" needs "Go" in the facts.
ALIASES = {"golang": "Go", "postgres": "PostgreSQL", "pytorch": "torch"}

# The profile writes dates as "Mar 2026"; a letter may write "March 2026".
_MONTHS = (
    "january", "february", "march", "april", "may", "june",
    "july", "august", "september", "october", "november", "december",
)  # fmt: skip


# Words that make a claim stronger than its fact, one pattern per family. The LLM
# check misses them inside a sentence whose rest is true: "I have worked
# extensively on X" has a real quote about X. Kept short, from words real letters
# used and the ones the prompt forbids. Not "significantly" or "every": honest
# sentences use those ("significantly, from 800MB to 68MB").
_STRENGTHENING = [
    re.compile(rf"(?<![\w-])(?:{family})(?![\w-])", re.I)
    for family in (
        r"extensive(?:ly)?",
        r"seamless(?:ly)?",
        r"robust(?:ly|ness)?",
        r"scalab(?:le|ly|ility)",
        r"at scale|large-scale",
        r"production",
        r"production-\w+",
        r"enterprise(?:-\w+)?",
        r"high-performance",
        r"hands-on",
        r"proven",
        r"expert(?:ise|ly)?",
        r"experienced",
        r"highly",
        r"strong(?:ly)?(?!\s+typ)",
        r"deep(?:ly)?(?!\s+learning)",
        r"cutting-edge|state-of-the-art",
    )
]


# What a check flagged, with the sentence it was in: the log and the exclusion
# record are the only places a dropped sentence can be judged from. `name` is a name
# the model wasn't given, or for the LLM check, what's wrong with the sentence.
class FlaggedName(TypedDict):
    name: str
    sentence: str


def split_sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENTENCE_END.split(text) if s.strip()]


# Name-like by shape alone; whether a name is allowed is decided separately.
# A capital after the first letter (gRPC, TypeScript, AWS) or a dot inside
# (Node.js) counts anywhere. A plain capital (Rust) counts only in mid-sentence:
# a sentence's first word is capitalized anyway. In order, without repeats.
def find_names(text: str) -> list[str]:
    names = []
    for sentence in split_sentences(text):
        for i, word in enumerate(_WORD.findall(sentence)):
            capital_inside = any(c.isupper() for c in word[1:])
            capital_mid_sentence = i > 0 and word[0].isupper()
            if (capital_inside or "." in word or capital_mid_sentence) and word not in _NOT_NAMES:
                names.append(word)
    return list(dict.fromkeys(names))


# Whether a name appears in a text as a whole word: "Postgres" is not in
# "PostgreSQL", "Go" not in "MongoDB", "C" not in "C++". Lookarounds, not \b,
# which fails after a "+".
def is_known(name: str, text: str, any_case: bool = True) -> bool:
    pattern = rf"(?<!\w){re.escape(name)}(?![\w+#])"
    return re.search(pattern, text, re.IGNORECASE if any_case else 0) is not None


# The name itself, and what else would make it known: its singular ("APIs" ->
# "API"; only a lowercase s, so "NATS" stays whole), its real name ("Golang" ->
# "Go"), or the short form of a month ("March" -> "Mar").
def _spellings(name: str) -> list[str]:
    spellings = [name]
    if name.endswith("s"):
        spellings.append(name[:-1])
    if name.lower() in ALIASES:
        spellings.append(ALIASES[name.lower()])
    if name.lower() in _MONTHS:
        spellings.append(name[:3])
    return spellings


# The strengthening words in a sentence that the facts don't use, in any form of
# the same word: "robustly" in a fact allows "robust". `facts` should be the ones
# the sentence is about, or another project's "robust" would allow this one's.
def find_strengthening(sentence: str, facts: list[dict]) -> list[str]:
    text = "\n".join(f["content"] for f in facts)
    found = [
        match
        for family in _STRENGTHENING
        if (match := family.search(sentence)) and not family.search(text)
    ]
    return [m.group(0) for m in sorted(found, key=lambda m: m.start())]


# The names in a cover letter's model-written text that the model wasn't given,
# each with its sentence; empty means clean. `facts` are the ones that were in
# the prompt. The company and the candidate's own location are allowed too: they
# claim no skill. Nothing else from the posting is: that's where inventions come
# from.
def check_cover_letter(
    experience: str,
    facts: list[dict],
    company: str | None = None,
    location: str | None = None,
) -> list[FlaggedName]:
    allowed = "\n".join(
        [*(f"{f['doc_id']} {f['content']}" for f in facts), company or "", location or ""]
    )
    flagged = []
    for sentence in split_sentences(experience):
        for name in find_names(sentence):
            if not any(s in _GENERIC or is_known(s, allowed) for s in _spellings(name)):
                flagged.append(FlaggedName(name=name, sentence=sentence))
    return flagged
