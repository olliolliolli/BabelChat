"""BabelChat offline translator: Argos Translate models (open, MIT/CC) run with
ctranslate2 + sentencepiece only. No key, no limit, no internet after the
model is downloaded. Other pairs go through English (de -> en -> uk).

Game terms are protected: set MMO phrases (lfg, inv, wts ...) are never
translated, slang is normalized to plain English first (хил -> healer) and
names like Strat or Deadmines are kept as they are."""
import os, re, json, zipfile, threading, urllib.request

LANGS = ['en', 'uk', 'de', 'fr', 'es', 'it', 'pt', 'ru', 'pl']
APPDIR = os.path.join(os.environ.get('APPDATA', '.'), 'BabelChat', 'models')
INDEX = 'https://raw.githubusercontent.com/argosopentech/argospm-index/main/index.json'
HERE = os.path.dirname(os.path.abspath(__file__))

# ---------- what never gets translated ----------
# set MMO phrases understood by everyone: a message made only of these is shown as is
SET_PHRASES = set('''lfg lfm wts wtb wtt inv invite pls plz ty thx thanks np gg wp brb afk oom omw ok k lol
lmao rofl gl hf glhf ty4 tyvm grats gz gratz cya bb sry sorry pst pm whisper w lf tank heal healer dps
dd rdy ready go wipe pull res rez summ summon need greed pass loot ninja aoe cc buff debuff mt ot hp mana
xp ilvl bis cd cds kek ez re hi hello hey yo sup o/ :) :( :d xd'''.split())
# names and terms kept as written (protected inside a sentence)
KEEP = set('''tank heal healer dps dd aoe cc mt ot bis ilvl xp hp
strat strath scholo scholomance brd lbrs ubrs dm mc ony zg bwl aq naxx sm rfc rfk rfd uld zf st mara
deadmines wc vc sfk bfd gnomer'''.split())
# slang -> plain English before translating (per source language)
SLANG = {
 'ru': {'хил': 'healer', 'хилер': 'healer', 'танк': 'tank', 'дд': 'dps', 'дпс': 'dps', 'данж': 'dungeon',
        'инст': 'dungeon', 'го': 'lets go', 'пати': 'group', 'пт': 'group', 'лут': 'loot', 'шмот': 'gear',
        'вайп': 'wipe', 'пул': 'pull', 'кач': 'leveling', 'ап': 'level up', 'нид': 'need', 'грид': 'greed',
        'плиз': 'please', 'пж': 'please', 'спс': 'thanks', 'мертвые копи': 'Deadmines', 'копи': 'Deadmines'},
 'uk': {'хіл': 'healer', 'хілер': 'healer', 'танк': 'tank', 'дд': 'dps', 'данж': 'dungeon', 'го': 'lets go',
        'паті': 'group', 'лут': 'loot', 'шмот': 'gear', 'вайп': 'wipe', 'пул': 'pull', 'кач': 'leveling',
        'пліз': 'please', 'спс': 'thanks', 'дяк': 'thanks'},
 'de': {'runde': 'run', 'heiler': 'healer', 'tank': 'tank', 'gruppe': 'group', 'dd': 'dps'},
 'pl': {'hil': 'healer', 'healer': 'healer', 'tank': 'tank', 'grupa': 'group', 'dzięki': 'thanks'},
}

