#!/usr/bin/env python3
"""Write Pocket Coder's word lists, most frequent word first, for its word
suggestions: pocketcoder/words.txt (English) and pocketcoder/words-nl.txt
(Dutch).

The frequencies come from wordfreq (https://github.com/rspeer/wordfreq; code
Apache-2.0, word data CC BY-SA 4.0). It is only needed to make the lists, not
on the handheld, so install it in a throwaway venv rather than .venv (which
matches the device):

    python3 -m venv /tmp/wordfreq-venv
    /tmp/wordfreq-venv/bin/pip install wordfreq
    /tmp/wordfreq-venv/bin/python tools/make_wordlist.py          # English, 30000 words
    /tmp/wordfreq-venv/bin/python tools/make_wordlist.py nl       # Dutch, 30000 words
    /tmp/wordfreq-venv/bin/python tools/make_wordlist.py nl 50000 # or more

Then run the tests and ./pocketcoder/deploy.sh, which copies the lists along.
"""
import os
import re
import sys
import unicodedata

from wordfreq import top_n_list, zipf_frequency

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = {"en": os.path.join(ROOT, "pocketcoder", "words.txt"),
       "nl": os.path.join(ROOT, "pocketcoder", "words-nl.txt")}
NAMES = {"en": "English", "nl": "Dutch"}
WORD = {"en": re.compile(r"^[a-z]+(?:'[a-z]+)?$"),
        "nl": re.compile(r"^[a-zà-öø-ÿ]+(?:'[a-zà-öø-ÿ]+)?$")}
SINGLE = {"en": {"a", "i"}, "nl": {"u"}}
# Words a keyboard shouldn't offer unprompted. Typed ones are still learned.
BLOCK = {
    "fuck", "fucking", "fucked", "fucker", "fuckers", "fucks", "motherfucker", "shit",
    "shitty", "shits", "bullshit", "bitch", "bitches", "cunt", "cunts", "dick", "dicks",
    "cock", "cocks", "pussy", "asshole", "assholes", "bastard", "bastards", "whore",
    "whores", "slut", "sluts", "fag", "fags", "faggot", "faggots", "nigger", "niggers",
    "nigga", "niggas", "retard", "retarded", "retards", "twat", "wank", "wanker", "porn",
    "porno", "tits", "boobs", "dildo", "jizz", "cum",
}
BLOCK_NL = BLOCK - {"dick"} | {
    "kut", "kutten", "klote", "kloten", "klootzak", "klootzakken", "lul", "lullen", "pik",
    "hoer", "hoeren", "hoerenzoon", "slet", "sletten", "neuken", "neuk", "neukt",
    "neukte", "geneukt", "teringlijer", "tyfus", "godverdomme", "verdomme", "verdomd",
    "verdomde", "gvd", "kanker", "mongool", "mongolen", "flikker", "flikkers", "nikker",
    "nikkers", "neger", "negers", "negerin", "trut", "trutten", "teef", "teven", "tieten",
    "kont", "reet", "rukker", "tering", "naaktfoto's", "seks", "sex", "pornografie", "pornofilm", "penis", "vagina", "verkrachten",
    "verkracht", "verkrachting", "wijf", "wijven", "kreng", "zeik", "zeiken", "schijt",
    "stront", "strontzak",
}

# Common misspellings in web text; a keyboard shouldn't offer them as words.
MISSPELT = {
    "teh", "dont", "didnt", "doesnt", "isnt", "arent", "wasnt", "werent", "havent",
    "hasnt", "hadnt", "couldnt", "wouldnt", "shouldnt", "youre", "theyre", "thats",
    "whats", "theres", "im", "ive", "hes", "shes", "youve", "theyve", "weve", "youll",
    "theyll", "itll", "aint", "u", "ur", "thier", "recieve", "alot", "definately",
    "seperate", "untill", "wich",
}
MISSPELT_NL = {
    "eigelijk", "intresse", "interesant", "onmiddelijk", "zowiezo",
    "sowiezo", "enigste", "nieuwschierig", "tenminsten", "fotos", "autos", "videos",
    "menus", "opas", "omas", "paginas", "collegas", "programmas", "s'nachts", "s'avonds",
    "s'ochtends", "s'morgens", "s'middags", "in't", "is't", "aan't", "op't", "da's",
    "copieren", "kado", "kadootje",
}
# A word with an accent and the same word without: one of the two is dropped,
# except for these pairs, where both are words ("een" / "één").
ACCENT_PAIRS = {"één", "vóór", "hé", "hè"}
# Frequent words of English web text in the Dutch data ("the", "you") are left
# out; these look like that, but are Dutch words too.
DUTCH_TOO = {"as", "been", "he", "me", "we", "long", "open", "start",
             "stop", "level", "game", "score"}
