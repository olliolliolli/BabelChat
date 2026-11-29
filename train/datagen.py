"""Training data for BabelChat's own translator (dev tool, not part of the program).

Real chat from the game is the base; the local teacher model (Gemma via llama.cpp, llm.py)
1) writes variations of each real message (same language and style, other items, dungeons,
   prices, classes) and 2) translates everything into every language (back-translation: the
   translations are also sources in their language). Every step appends to a JSONL file and
   skips what is done, so it can be stopped and resumed (a night on the video card).
  python datagen.py seeds | vary [max] | translate [max] | stats | all"""
import os, re, sys, json, glob, time, random, hashlib
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import offline, llm, engine

DATA = os.path.join(HERE, 'data')
SEEDS, VARY, PAIRS = (os.path.join(DATA, n) for n in ('seeds.jsonl', 'vary.jsonl', 'pairs.jsonl'))
WOW = r'A:\World of Warcraft\_forever_'
LANGS = offline.LANGS
CODES = re.compile(r'\|c\w{8}|\|cn[^:|]*:|\|r|\|H[^|]*\|h|\|h|\|T[^|]*\|t|\|A[^|]*\|a')

def clean(t): return re.sub(r'\s+', ' ', CODES.sub('', t or '')).strip()
def key(t): return re.sub(r'\d+', '#', t.lower())
def load(p): return [json.loads(l) for l in open(p, encoding='utf-8')] if os.path.exists(p) else []
def add(p, rec):
    with open(p, 'a', encoding='utf-8') as f: f.write(json.dumps(rec, ensure_ascii=False) + '\n')
NOISE = re.compile(r"No player named|has come online|has gone offline|^\W*$|^(Joined|Left|Changed) Channel|^(Greed|Need|Disenchant|Transmog) Roll|^Loot:|(won|wins):|has selected (Greed|Need|Pass)|receives? loot|creates|^You (receive|create|won)")

def seeds():
    """real player messages: the addon's collection + the game's chat log"""
    os.makedirs(DATA, exist_ok=True)
    have = {key(r['text']) for r in load(SEEDS)}
    found = []
    import lupa
    for p in glob.glob(os.path.join(WOW, 'WTF', 'Account', '*', 'SavedVariables', 'BabelWoW.lua')):
        L = lupa.LuaRuntime(); L.execute(open(p, encoding='utf-8', errors='replace').read())
        col = (L.globals().BabelWoWDB or {})['collect'] if L.globals().BabelWoWDB else None
        for r in (col.values() if col else []):
            found.append((clean(r['m']), str(r['c'] or '')))
    log = os.path.join(WOW, 'Logs', 'WoWChatLog.txt')
    if os.path.exists(log):
        rx = re.compile(r'^\S+ \S+\s+(?:\[(\d+\. [^\]]+|Guild|Party|Party Leader|Raid|Raid Leader|Officer)\] )?([^:\[\]]{2,40}?)(?: says| yells)?: (.+)$')
        for line in open(log, encoding='utf-8', errors='replace'):
            m = rx.match(CODES.sub('', line.rstrip()))
            if m and ' whispers' not in line and not line[19:].startswith('To '):
                found.append((clean(m.group(3)), m.group(1) or 'SAY'))
    n = 0
    for t, chan in found:
        if len(t) < 3 or len(t) > 250 or NOISE.search(t) or key(t) in have: continue
        have.add(key(t)); n += 1
        add(SEEDS, {'id': hashlib.md5(t.encode()).hexdigest()[:12], 'text': t, 'lang': offline.detect(t),
                    'chan': re.sub(r'^\d+\. | - .*| \d+$', '', chan), 'origin': 'real'})
    print('seeds: +%d, total %d' % (n, len(have)))

def server():
    if not llm.have(): assert llm.download(), 'model download failed'
    # the 12B teacher (the live 4B model made things up in free talk, see MEMORY)
    s = llm.Server(llm.TEACHER if os.path.exists(llm.TEACHER) else None); assert s.start(), 'model server did not start'
    return s

VARY_PROMPT = ('Real message from the %s chat of World of Warcraft (classic): "%s"\n'
               'Write %d other messages that different players could really write in that chat, in the same '
               'language and the same style (abbreviations, casual tone, capitals as players use them): the same kind of '
               'offer or request with other items, dungeons, cities, classes, prices or levels. Use ONLY names from this '
               'list, never invent a name: %s\n'
               'One message per line. No numbering, no quotes, no explanations.')