# ---------- language detection (short chat lines) ----------
STOP = {
 'en': 'the and you is are for to of in it that this have with what who anyone need sell buy where how can',
 'de': 'der die das und ist ich du nicht mit wer wie was ein eine noch auch hat brauchen suche',
 'fr': 'le la les et est je tu pas avec qui que une des pour cherche besoin vends merci',
 'es': 'el la los las y es yo tu no con que una para busco necesito vendo gracias quien donde',
 'it': 'il lo la gli e che non con per una sono cerco serve vendo grazie chi dove',
 'pt': 'o a os as e que não com uma para eu você procuro preciso vendo obrigado quem onde',
 'pl': 'i w nie na się że jest do co jak kto mam szukam potrzebny sprzedam dzięki gdzie',
}
STOP = {k: set(v.split()) for k, v in STOP.items()}
UK_WORDS = set("й з зі же_нема це що як але та чи щоб або вже ще бо тут там так дуже від мене тебе його вона вони ми ви ти він хто де коли нема немає треба можна буде було добре дякую привіт потрібен потрібна потрібно шукаю йде йду іде піду підемо зараз давай давайте теж також тому чого нащо навіщо зробити хочу маю є".split())
RU_WORDS = set("и с со ли же это что как но или чтобы уже еще потому тут там очень от меня тебя его она они мы вы ты он кто где когда нет надо можно будет было хорошо спасибо привет нужен нужна нужно нужны ищу идет иду пойду пойдем сейчас щас давай давайте тоже также зачем почему сделать хочу есть кого".split())
def detect(text):
    t = text.lower()
    if re.search('[а-яёіїєґ]', t):
        if re.search('[іїєґ]', t): return 'uk'
        if re.search('[ыэъё]', t): return 'ru'
        # no letter of its own ("гноми це чади"): the common words decide
        w = set(re.findall(r"[а-яґєії']+", t))
        uk, ru = len(w & UK_WORDS), len(w & RU_WORDS)
        if uk > ru: return 'uk'
        if ru > uk: return 'ru'
        return 'cyr'   # cannot tell Ukrainian from Russian: such text is not translated between them
    if re.search('[ąćęłńśźż]', t): return 'pl'
    if re.search('[äöüß]', t): return 'de'
    if re.search('[ãõç]', t): return 'pt'
    if re.search('[ñ¿¡]', t): return 'es'
    words = re.findall(r"[a-zàâéèêëîïôùûœ']+", t)
    best, score = 'en', 0
    for lang, sw in STOP.items():
        s = sum(1 for w in words if w in sw)
        if s > score: best, score = lang, s
    if score == 0 and re.search('[àâéèêëîïôùûœ]', t): return 'fr'
    return best

# the user's corrections (BabelChat's dictionary.json), set by set_user():
# slang {src: {word: english}}, keep {words}, fix {dst: [(find, replace)]},
# exact {dst: {message: translation}}, set {words understood by everyone}
USER = {'slang': {}, 'keep': set(), 'fix': {}, 'exact': {}, 'set': set()}
_keep_rx = None
def set_user(u):
    global USER, _keep_rx
    USER = u; _keep_rx = None
def keep_rx():
    global _keep_rx
    if _keep_rx is None:
        words = KEEP | USER['keep'] | GLOSS_PROTECT
        _keep_rx = re.compile(r'(?i)\b(' + '|'.join(sorted(map(re.escape, words), key=len, reverse=True)) + r')\b')
    return _keep_rx
def exact_key(text): return re.sub(r'\s+', ' ', text.strip().lower())

def is_set_phrase(text):
    words = re.findall(r"[\w/:()']+", text.lower())
    return bool(words) and all(w in SET_PHRASES or w in USER['set'] or w.isdigit() for w in words)

# ---------- models ----------
_index, _models, _lock = None, {}, threading.Lock()
def _get_index():
    global _index
    if _index is None:
        _index = json.load(urllib.request.urlopen(INDEX, timeout=30))
    return _index
def model_dir(a, b): return os.path.join(APPDIR, f'{a}_{b}')
def have(a, b): return os.path.isdir(os.path.join(model_dir(a, b), 'model'))
def download(a, b, progress=None):
    """Download the a->b Argos package (~100 MB) into the app folder."""
    if have(a, b): return True
    pkg = next((p for p in _get_index() if p['from_code'] == a and p['to_code'] == b), None)
    if not pkg: return False
    os.makedirs(APPDIR, exist_ok=True)
    tmp = model_dir(a, b) + '.argosmodel'
    ok = False
    for url in pkg['links']:   # several mirrors; some refuse plain clients
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0 BabelChat'})
            with urllib.request.urlopen(req, timeout=120) as r, open(tmp, 'wb') as f:
                while True:
                    chunk = r.read(1 << 20)
                    if not chunk: break
                    f.write(chunk)
                    if progress: progress(f.tell())
            ok = True; break
        except Exception:
            continue
    if not ok: return False
    with zipfile.ZipFile(tmp) as z:
        root = z.namelist()[0].split('/')[0]
        z.extractall(APPDIR + '/_x')
    os.replace(os.path.join(APPDIR, '_x', root), model_dir(a, b))
    os.remove(tmp)
    return True
