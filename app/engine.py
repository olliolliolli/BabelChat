"""BabelChat's translation service.

One worker thread translates the messages in order (so a burst of Trade spam cannot
eat the CPU), a cache answers repeated messages at once, and two files in
%APPDATA%\\BabelChat let the translation get better over time:
- translations.jsonl - the journal: every message considered for translation, once per
  session, with each step of the translator (language found, text after slang, the English
  in between, protected names, result or the reason there is none) and the user's marks
  ("bad translation" from the window's right-click menu);
- dictionary.json - the user's corrections (slang, words to keep, fixes in the result,
  ready translations of whole messages). Saved file = used within seconds, no restart."""
import os, json, time, queue, threading, datetime
import offline, llm, re
# 'sell' in the reader's languages (a buying message must not come out as selling)
SELL_WORDS = re.compile(r'(?i)прода|verkauf|\bvend|sprzeda')

APP = os.path.join(os.environ.get('APPDATA', '.'), 'BabelChat')
DICT_P = os.path.join(APP, 'dictionary.json')
LOG_P = os.path.join(APP, 'translations.jsonl')
LOG_MAX = 20 * 1024 * 1024          # then the journal moves to translations.1.jsonl
STATUS = {'dl': None, 'dict_err': None}
LANGS = offline.LANGS

DICT_TEMPLATE = {
    '_about': 'BabelChat translation fixes. Edit and save: BabelChat uses them within seconds. Keys starting with _ are ignored.',
    'slang': dict({'_about': 'Slang -> plain English, before translating. Key: language of the message.',
                   '_example': {'ru': {'хил': 'healer'}, 'en': {'u': 'you'}}}, **{l: {} for l in LANGS}),
    'keep': {'_about': 'Words and names never translated (any case).', 'words': []},
    'set_phrases': {'_about': 'A message made only of these words is not translated (like lfg, inv).', 'words': []},
    'fix': dict({'_about': 'Replacements in the finished translation. Key: language of the translation.',
                 '_example': {'uk': {'рятувальник': 'хілер'}}}, **{l: {} for l in LANGS}),
    'exact': dict({'_about': 'Ready translations of whole messages. Key: language of the translation, then the message.',
                   '_example': {'uk': {'lf tank': 'шукаю танка'}}}, **{l: {} for l in LANGS}),
}

def _now(): return datetime.datetime.now().isoformat(timespec='seconds')
def _items(d):
    return ((k, v) for k, v in (d or {}).items() if isinstance(k, str) and not k.startswith('_'))

def parse_dict(d):
    """dictionary.json -> the structure offline.set_user() takes"""
    u = {'slang': {}, 'keep': set(), 'fix': {}, 'exact': {}, 'set': set()}
    for lang, words in _items(d.get('slang')):
        u['slang'][lang] = {k.lower(): str(v) for k, v in _items(words) if k.strip()}
    u['keep'] = {str(w).lower() for w in (d.get('keep') or {}).get('words') or [] if str(w).strip()}
    u['set'] = {str(w).lower() for w in (d.get('set_phrases') or {}).get('words') or [] if str(w).strip()}
    for lang, pairs in _items(d.get('fix')):
        u['fix'][lang] = sorted(((k, str(v)) for k, v in _items(pairs) if k), key=lambda p: -len(p[0]))
    for lang, msgs in _items(d.get('exact')):
        u['exact'][lang] = {offline.exact_key(k): str(v) for k, v in _items(msgs) if k.strip()}
    return u

