"""Dev tool: builds gamedict.json (shipped with BabelChat) from the slang and glossary sources,
checking them: keys in lower case, no entry that maps a word to itself, no empty values,
every glossary entry in all 8 reader languages (missing ones are filled with the English).
  python gen_gamedict.py slang.json glossary.json"""
import sys, os, json, re

LANGS = ['en', 'uk', 'de', 'fr', 'es', 'it', 'pt', 'ru', 'pl']
READERS = LANGS[1:]

def main(slang_p, gloss_p):
    sl = json.load(open(slang_p, encoding='utf-8'))
    gl = json.load(open(gloss_p, encoding='utf-8'))
    out = {'slang': {}, 'set_phrases': [], 'glossary': {}}
    dropped = []
    for lang in LANGS:
        d = {}
        for k, v in (sl.get('slang', {}).get(lang) or {}).items():
            k, v = re.sub(r'\s+', ' ', str(k)).strip().lower(), re.sub(r'\s+', ' ', str(v)).strip()
            if not k or not v or k == v.lower() or len(k) > 40 or len(v) > 80:
                dropped.append((lang, k, v)); continue
            d[k] = v
        out['slang'][lang] = dict(sorted(d.items()))
    out['set_phrases'] = sorted({str(w).strip().lower() for w in sl.get('set_phrases', []) if str(w).strip()})
    for k, row in (gl.get('glossary') or {}).items():
        k = re.sub(r'\s+', ' ', str(k)).strip()
        if not k or not isinstance(row, dict): dropped.append(('glossary', k, row)); continue
        out['glossary'][k] = {l: (str(row.get(l) or '').strip() or k) for l in READERS}
    here = os.path.dirname(os.path.abspath(__file__))
    json.dump(out, open(os.path.join(here, 'gamedict.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
    print('slang:', {l: len(v) for l, v in out['slang'].items()}, '| set phrases:', len(out['set_phrases']),
          '| glossary:', len(out['glossary']), '| dropped:', len(dropped))
    for x in dropped[:15]: print('  dropped', x)

if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