def _load(a, b):
    with _lock:
        if (a, b) not in _models:
            import ctranslate2
            from argostranslate.tokenizer import SentencePieceTokenizer, BPETokenizer
            d = model_dir(a, b)
            sp = os.path.join(d, 'sentencepiece.model')
            tok = SentencePieceTokenizer(sp) if os.path.exists(sp) else BPETokenizer(os.path.join(d, 'bpe.model'), a, b)
            meta = json.load(open(os.path.join(d, 'metadata.json'), encoding='utf-8'))
            _models[(a, b)] = (ctranslate2.Translator(os.path.join(d, 'model'), device='cpu', inter_threads=1, intra_threads=2),
                               tok, meta.get('target_prefix') or '')
        return _models[(a, b)]
def _mt(text, a, b):
    tr, tok, prefix = _load(a, b)
    toks = tok.encode(text)
    tp = [[prefix]] if prefix else None
    res = tr.translate_batch([toks], target_prefix=tp, beam_size=2, max_decoding_length=256)
    out = res[0].hypotheses[0]
    if prefix and out and out[0] == prefix: out = out[1:]
    return tok.decode(out).strip()

def pairs_needed(src, dst):
    if src == dst: return []
    if 'en' in (src, dst): return [(src, dst)]
    return [(src, 'en'), ('en', dst)]

# ---------- translate a chat message ----------
# game names (items, quests, NPCs from the ATT database) stay in English
NAMES = set()
for _p in (os.path.join(getattr(__import__('sys'), '_MEIPASS', HERE), 'names.json'), os.path.join(HERE, 'names.json')):
    if os.path.exists(_p):
        NAMES = set(json.load(open(_p, encoding='utf-8'))); break
# only these stay untouched at the start / end of a message ("wts ... 5g pst")
EDGE = set()   # (was: trade words kept untranslated at the edges; now the game dictionary translates them)
# The game dictionary (gamedict.json, shipped with the program): MMO / WoW / gamer slang per language
# -> plain English before translating, words everyone understands, and the glossary: English game
# terms and place names -> the name a reader of each language knows (protected from the model).
GAME = {'slang': {}, 'set_phrases': [], 'glossary': {}}
for _p in (os.path.join(getattr(__import__('sys'), '_MEIPASS', HERE), 'gamedict.json'), os.path.join(HERE, 'gamedict.json')):
    if os.path.exists(_p):
        GAME.update(json.load(open(_p, encoding='utf-8'))); break
GLOSS = {k.lower(): v for k, v in GAME['glossary'].items() if isinstance(v, dict)}
GAME_FIX = {l: sorted(d.items(), key=lambda p: -len(p[0])) for l, d in (GAME.get('fix') or {}).items()}
# protected from the model: names and abbreviations (written with a capital: Deadmines, SW, BRD) and game
# terms the model gets wrong; ordinary words (group, party, level) are left to the model, which inflects them
TERMS = set('healer heal heals dps tank tanks aggro threat buff buffs debuff debuffs mob mobs loot wipe pull rez res summon '
            'summons cooldown cd aoe cc boss trash add adds kite enchanter enchanting enchant mats crit spec gear raid '
            'dungeon instance guild mage mages warrior warriors priest priests rogue rogues hunter hunters '
            'warlock warlocks druid druids shaman shamans paladin paladins bracer bracers tip tips lockbox lockboxes'.split())