CAPITALS_NL = set("""
nederland nederlands nederlandse nederlander nederlanders belg belgen belgisch belgische
vlaanderen vlaams vlaamse vlaming vlamingen holland hollands hollandse europa europees
europese engeland engels engelse frankrijk frans franse duitsland duits duitse duitser
duitsers spanje spaans spaanse italiaans italiaanse amerika amerikaans amerikaanse
amerikanen rusland russisch russische china chinees chinese japan japans japanse turkije
turks turkse griekenland grieks griekse polen pools poolse portugal portugees zweden
zweeds noorwegen noors denemarken deens zwitserland oostenrijk ierland schotland
afrika afrikaanse oekraïne oekraïens oekraïense israël israëlisch israëlische hawaï
amsterdam rotterdam utrecht eindhoven groningen tilburg breda nijmegen arnhem maastricht
haarlem leiden delft brussel antwerpen gent brugge leuven hasselt mechelen kortrijk
oostende genk aalst londen parijs berlijn rome madrid moskou
jan piet kees peter paul mark tom tim daan sem lucas thomas emma julia anna sophie lisa
maria johan hans henk willem david kevin
sinterklaas kerstmis pasen youtube google facebook twitter instagram minecraft nintendo
pokémon python knulli
""".split())


def plain(word):
    """The word without its accents: "ideeën" -> "ideeen"."""
    return "".join(c for c in unicodedata.normalize("NFD", word)
                   if not unicodedata.combining(c))


def english(n):
    out = []
    for w in top_n_list("en", n):
        if WORD["en"].match(w) and (len(w) > 1 or w in SINGLE["en"]) \
                and w not in BLOCK | MISSPELT:
            # wordfreq lowercases everything; "I" and "I'm" are written with a capital
            out.append("I" + w[1:] if w == "i" or w.startswith("i'") else w)
    return out


def dutch(n):
    words = [w for w in top_n_list("nl", n)
             if WORD["nl"].match(w) and (len(w) > 1 or w in SINGLE["nl"])
             and w not in BLOCK_NL | MISSPELT_NL]
    drop = set()
    for w in words:
        nl, en = zipf_frequency(w, "nl"), zipf_frequency(w, "en")
        if w not in DUTCH_TOO and en - nl > (0.0 if "'" in w else 1.5):
            drop.add(w)
        bare = plain(w)
        if bare != w and w not in ACCENT_PAIRS:
            # "hét" and "wél" are only stress: drop them. "cafe" is a sloppy
            # "café": drop that one, so the keyboard puts the accent in.
            stress = zipf_frequency(bare, "nl") - nl > 0.3
            drop.add(w if stress else bare)
    return [w[0].upper() + w[1:] if w in CAPITALS_NL or w.endswith("ië") else w
            for w in words if w not in drop]


def main(argv):
    lang = argv.pop(0) if argv and argv[0] in OUT else "en"
    n = int(argv[0]) if argv else 30000
    words = dutch(n) if lang == "nl" else english(n)
    with open(OUT[lang], "w", encoding="utf-8") as f:
        f.write(f"# {NAMES[lang]} words, most frequent first, for Pocket Coder's "
                "suggestions.\n"
                "# Made by tools/make_wordlist.py from wordfreq "
                "(https://github.com/rspeer/wordfreq),\n"
                "# word data CC BY-SA 4.0.\n")
        f.write("\n".join(words) + "\n")
    print(f"wrote {len(words)} words to {os.path.relpath(OUT[lang], ROOT)}")


if __name__ == "__main__":
    main(sys.argv[1:])
