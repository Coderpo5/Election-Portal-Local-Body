"""Write Malayalam names in English letters.

The TREND service only publishes candidate names in Malayalam. The result here
is a readable approximation, not an official spelling: initials and common
names use their usual Kerala spelling, everything else follows phonetic rules.
"""

import re
import unicodedata
from functools import lru_cache

# How the names of English letters are written in Malayalam ("കെ" is the initial K).
LETTERS = {
    'എ': 'A', 'ഏ': 'A', 'ബി': 'B', 'സി': 'C', 'ഡി': 'D', 'ഇ': 'E', 'ഈ': 'E', 'എഫ്': 'F', 'ജി': 'G',
    'എച്ച്': 'H', 'എച്': 'H', 'ഐ': 'I', 'ജെ': 'J', 'കെ': 'K', 'എൽ': 'L',
    'എം': 'M', 'എൻ': 'N', 'ഒ': 'O', 'ഓ': 'O', 'പി': 'P', 'ക്യു': 'Q', 'ആർ': 'R', 'എസ്': 'S',
    'എസ്സ്': 'S', 'ടി': 'T', 'റ്റി': 'T', 'യു': 'U', 'വി': 'V', 'ഡബ്ല്യു': 'W', 'ഡബ്ള്യു': 'W',
    'എക്സ്': 'X', 'വൈ': 'Y', 'ഇസഡ്': 'Z',
}
# Initials typed without a space ("കെപി"). One part must be a letter that does not
# occur in short names, because "സിജി" is the name Siji and not C G.
JOINED_PART = re.compile('|'.join(sorted(LETTERS, key=len, reverse=True)))
JOINED = re.compile('(?:%s){2,3}' % JOINED_PART.pattern)
JOINED_HINT = re.compile('കെ|എം|എൻ|എസ്|ആർ|എച്ച്')