class Engine:
    def __init__(self, on_result, save=True):
        self.on_result = on_result      # on_result(job, translation) - called in the worker thread
        self.save = save                # False in the demo / tests: nothing is written
        self.jobs = queue.Queue()
        self.cache, self.logged = {}, set()
        self.lock = threading.Lock()
        self.downloading, self.failed = set(), {}
        self.next_id = int(time.time() * 1000)
        self.dict_mtime, self.dict_checked = None, 0
        self.load_dict()
        self.llm, self.llm_wanted = None, False
        threading.Thread(target=self.work, daemon=True).start()

    # ----- the user's dictionary -----
    def load_dict(self):
        try:
            if not os.path.exists(DICT_P):
                if not self.save: return
                os.makedirs(APP, exist_ok=True)
                with open(DICT_P, 'w', encoding='utf-8') as f: json.dump(DICT_TEMPLATE, f, ensure_ascii=False, indent=1)
            mt = os.path.getmtime(DICT_P)
            with open(DICT_P, encoding='utf-8') as f: u = parse_dict(json.load(f))
            offline.set_user(u)
            self.dict_mtime, STATUS['dict_err'] = mt, None
            self.cache.clear(); self.logged.clear()   # the fixes change the results
        except Exception as e:
            # a typo in the file: keep the previous dictionary, show the error in the title
            try: self.dict_mtime = os.path.getmtime(DICT_P)
            except OSError: pass
            STATUS['dict_err'] = 'dictionary.json: ' + str(e)[:80]

    def check_dict(self):
        if time.time() - self.dict_checked < 2: return
        self.dict_checked = time.time()
        try: mt = os.path.getmtime(DICT_P)
        except OSError: return
        if mt != self.dict_mtime: self.load_dict()

    # ----- jobs -----
    def new_id(self):
        with self.lock:
            self.next_id += 1; return self.next_id

    def submit(self, job):
        """job: id, text, dst, kind ('in' chat / 'out' my message), type, chan, who + anything the UI needs back"""
        self.jobs.put(job)

    def work(self):
        while True:
            job = self.jobs.get()
            out = None
            try:
                self.check_dict()
                out, trace, cached = self.translate(job['text'], job['dst'])
                if not cached or (job['text'], job['dst']) not in self.logged:
                    self.logged.add((job['text'], job['dst']))
                    rec = {'id': job['id'], 't': _now(), 'kind': job.get('kind', 'in'), 'type': job.get('type'),
                           'chan': job.get('chan') or None, 'who': job.get('who') or None, 'dst': job['dst'],
                           'text': job['text'], 'out': out}
                    rec.update({k: v for k, v in trace.items() if v not in (None, '', [])})
                    self.log(rec)
            except Exception as e:
                self.log({'id': job.get('id'), 't': _now(), 'error': repr(e)[:300], 'text': job.get('text')})
            try: self.on_result(job, out)
            except Exception: pass

    # ----- the live translator (local language model) -----
    def enable_llm(self, on=True):
        """download (once) and start the language model in the background; off: back to the plain translator"""
        self.llm_wanted = on
        if not on:
            srv, self.llm = self.llm, None
            if srv and srv.proc:
                try: srv.proc.kill()
                except Exception: pass
            llm.STATUS['state'] = 'off'; self.cache.clear(); return
        if self.llm or llm.STATUS['state'] in ('downloading', 'starting'): return
        def go():
            if not llm.have() and not llm.download(): return
            srv = llm.Server()
            if self.llm_wanted and srv.start():
                self.llm = srv; self.cache.clear()
        threading.Thread(target=go, daemon=True).start()

    def translate_llm(self, text, dst, trace):
        if offline.is_set_phrase(text): trace['why'] = 'set phrase'; return None
        ex = offline.USER['exact'].get(dst, {}).get(offline.exact_key(text))
        if ex: trace['why'] = 'exact'; return ex
        src = offline.detect(text); trace['src'] = src
        if src == dst or (src == 'cyr' and dst in ('uk', 'ru')): trace['why'] = 'same language'; return None
        notes = offline.hints(text, dst)
        # WTB / WTS / WTT in plain words: the model kept turning "WTB" (buying) into "selling"
        plain = re.sub(r'(?i)\bwtb\b', 'want to buy', text)
        plain = re.sub(r'(?i)\bwts\b', 'selling', plain)
        plain = re.sub(r'(?i)\bwtt\b', 'want to trade', plain)
        out = llm.translate(self.llm, plain, dst, notes)
        buying = re.search(r'(?i)\b(wtb|buying|want to buy)\b', text) and not re.search(r'(?i)\b(wts|selling)\b', text)
        if buying and SELL_WORDS.search(out):
            out = llm.translate(self.llm, plain, dst, notes + ['The author wants to BUY, not to sell.'])
            if SELL_WORDS.search(out): return False
        # names and abbreviations in capitals (DM, BRD, RFC) must survive: one more try, then the plain translator
        caps = set(re.findall(r'(?<![A-Za-z])[A-Z]{2,5}(?![A-Za-z])', text)) & offline.ABBR
        lost = [c for c in caps if c not in out and (offline.GLOSS.get(c.lower()) or {}).get(dst, c) not in out]
        if lost:
            out = llm.translate(self.llm, text, dst, notes + ['The translation MUST contain: ' + ', '.join(lost)])
            if any(c not in out and (offline.GLOSS.get(c.lower()) or {}).get(dst, c) not in out for c in lost): return False
        # item names [in brackets] stay exactly as in the game; and the answer must really be another language
        if any(b not in out for b in re.findall(r'\[[^\]]+\]', text)): return False
        if any(b not in text for b in re.findall(r'\[[^\]]+\]', out)): return False   # an [item] the author never wrote
        if offline.detect(out) == src and src != 'en' and dst != src: return False
        for k, v in offline.USER['fix'].get(dst, []):   # the user's own corrections still apply
            out = re.sub('(?i)' + re.escape(k), lambda m, v=v: v, out)
        if not out or len(out) > 3 * len(text) + 40 or out.strip().lower() == text.strip().lower():
            return False   # odd answer: the plain translator takes over
        trace.update(why='ok', engine='llm', notes=notes)
        return out

    def translate(self, text, dst):
        key = (text, dst)
        if key in self.cache:
            out, trace = self.cache[key]; return out, trace, True
        trace, t0 = {}, time.time()
        try:
            src = offline.detect(text); trace['src'] = src
            out = False
            if self.llm:   # the live translator first; the plain one if it fails
                try: out = self.translate_llm(text, dst, trace)
                except Exception as e: trace['llm_error'] = repr(e)[:120]; out = False
            if out is False:
                need = [pr for pr in offline.pairs_needed(src, dst) if not offline.have(*pr)]
                if need and not self.ensure(need):
                    trace['why'] = 'no model'; return None, trace, False   # not cached: may come later
                out = offline.translate(text, dst, src, trace=trace)
        except Exception as e:
            out = None; trace['why'] = 'error: ' + repr(e)[:200]
        trace['ms'] = int((time.time() - t0) * 1000)
        if len(self.cache) > 5000: self.cache.clear()
        self.cache[key] = (out, trace)
        return out, trace, False

    # ----- models -----
    def prefetch(self, pair):
        if not offline.have(*pair): self.start_fetch([pair])
    def start_fetch(self, need):
        now = time.time()
        with self.lock:
            for pr in need:
                if pr not in self.downloading and now - self.failed.get(pr, 0) > 600:
                    self.downloading.add(pr); threading.Thread(target=self.fetch, args=(pr,), daemon=True).start()
    def fetch(self, pr):
        ok = False
        try:
            STATUS['dl'] = pr
            ok = offline.download(*pr)
        except Exception:
            ok = False
        finally:
            with self.lock:
                self.downloading.discard(pr)
                if not ok: self.failed[pr] = time.time()   # no retry for 10 minutes
                if not self.downloading: STATUS['dl'] = None
    def ensure(self, need):
        """start what is missing and wait for it (up to 5 min); False when it cannot come"""
        self.start_fetch(need)
        for _ in range(600):
            if all(offline.have(*pr) for pr in need): return True
            with self.lock:
                if not any(pr in self.downloading for pr in need): break   # failed or refused
            time.sleep(0.5)
        return all(offline.have(*pr) for pr in need)

    # ----- the journal -----
    def log(self, rec):
        if not self.save: return
        try:
            with self.lock:
                if os.path.exists(LOG_P) and os.path.getsize(LOG_P) > LOG_MAX:
                    os.replace(LOG_P, LOG_P[:-len('.jsonl')] + '.1.jsonl')
                with open(LOG_P, 'a', encoding='utf-8') as f: f.write(json.dumps(rec, ensure_ascii=False) + '\n')
        except Exception:
            pass
    def session(self, **info):
        self.log(dict({'session': _now()}, **info))
    def flag(self, id_, what='bad', **info):
        self.log(dict({'id': id_, 'flag': what, 't': _now()}, **info))