# abbreviations (DM, IF, ST, SW) are words too ("dm me", "if", "1st"): only written in capitals they are names
ABBR = {k for k in GAME['glossary'] if k.isupper() and len(k) <= 5}
# Places (dungeons, raids, zones, cities) keep the English name for languages the game has no
# official translation in (user's rule): uk, pl. Other readers get the official name; terms are translated for all.
NO_OFFICIAL = {'uk', 'pl'}
CAPS_TERMS = {'CC', 'AoE', 'AH', 'BoE', 'BoP', 'BG', 'XP', 'Alliance', 'Horde', 'PvP', 'PvE'}
PLACES = {k.lower() for k in GAME['glossary'] if any(c.isupper() for c in k) and k not in CAPS_TERMS}
GLOSS_PROTECT = {k.lower() for k in GAME['glossary'] if any(c.isupper() for c in k) and k not in ABBR} | (TERMS & set(GLOSS))
_abbr_rx = re.compile(r'\b(' + '|'.join(sorted(map(re.escape, ABBR), key=len, reverse=True)) + r')\b') if ABBR else None
for _k in list(GLOSS):   # 'The Deadmines' is also found as 'Deadmines'
    if _k.startswith('the ') and _k[4:] not in GLOSS:
        GLOSS[_k[4:]] = GLOSS[_k]
        if _k in GLOSS_PROTECT: GLOSS_PROTECT.add(_k[4:])
SET_PHRASES |= {w.lower() for w in GAME['set_phrases']}
for _l, _d in GAME['slang'].items():
    SLANG[_l] = dict({k.lower(): v for k, v in _d.items()}, **SLANG.get(_l, {}))

def _protect_names(t, kept):
    """Longest game names first; a name counts only when it is written with a
    capital letter (so ordinary words that are also quest names stay text)."""
    words = re.findall(r"\S+", t)
    out, i = [], 0
    while i < len(words):
        hit = 0
        for n in range(min(6, len(words) - i), 0, -1):
            span = words[i:i + n]
            key = re.sub(r"[^\w' :-]", '', ' '.join(span)).lower().strip()
            if key in NAMES and (span[0][:1].isupper() or n >= 2):
                hit = n; break
        if hit:
            trail = re.search(r"[^\w']+$", words[i + hit - 1])
            name = ' '.join(words[i:i + hit])
            if trail: name = name[:-len(trail.group(0))]
            kept.append(name); out.append(f'#{len(kept) - 1}' + (trail.group(0) if trail else '')); i += hit
        else:
            out.append(words[i]); i += 1
    return ' '.join(out)