# Usual spellings the phonetic rules would miss.
NAMES = {
    'അഡ്വ': 'Adv', 'അഡ്വക്കേറ്റ്': 'Advocate', 'ഡോ': 'Dr', 'പ്രൊഫ': 'Prof', 'ശ്രീമതി': 'Smt',
    'ടീച്ചർ': 'Teacher', 'റ്റീച്ചർ': 'Teacher', 'മാസ്റ്റർ': 'Master', 'മാഷ്': 'Mash',
    'എഞ്ചിനീയർ': 'Engineer', 'സിസ്റ്റർ': 'Sister', 'മെമ്പർ': 'Member',
    'തോമസ്': 'Thomas', 'ജോസഫ്': 'Joseph', 'മാത്യു': 'Mathew', 'ജോൺ': 'John', 'ജോൺസൺ': 'Johnson',
    'ജോർജ്': 'George', 'ജോർജ്ജ്': 'George', 'വർഗീസ്': 'Varghese', 'വർഗ്ഗീസ്': 'Varghese',
    'സെബാസ്റ്റ്യൻ': 'Sebastian', 'ജേക്കബ്': 'Jacob', 'മേരി': 'Mary', 'ബേബി': 'Baby', 'ജോയി': 'Joy',
    'ജോയ്': 'Joy', 'റോയി': 'Roy', 'റോയ്': 'Roy', 'പോൾ': 'Paul', 'ജെയിംസ്': 'James', 'ജയിംസ്': 'James',
    'ആൻ്റണി': 'Antony', 'ആന്റണി': 'Antony', 'ആൻറണി': 'Antony', 'ഫിലിപ്പ്': 'Philip', 'ഫിലിപ്': 'Philip',
    'എബ്രഹാം': 'Abraham', 'അബ്രഹാം': 'Abraham', 'സണ്ണി': 'Sunny', 'ബെന്നി': 'Benny', 'ജോണി': 'Johnny',
    'ടോമി': 'Tomy', 'ജോളി': 'Jolly', 'മോളി': 'Molly', 'ലിസി': 'Lissy', 'ജെസ്സി': 'Jessy', 'ജെസി': 'Jessy',
    'ആനി': 'Annie', 'അലക്സ്': 'Alex', 'സേവ്യർ': 'Xavier', 'പൗലോസ്': 'Paulose', 'കുര്യൻ': 'Kurian',
    'ചെറിയാൻ': 'Cherian', 'ജാൻസി': 'Jancy', 'ജോസ്': 'Jose', 'ഡേവിഡ്': 'David', 'സ്റ്റീഫൻ': 'Stephen',
    'മൈക്കിൾ': 'Michael', 'ഫ്രാൻസിസ്': 'Francis', 'ലൂക്കോസ്': 'Lukose', 'മറിയം': 'Mariyam',
    'മുഹമ്മദ്': 'Muhammed', 'അഹമ്മദ്': 'Ahammed', 'അബ്ദുൾ': 'Abdul', 'അബ്ദുൽ': 'Abdul', 'അബ്ദുള്ള': 'Abdulla',
    'അഷറഫ്': 'Ashraf', 'അഷ്റഫ്': 'Ashraf', 'ഫാത്തിമ': 'Fathima', 'ആയിഷ': 'Ayisha', 'യൂസഫ്': 'Yousuf',
    'ബഷീർ': 'Basheer', 'ഹുസൈൻ': 'Hussain', 'റഹ്മാൻ': 'Rahman', 'സൈനബ': 'Sainaba',
    'നായർ': 'Nair', 'പിള്ള': 'Pillai', 'രാജ്': 'Raj', 'ലാൽ': 'Lal', 'മോൾ': 'Mol', 'മണി': 'Mani',
    'മേഴ്സി': 'Mercy', 'പീറ്റർ': 'Peter', 'മാർട്ടിൻ': 'Martin', 'അഗസ്റ്റിൻ': 'Augustine', 'ഏബ്രഹാം': 'Abraham',
    'കുര്യാക്കോസ്': 'Kuriakose', 'ചാക്കോ': 'Chacko', 'ആലീസ്': 'Alice', 'സൂസൻ': 'Susan', 'വിൽസൺ': 'Wilson',
    'വിൽസൻ': 'Wilson', 'സൈമൺ': 'Simon', 'പ്രിൻസ്': 'Prince', 'ഡെയ്സി': 'Daisy', 'എലിസബത്ത്': 'Elizabeth',
    'വർക്കി': 'Varkey', 'റോസ്': 'Rose', 'എൽസി': 'Elsy', 'എബി': 'Eby', 'ഷൈൻ': 'Shine', 'മൊയ്തീൻ': 'Moideen',
    'ലില്ലി': 'Lilly', 'ലിസ്സി': 'Lissy', 'ഷേർളി': 'Sherly', 'ഷേർലി': 'Sherly', 'മഞ്ചു': 'Manju', 'അഞ്ചു': 'Anju',
    'ജോബി': 'Joby', 'സൂര്യ': 'Surya', 'റഫീഖ്': 'Rafeeq', 'സിദ്ദിഖ്': 'Siddiq', 'സാദിഖ്': 'Sadiq',
    'മാത്യൂ': 'Mathew', 'മാത്യൂസ്': 'Mathews', 'അലക്സാണ്ടർ': 'Alexander', 'ലോറൻസ്': 'Lawrence',
    'വിൻസെൻറ്': 'Vincent', 'വിൻസെന്റ്': 'Vincent', 'വിൻസെൻ്റ്': 'Vincent', 'ശാമുവേൽ': 'Samuel', 'സാമുവൽ': 'Samuel',
    'ഡാനിയേൽ': 'Daniel', 'മാനുവൽ': 'Manuel', 'ഡേവിസ്': 'Davis', 'ഡേവീസ്': 'Davis', 'ഐസക്ക്': 'Isaac',
    'ഐസക്': 'Isaac', 'റാഫേൽ': 'Raphael', 'സ്റ്റാൻലി': 'Stanly', 'ജസ്റ്റിൻ': 'Justin', 'ടോണി': 'Tony',
    'ലൂസി': 'Lucy', 'ജൂലി': 'Julie', 'ഗ്രേസി': 'Gracy', 'സിസിലി': 'Cicily', 'ബോബി': 'Bobby', 'നെൽസൺ': 'Nelson',
    'ഡോളി': 'Dolly', 'ബെറ്റി': 'Betty', 'ഡൊമിനിക്': 'Dominic', 'ഷെട്ടി': 'Shetty', 'ജെയ്സൺ': 'Jaison',
    'ജോൺസൻ': 'Johnson', 'ജേക്കബ്ബ്': 'Jacob', 'വറുഗീസ്': 'Varughese', 'ഫ്രാൻസീസ്': 'Francis', 'അയ്യർ': 'Iyer',
    'അഗസ്റ്റ്യൻ': 'Augustine', 'ചാക്കോച്ചൻ': 'Chackochan', 'മരിയ': 'Maria', 'റൂബി': 'Ruby', 'ഡെന്നി': 'Denny',
    'ജിമ്മി': 'Jimmy', 'സോഫിയ': 'Sophia', 'സോഫി': 'Sophy', 'സൂസി': 'Susy', 'ഫിലോമിന': 'Philomina', 'ബോസ്': 'Bose',
    'ശശി': 'Sasi', 'ശശിധരൻ': 'Sasidharan', 'ശശികുമാർ': 'Sasikumar', 'ശശികല': 'Sasikala', 'ശിവൻ': 'Sivan',
    'ശിവദാസൻ': 'Sivadasan', 'സുരേഷ്ബാബു': 'Suresh Babu', 'അനിൽകുമാർ': 'Anilkumar', 'ലക്ഷ്മി': 'Lakshmi',
}

VOWELS = dict(zip('അആഇഈഉഊഋഎഏഐഒഓഔ', 'a a i ee u oo ri e e ai o o ou'.split()))
SIGNS = dict(zip('ാിീുൂൃെേൈൊോൌൗ', 'a i ee u oo ri e e ai o o ou ou'.split()))
CONSONANTS = dict(zip(
    'കഖഗഘങചഛജഝഞടഠഡഢണതഥദധനപഫബഭമയരറലളഴവശഷസഹ',
    'k kh g gh ng ch chh j jh nj t th d dh n th th d dh n p f b bh m y r r l l zh v sh sh s h'.split()))
