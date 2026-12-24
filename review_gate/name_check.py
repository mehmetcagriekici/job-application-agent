# The Controller's code check: names in the cover letter's model-written text
# that the model wasn't given. No LLM, no files -- see README.md.

import re

# A sentence ends at . ! or ? followed by whitespace, so the dot in "Node.js"
# doesn't end one, and neither do "e.g." and "i.e.". A blank line ends one too.
_SENTENCE_END = re.compile(r"(?<=[.!?])(?<!e\.g\.)(?<!i\.e\.)\s+|\n\s*\n")

# A letter, then letters/digits; dots only with something after them ("Node.js",
# but "Rust" from "Rust."); a trailing + or # ("C++", "C#"). Slashes, hyphens and
# apostrophes separate words: "CI/CD" is CI and CD, "Go-based" is Go and based.
_WORD = re.compile(r"[^\W\d_]\w*(?:\.\w+)*[+#]*")

# shaped like names, but never one
_NOT_NAMES = {"I", "e.g", "i.e"}


# Name-like by shape alone; whether a name is allowed is decided separately.
# A capital after the first letter (gRPC, TypeScript, AWS) or a dot inside
# (Node.js) counts anywhere. A plain capital (Rust) counts only in mid-sentence:
# a sentence's first word is capitalized anyway. In order, without repeats.
def find_names(text: str) -> list[str]:
    names = []
    for sentence in _SENTENCE_END.split(text):
        for i, word in enumerate(_WORD.findall(sentence)):
            capital_inside = any(c.isupper() for c in word[1:])
            capital_mid_sentence = i > 0 and word[0].isupper()
            if (capital_inside or "." in word or capital_mid_sentence) and word not in _NOT_NAMES:
                names.append(word)
    return list(dict.fromkeys(names))


# Whether a name find_names() returned appears in the text the model was allowed
# to use: whole word, any case. "Postgres" is not in "PostgreSQL", "Go" not in
# "MongoDB", "C" not in "C++". Lookarounds, not \b, which fails after a "+".
def is_known(name: str, allowed_text: str) -> bool:
    pattern = rf"(?<!\w){re.escape(name)}(?![\w+#])"
    return re.search(pattern, allowed_text, re.IGNORECASE) is not None


# The names in a cover letter draft that the model wasn't given; empty means
# clean. `facts` are the ones that were in the prompt, `requirements` the
# posting's years requirements quoted in it. stack_gap may also name what a
# requirement names -- that's its job ("None of my projects has used Kotlin.").
# The company's own name is allowed in both: mentioning it claims no skill, and a
# flag excludes the job for good. Nothing else from the posting is allowed:
# that's where inventions come from.
def check_cover_letter(
    experience: str,
    stack_gap: str | None,
    facts: list[dict],
    requirements: list[str],
    company: str | None = None,
) -> list[str]:
    allowed = "\n".join([*(f"{f['doc_id']} {f['content']}" for f in facts), company or ""])
    allowed_in_gap = "\n".join([allowed, *requirements])
    flagged = [n for n in find_names(experience) if not is_known(n, allowed)]
    flagged += [n for n in find_names(stack_gap or "") if not is_known(n, allowed_in_gap)]
    return list(dict.fromkeys(flagged))