def translate(text, dst, src=None, trace=None):
    """Returns the translation, or None when nothing should be shown
    (same language, set phrase, no model). trace (a dict) gets every step for the
    translation journal: src, norm (text sent to the model), pivot (the English in
    between), kept (protected names), why (ok / the reason there is no translation)."""
    tr = trace if trace is not None else {}
    if not text: tr['why'] = 'empty'; return None
    ex = USER['exact'].get(dst, {}).get(exact_key(text))
    if ex:   # a ready translation from the dictionary
        tr['src'] = src or detect(text); tr['why'] = 'exact'; return ex
    if is_set_phrase(text): tr['why'] = 'set phrase'; return None
    src = src or detect(text); tr['src'] = src
    if src == dst: tr['why'] = 'same language'; return None
    if src == 'cyr':
        if dst in ('uk', 'ru'): tr['why'] = 'uk or ru, not sure'; return None
        src = tr['src'] = 'ru'   # for other readers the Russian model is the closer guess
    words = text.split()
    i, j = 0, len(words)
    def fixed(w):
        w2 = re.sub(r"[^\w'/]", '', w.lower())
        return w2 in EDGE or bool(re.fullmatch(r'\d+[gsc]?|x\d+|\d+x', w2))
    while i < j and fixed(words[i]): i += 1
    while j > i and fixed(words[j - 1]): j -= 1
    if i == j: tr['why'] = 'only trade words'; return None
    head, tail = ' '.join(words[:i]), ' '.join(words[j:])
    t = ' '.join(words[i:j])
    kept = []
    t = _protect_names(t, kept)
    def prot(m):
        kept.append(m.group(0)); return f'#{len(kept) - 1}'
    # names, abbreviations (capitals) and game terms first: slang must not expand them ("dps", "DM")
    if _abbr_rx: t = _abbr_rx.sub(prot, t)
    t = keep_rx().sub(prot, t)
    # slang -> plain words, longest first (the user's dictionary wins)
    slang = dict(SLANG.get(src, {})); slang.update(USER['slang'].get(src, {}))
    for k in sorted(slang, key=len, reverse=True):
        t = re.sub(r'(?i)(?<![\w#])' + re.escape(k) + r'(?![\w])', lambda m, v=slang[k]: v, t)
    t = keep_rx().sub(prot, t)   # terms the slang brought in ("хил" -> "healer")
    tr['norm'], tr['kept'] = t, list(kept)
    if not re.sub(r'#\d+|[\W_]', '', t):   # only names / numbers left: nothing to translate
        tr['why'] = 'only names'; return None
    for a, b in pairs_needed(src, dst):
        if not have(a, b): tr['why'] = 'no model'; return None
        t = _mt(t, a, b)
        if b == 'en' and dst != 'en': tr['pivot'] = t
    # the model may renumber the placeholders (#0 -> #1): then they are filled in the order they appear
    found = [int(n) for n in re.findall(r'#\s*(\d+)', t)]
    if sorted(set(found)) != list(range(len(kept))) or len(found) != len(kept):
        it = iter(range(len(kept)))
        t = re.sub(r'#\s*\d+', lambda m: '#%d' % next(it, 999), t)
    for k, w in enumerate(kept):
        g = GLOSS.get(w.lower()) or GLOSS.get(w.lower().removeprefix('the '))
        if g and w.upper() in ABBR and w != w.upper(): g = None   # 'dm', 'st' in small letters: not the place
        place = w.lower() in PLACES or w.lower().removeprefix('the ') in PLACES
        if g and g.get(dst) and not (place and dst in NO_OFFICIAL): w = g[dst]   # the reader's own name (places: official only)
        t = re.sub(rf'#\s*{k}(?!\d)', lambda m, w=w: w, t)
    t = re.sub(r'#\s*999', '', t)
    # a model gone round in circles (long ads with odd symbols): better no translation than that
    if len(t) > 2.5 * len(text) + 30 or re.search(r'(.{6,}?)(?:\s*\1){3,}', t) or t.count('⁇') > 3:
        tr['why'] = 'garbage'; return None
    out = ' '.join(x for x in (head, t, tail) if x)
    # the user's fixes in the finished text (whole words when the key is a word)
    for k, v in GAME_FIX.get(dst, []) + list(USER['fix'].get(dst, [])):   # the game dictionary's, then the user's
        rx = (r'(?<!\w)' if k[:1].isalnum() else '') + re.escape(k) + (r'(?!\w)' if k[-1:].isalnum() else '')
        out = re.sub('(?i)' + rx, lambda m, v=v: v, out)
    tr['why'] = 'ok'
    return out

# ---------- notes for the language model (llm.py): the names and terms of this message ----------
def hints(text, dst):
    """'IF -> Стальгорн', 'Tanaris: keep the English name' ... for the game words found in the text"""
    seen, notes = set(), []
    rxs = ([_abbr_rx] if _abbr_rx else []) + [keep_rx()]
    for rx in rxs:
        for m in rx.finditer(text):
            w = m.group(0); k = w.lower()
            if k in seen: continue
            seen.add(k)
            g = GLOSS.get(k) or GLOSS.get(k.removeprefix('the '))
            if not g or (w.upper() in ABBR and w != w.upper()): continue
            place = k in PLACES or k.removeprefix('the ') in PLACES
            if place and dst in NO_OFFICIAL: notes.append('%s: keep it in English as written' % w)
            elif g.get(dst) and g[dst].lower() != k: notes.append('%s -> %s' % (w, g[dst]))
    # the meaning of slang and abbreviations in the message (the model mixed up WTB and WTS)
    src = detect(text)
    sl = dict(SLANG.get(src, {})); sl.update(USER['slang'].get(src, {}))
    low = text.lower()
    for k, v in sorted(sl.items(), key=lambda p: -len(p[0])):
        if len(notes) >= 16: break
        if k in seen or len(k) > 12: continue
        if re.search(r'(?<![\w#])' + re.escape(k) + r'(?![\w])', low):
            seen.add(k); notes.append('%s means "%s"' % (k.upper() if len(k) <= 4 else k, v))
    for w in ('greed', 'need'):   # loot rolls stay as in the game
        if re.search(r'\b%s\b' % w, low) and 'roll' in low: notes.append('%s roll: keep the word %s' % (w.title(), w.title()))
    return notes[:16]
