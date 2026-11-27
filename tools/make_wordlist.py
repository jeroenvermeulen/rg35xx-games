#!/usr/bin/env python3
"""Write pocketcoder/words.txt: English words, most frequent first, for Pocket
Coder's word suggestions.

The frequencies come from wordfreq (https://github.com/rspeer/wordfreq; code
Apache-2.0, word data CC BY-SA 4.0). It is only needed to make the list, not
on the handheld, so install it in a throwaway venv rather than .venv (which
matches the device):

    python3 -m venv /tmp/wordfreq-venv
    /tmp/wordfreq-venv/bin/pip install wordfreq
    /tmp/wordfreq-venv/bin/python tools/make_wordlist.py          # 30000 words
    /tmp/wordfreq-venv/bin/python tools/make_wordlist.py 50000    # or more

Then run the tests and ./pocketcoder/deploy.sh, which copies words.txt along.
"""
import os
import re
import sys

from wordfreq import top_n_list

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "pocketcoder", "words.txt")
WORD = re.compile(r"^[a-z]+(?:'[a-z]+)?$")
SINGLE = {"a", "i"}
# Words a keyboard shouldn't offer unprompted. Typed ones are still learned.
BLOCK = {
    "fuck", "fucking", "fucked", "fucker", "fuckers", "fucks", "motherfucker", "shit",
    "shitty", "shits", "bullshit", "bitch", "bitches", "cunt", "cunts", "dick", "dicks",
    "cock", "cocks", "pussy", "asshole", "assholes", "bastard", "bastards", "whore",
    "whores", "slut", "sluts", "fag", "fags", "faggot", "faggots", "nigger", "niggers",
    "nigga", "niggas", "retard", "retarded", "retards", "twat", "wank", "wanker", "porn",
    "porno", "tits", "boobs", "dildo", "jizz", "cum",
}

# Common misspellings in web text; a keyboard shouldn't offer them as words.
MISSPELT = {
    "teh", "dont", "didnt", "doesnt", "isnt", "arent", "wasnt", "werent", "havent",
    "hasnt", "hadnt", "couldnt", "wouldnt", "shouldnt", "youre", "theyre", "thats",
    "whats", "theres", "im", "ive", "hes", "shes", "youve", "theyve", "weve", "youll",
    "theyll", "itll", "aint", "u", "ur", "thier", "recieve", "alot", "definately",
    "seperate", "untill", "wich",
}


def capital(word):
    """wordfreq lowercases everything; "I" and "I'm" are written with a capital."""
    return "I" + word[1:] if word == "i" or word.startswith("i'") else word


def main(argv):
    n = int(argv[0]) if argv else 30000
    words = []
    for w in top_n_list("en", n):
        if WORD.match(w) and (len(w) > 1 or w in SINGLE) and w not in BLOCK | MISSPELT:
            words.append(capital(w))
    with open(OUT, "w", encoding="utf-8") as f:
        f.write("# English words, most frequent first, for Pocket Coder's suggestions.\n"
                "# Made by tools/make_wordlist.py from wordfreq "
                "(https://github.com/rspeer/wordfreq),\n"
                "# word data CC BY-SA 4.0.\n")
        f.write("\n".join(words) + "\n")
    print(f"wrote {len(words)} words to {os.path.relpath(OUT, ROOT)}")


if __name__ == "__main__":
    main(sys.argv[1:])