# trade / group-finding messages are patterns: safe to vary. Free talk is not varied (the model invents things there).
PATTERN = re.compile(r'(?i)\b(wts|wtb|wtt|lf\d?m?|lfg|lfw|pst|summ\w*|port\w*|enchant\w*|selling|buying|tips?|продам|куплю|шукаю|ищу|нужен|потрібен)\b')
ITEM = re.compile(r'\[[^\]]{3,40}\]')

def vary(limit=None, per=5):
    srv = server()
    done = {r['seed'] for r in load(VARY)}
    all_seeds = load(SEEDS)
    items = sorted({m for s in all_seeds for m in ITEM.findall(s['text'])})
    places = [k for k in offline.GAME['glossary'] if any(c.isupper() for c in k) and len(k) > 5][:120]
    todo = [s for s in all_seeds if s['id'] not in done and s['lang'] in ('en', 'uk', 'ru') and PATTERN.search(s['text'])]
    random.seed(5); random.shuffle(todo)
    t0, n = time.time(), 0
    for s in todo[:limit]:
        names = ', '.join(random.sample(places, 25) + random.sample(items, min(20, len(items))))
        try:
            out = srv.ask([{'role': 'user', 'content': VARY_PROMPT % (s['chan'] or 'General', s['text'], per, names)}],
                          max_tokens=50 * per, temperature=0.8)
        except Exception as e:
            print('ask failed', e); continue
        seen, allowed = set(), set(names.lower().split(', '))
        for line in out.splitlines():
            v = re.sub(r'^\s*(\d+[.)]|[-*•])\s*', '', line).strip().strip('"«»')
            if not (3 <= len(v) <= 200) or key(v) in seen or key(v) == key(s['text']): continue
            if offline.detect(v) != s['lang'] and s['lang'] != 'en': continue
            if any(b.lower() not in allowed for b in ITEM.findall(v)): continue   # an invented [item]
            seen.add(key(v))
            add(VARY, {'seed': s['id'], 'id': hashlib.md5(v.encode()).hexdigest()[:12], 'text': v, 'lang': s['lang'],
                       'chan': s['chan'], 'origin': 'synthetic'})
        add(VARY, {'seed': s['id'], 'done': True}); n += 1
        if n % 20 == 0: print('vary %d/%d  %.1f s/seed' % (n, len(todo), (time.time() - t0) / n), flush=True)
    srv.proc.kill()

def translate(limit=None):
    srv = server()
    e = engine.Engine.__new__(engine.Engine); e.llm = srv
    done = {(r['id'], r['dst']) for r in load(PAIRS)}
    # real messages only (variations from the 4B teacher were incoherent: see MEMORY); 'cyr' = uk or ru, both readers skip it
    msgs = [m for m in load(SEEDS) if m['lang'] in LANGS]
    jobs = [(m, d) for m in msgs for d in LANGS if d != m['lang'] and (m['id'], d) not in done]
    t0 = time.time()
    for i, (m, d) in enumerate(jobs[:limit], 1):
        tr = {}
        try: out = e.translate_llm(m['text'], d, tr)
        except Exception as ex: out = None; tr['why'] = repr(ex)[:80]
        add(PAIRS, {'id': m['id'], 'src_lang': m['lang'], 'dst': d, 'src': m['text'], 'tgt': out if out else None,
                    'why': tr.get('why'), 'origin': m['origin'], 'chan': m.get('chan')})
        if i % 50 == 0: print('translate %d/%d  %.2f s each' % (i, len(jobs), (time.time() - t0) / i), flush=True)
    srv.proc.kill()

def stats():
    s, v, p = load(SEEDS), [r for r in load(VARY) if 'text' in r], load(PAIRS)
    import collections
    good = [r for r in p if r['tgt']]
    print('seeds %d (%s)' % (len(s), dict(collections.Counter(r['lang'] for r in s).most_common(6))))
    print('variations %d | pairs %d, usable %d' % (len(v), len(p), len(good)))
    print('usable pairs by target:', dict(collections.Counter(r['dst'] for r in good)))

if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'stats'
    arg = int(sys.argv[2]) if len(sys.argv) > 2 else None
    if cmd == 'seeds': seeds()
    elif cmd == 'vary': vary(arg)
    elif cmd == 'translate': translate(arg)
    elif cmd == 'all': seeds(); vary(); translate()
    stats()