CHILLU = dict(zip('ൺൻർൽൾൿ', 'n n r l l k'.split()))
CLUSTERS = {
    'ച്ച': 'ch', 'ച്ഛ': 'ch', 'ത്ത': 'th', 'ത്ഥ': 'th', 'ദ്ധ': 'dh', 'ങ്ങ': 'ng', 'ഞ്ഞ': 'nj', 'ങ്ക': 'nk',
    'ഞ്ച': 'nch', 'ഞ്ജ': 'nj', 'ണ്ട': 'nd', 'മ്പ': 'mb', 'റ്റ': 'tt', 'ന്റ': 'nt', 'ൻ്റ': 'nt', 'ൻറ': 'nt',
    'ണ്ഠ': 'nd', 'ററ': 'tt', 'ളള': 'll', 'ശ്വ': 'sw', 'സ്വ': 'sw', 'ക്ഷ': 'ksh', 'ശ്ര': 'sr', 'ഷ്ഷ': 'sh', 'ശ്ശ': 'ss', 'ജ്ജ': 'jj',
}
VIRAMA = '\u0d4d'
WORD = re.compile('[\u0d00-\u0d7f]+')
# Typing slips in the source: old-style chillus and digits that look like letters.
FIXES = [('ണ്\u200d', 'ൺ'), ('ന്\u200d', 'ൻ'), ('ര്\u200d', 'ർ'), ('റ്\u200d', 'ർ'), ('ല്\u200d', 'ൽ'),
         ('ള്\u200d', 'ൾ'), ('ക്\u200d', 'ൿ'), ('ൌ', 'ൗ'), ('\u0d66', 'ം'), ('\u0d6a', 'ർ'), ('\u0d6f', 'ൻ')]


def normalize(text):
    text = unicodedata.normalize('NFC', text)
    for old, new in FIXES:
        text = text.replace(old, new)
    return re.sub('[\u200b-\u200d]', '', text)


# Spelling conventions applied before and after the letter-by-letter rules.
BEFORE = [
    (re.compile(r'ർ(.)്\1'), r'ർ\1'),              # Nirmala, not Nirmmala
    (re.compile(r'([^റ])്\1്$'), r'\1്'),          # Rasak, not Rasakk
    (re.compile(r'^റ്റ|(?<=[്ർൻൽ])റ്റ'), 'ട'),       # Justin, not Justtin
    (re.compile('പത്മ'), 'പദ്മ'),                    # Padma
    (re.compile('യ്ക്ക'), 'ക്ക'),
    (re.compile('ശശ'), 'സസ'), (re.compile('ശ(?=ിവ)'), 'സ'),                  # Sasi..., Siva...
    (re.compile('ം(?=കുമാ)'), 'മ്'),                 # Shyamkumar
]
AFTER = [
    (re.compile('(?<=n)si$'), 'cy'),                 # Jincy
    (re.compile('kutti$', re.I), 'kutty'),           # Krishnankutty
]


def phonetic(word):
    for pattern, repl in BEFORE:
        word = pattern.sub(repl, word)
    out = []
    i = 0
    while i < len(word):
        cluster = next((word[i:i + n] for n in (3, 2) if word[i:i + n] in CLUSTERS), None)
        ch = word[i]
        if cluster or ch in CONSONANTS:
            # A single ട between vowels is spoken and written as d (Thadathil).
            soft = (not cluster and ch in 'ടഠ' and i and word[i - 1] != VIRAMA
                    and word[i - 1] not in CHILLU and word[i + 1:i + 2] != VIRAMA)
            out.append(CLUSTERS[cluster] if cluster else 'd' if soft else CONSONANTS[ch])
            i += len(cluster) if cluster else 1
            nxt = word[i] if i < len(word) else ''
            if nxt in SIGNS and nxt:
                out.append(SIGNS[nxt])
                i += 1
            elif nxt == VIRAMA:
                i += 1
            else:
                out.append('a')
            continue
        if ch == 'ം':
            out.append('n' if word[i + 1:i + 2] in ('ക', 'ഗ', 'ഘ') and word[i + 1:] else 'm')
        else:
            out.append(VOWELS.get(ch) or CHILLU.get(ch) or SIGNS.get(ch) or '')
        i += 1
    return ''.join(out)


@lru_cache(maxsize=50_000)
def word_to_english(word):
    if word in LETTERS:
        return LETTERS[word]
    if word in NAMES:
        return NAMES[word]
    if JOINED.fullmatch(word) and JOINED_HINT.search(word):
        return ' '.join(LETTERS[part] for part in JOINED_PART.findall(word))
    text = phonetic(word)
    for pattern, repl in AFTER:
        text = pattern.sub(repl, text)
    return text[:1].upper() + text[1:]


def to_english(text):
    """'കെ. സുരേഷ്' -> 'K. Suresh'. Text without Malayalam is returned unchanged."""
    if not text or not WORD.search(text):
        return text
    text = ' '.join(WORD.sub(lambda m: word_to_english(m.group()), normalize(text)).split())
    return re.sub(r'\s+(?=[.,)])|(?<=\()\s+', '', text)
