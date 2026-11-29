"""BabelChat: the WoW: Forever chat in a window of its own, translated offline.
Reads the player's chat setup saved by the BabelWoW addon (tabs, message types, channels,
colours, language, players with the addon) and the live chat log (Logs/WoWChatLog.txt),
shows every message in the same tabs and in the look of the game's chat, translated on this
PC (engine.py + offline.py) into the chosen language. Every translation goes to a journal and
can be corrected with the user's dictionary (see engine.py), so the translation gets better.
Overlay mode (default): the window sits over the game's chat and never takes the focus, so
typing, Enter and every command stay in the game. Optional input bar: type in your language,
the translation is copied to the clipboard - paste it in the game (Enter, Ctrl+V)."""
import os, re, sys, json, glob, time, queue, threading, tkinter as tk
from tkinter import font as tkfont
import bc_art, bc_i18n, engine, offline, pixlink, llm, share

VERSION = '0.4.0'
APP = os.path.join(os.environ.get('APPDATA', '.'), 'BabelChat')
os.makedirs(APP, exist_ok=True)
CFG_P = os.path.join(APP, 'config.json')
CFG = {'wow': r'A:\World of Warcraft\_forever_', 'geom': '520x320+20+500'}
if os.path.exists(CFG_P):
    try: CFG.update(json.load(open(CFG_P, encoding='utf-8')))
    except Exception: pass
DEMO = bool(os.environ.get('BC_DEMO'))   # design check: sample messages, nothing is saved
def save_cfg():
    if DEMO: return
    tmp = CFG_P + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f: json.dump(CFG, f, indent=1)
    os.replace(tmp, CFG_P)
# Gemini is gone (the translation is offline): its key and model list leave the config
if [CFG.pop(k) for k in ('gemini_key', 'models', 'enter') if k in CFG]: save_cfg()   # 'enter': the old keyboard hook
LANG_NAME = {'en': 'English', 'uk': 'Ukrainian', 'de': 'German', 'fr': 'French', 'es': 'Spanish', 'it': 'Italian', 'pt': 'Portuguese', 'ru': 'Russian', 'pl': 'Polish'}
NATIVE = bc_i18n.NAMES
FLAG = {'en': 'EN', 'uk': 'UA', 'de': 'DE', 'fr': 'FR', 'es': 'ES', 'it': 'IT', 'pt': 'PT', 'ru': 'RU', 'pl': 'PL'}

# ---------- the addon's saved data (written by the game on /reload and logout) ----------
def saved_file():
    files = glob.glob(os.path.join(CFG['wow'], 'WTF', 'Account', '*', 'SavedVariables', 'BabelWoW.lua'))
    return max(files, key=os.path.getmtime) if files else None
def read_saved():
    p = saved_file()
    if not p: return {}
    src = open(p, encoding='utf-8', errors='replace').read()
    try:
        import lupa
        L = lupa.LuaRuntime(unpack_returned_tuples=True); L.execute(src)
        def conv(t):
            if lupa.lua_type(t) != 'table': return t
            d = {k: conv(v) for k, v in t.items()}
            return [d[i] for i in sorted(d)] if d and all(isinstance(k, int) for k in d) else d
        return conv(L.globals().BabelWoWDB) or {}
    except Exception:
        m = re.search(r'\["lang"\]\s*=\s*"(\w+)"', src)
        return {'lang': m.group(1)} if m else {}
SHARE_DIR = os.path.join(APP, 'share')
SHARE_CODES = re.compile(r'\|c\w{8}|\|cn[^:|]*:|\|r|\|H[^|]*\|h|\|h|\|T[^|]*\|t')
def export_share(db):
    """The player's consent (addon setting): the collected chat becomes an anonymous package to improve the
    translation - no authors, only the date, player names inside the text replaced with <player>."""
    rows = db.get('collect') or []
    if isinstance(rows, dict): rows = list(rows.values())
    names = sorted({str(r.get('a') or '').split('-')[0] for r in rows if isinstance(r, dict) and r.get('a')}, key=len, reverse=True)
    names = [n for n in names if len(n) > 2]
    names_rx = re.compile(r'\b(' + '|'.join(map(re.escape, names)) + r')\b', re.I) if names else None
    os.makedirs(SHARE_DIR, exist_ok=True)
    out = os.path.join(SHARE_DIR, 'chat.jsonl')
    have = set()
    if os.path.exists(out):
        for line in open(out, encoding='utf-8'):
            try: have.add(json.loads(line)['k'])
            except Exception: pass
    with open(out, 'a', encoding='utf-8') as f:
        for r in rows:
            if not isinstance(r, dict) or not r.get('m'): continue
            m = re.sub(r'\s+', ' ', SHARE_CODES.sub('', str(r['m']))).strip()
            if names_rx: m = names_rx.sub('<player>', m)
            k = re.sub(r'\d+', '#', m.lower())
            if not m or k in have: continue
            have.add(k)
            day = time.strftime('%Y-%m-%d', time.localtime(r.get('t') or 0))
            chan = re.sub(r'^\d+\. | - .*| \d+$', '', str(r.get('c') or ''))
            f.write(json.dumps({'k': k, 'd': day, 'c': chan, 'm': m}, ensure_ascii=False) + '\n')
def norm_name(n): return re.sub(r'\s+', ' ', str(n or '').split('-')[0]).strip().lower()
def to_hex(v):
    """a chat colour from the addon: [r, g, b] as 0-255 (or 0-1) -> #rrggbb, None if odd"""
    try:
        c = [float(x) for x in v[:3]]
        if len(c) != 3: return None
        if max(c) <= 1.0 and any(x != int(x) for x in c): c = [x * 255 for x in c]
        return '#%02x%02x%02x' % tuple(max(0, min(255, int(round(x)))) for x in c)
    except Exception:
        return None

# ---------- chat log lines -> (type, channel, author, text, time, channel number) ----------
# Names on this server may have a space ("Pater Pastitsios yells: ...").
LINE = re.compile(r'^\d+/\d+ (\d+):(\d+):\d+\.\d+\s+(.*)$')
NAME = r'\[?([^\[\]:]{1,40}?)\]?'
PATS = [
    (re.compile(r'^\[(\d+)\. ([^\]]+)\] ' + NAME + r': (.*)$'), 'CHANNEL'),
    (re.compile(r'^\[(Guild|Officer|Party|Party Leader|Raid|Raid Leader|Raid Warning|Instance|Instance Leader)\] ' + NAME + r': (.*)$'), 'GROUP'),
    (re.compile(r'^' + NAME + r' whispers: (.*)$'), 'WHISPER'),
    (re.compile(r'^To ' + NAME + r': (.*)$'), 'WHISPER_INFORM'),
    (re.compile(r'^' + NAME + r' says: (.*)$'), 'SAY'),
    (re.compile(r'^' + NAME + r' yells: (.*)$'), 'YELL'),
]
GROUPMAP = {'Guild': 'GUILD', 'Officer': 'OFFICER', 'Party': 'PARTY', 'Party Leader': 'PARTY_LEADER', 'Raid': 'RAID', 'Raid Leader': 'RAID_LEADER',
            'Raid Warning': 'RAID_WARNING', 'Instance': 'INSTANCE_CHAT', 'Instance Leader': 'INSTANCE_CHAT_LEADER'}
# lines without an author: the game sends them to the tab that shows their type
KINDS = [
    (re.compile(r'^\S.{0,40}? creates .+\.$|^You create: '), 'TRADESKILLS'),
    (re.compile(r'^(You receive|.{1,40}? receives) (loot|item): '), 'LOOT'),
    (re.compile(r'^You (loot|receive) \d+ (Gold|Silver|Copper)'), 'MONEY'),
    (re.compile(r'^Your skill in .+ has increased to \d+\.$'), 'SKILL'),
    (re.compile(r' gain(s)? [\d,]+ experience|^You gain [\d,]+ experience'), 'COMBAT_XP_GAIN'),
]
def parse(line):
    m = LINE.match(line.rstrip('\r\n'))
    if not m: return None
    stamp = m.group(1).zfill(2) + ':' + m.group(2)
    body = re.sub(r'\|c[0-9a-fA-F]{8}|\|r|\|H[^|]*\|h|\|h|\|T[^|]*\|t', '', m.group(3))
    for rx, kind in PATS:
        x = rx.match(body)
        if not x: continue
        if kind == 'CHANNEL': return ('CHANNEL', x.group(2).split(' - ')[0].strip(), x.group(3).strip(), x.group(4), stamp, x.group(1))
        if kind == 'GROUP': return (GROUPMAP[x.group(1)], '', x.group(2).strip(), x.group(3), stamp, '')
        return (kind, '', x.group(1).strip(), x.group(2), stamp, '')
    if '(null)' in body: return None   # channel bookkeeping lines with no name
    for rx, kind in KINDS:
        if rx.search(body): return (kind, '', '', body, stamp, '')
    return ('SYSTEM', '', '', body, stamp, '')

# my own messages: the slash command stays, only the text is translated
WHISPER_CMD = re.compile(r'^(/(?:w|whisper|t|tell|send|msg)\s+\S+\s+)(.*)$', re.I | re.S)
REPLY_CMD = re.compile(r'^(/(?:r|reply)\s+)(.*)$', re.I | re.S)
CHAT_CMD = re.compile(r'^(/(?:s|say|y|yell|p|party|g|guild|o|officer|raid|ra|rw|raidwarning|i|instance|bg|e|em|me|emote|\d{1,2})\s+)(.*)$', re.I | re.S)
def split_command(text):
    if not text.startswith('/'): return '', text
    for rx in (WHISPER_CMD, REPLY_CMD, CHAT_CMD):
        m = rx.match(text)
        if m: return m.group(1), m.group(2)
    return text, ''   # any other command (/reload, /who, /w Name without text) is copied as it is

# ---------- fonts and themes ----------
def res(name):
    base = getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, name)
def load_fonts():
    # private fonts for this process only (the game's Friz Quadrata, RevUI's Noto Sans)
    try:
        import ctypes
        for f in ('frizqt_cyr.ttf', 'frizqt.ttf', 'NotoSans-Regular.ttf'):
            if os.path.exists(res(f)): ctypes.windll.gdi32.AddFontResourceExW(res(f), 0x10, 0)
    except Exception: pass
# Classic WoW = the game's chat: dark frame, gold-edged tabs, Friz Quadrata for the frame,
# a plain sans for the messages, the game's chat colours. RevUI = the RevUI palette.
# Frame colours and pictures come from bc_art.py (made by make_art.py).
FONTS = {'Classic WoW': dict(ui='FrizQuadrataCTT', chat='Arial'), 'RevUI': dict(ui='Noto Sans', chat='Noto Sans')}
THEMES = {k: dict(bc_art.PALETTE[k], **FONTS[k]) for k in bc_art.PALETTE}
SZ = bc_art.SIZES
TITLE_H, TAB_H, CAP, FIELD_H, INPUT_H = SZ['TITLE_H'], SZ['TAB_H'], SZ['CAP'], SZ['FIELD_H'], SZ['INPUT_H']
STRIP_H = TAB_H + 4                    # tab strip under the title bar
BOX_Y = TITLE_H + 1 + STRIP_H + 1      # the message box starts under the strip's line
# the game's default chat colours; the player's own ones (from the addon) override them
COLORS = {'SAY': '#ffffff', 'YELL': '#ff4040', 'EMOTE': '#ff8040', 'GUILD': '#40ff40', 'OFFICER': '#40c040',
          'PARTY': '#aaaaff', 'PARTY_LEADER': '#76c8ff', 'RAID': '#ff7f00', 'RAID_LEADER': '#ff4809', 'RAID_WARNING': '#ff4800',
          'WHISPER': '#ff80ff', 'WHISPER_INFORM': '#ff80ff', 'CHANNEL': '#ffc0c0', 'SYSTEM': '#ffff00',
          'INSTANCE_CHAT': '#ff7f00', 'INSTANCE_CHAT_LEADER': '#ff4809', 'LOOT': '#00aa00', 'MONEY': '#ffff00',
          'SKILL': '#5555ff', 'TRADESKILLS': '#ffffff', 'COMBAT_XP_GAIN': '#6f6fff', 'TEXT_EMOTE': '#ff8040',
          'MONSTER_SAY': '#ffff9f', 'MONSTER_YELL': '#ff4040', 'MONSTER_EMOTE': '#ff8040', 'MONSTER_WHISPER': '#ffb5eb',
          'RAID_BOSS_EMOTE': '#ffdd00', 'ACHIEVEMENT': '#ffff00', 'GUILD_ACHIEVEMENT': '#40ff40', 'BN_WHISPER': '#00faf6'}
LABEL = {'GUILD': 'Guild', 'OFFICER': 'Officer', 'PARTY': 'Party', 'PARTY_LEADER': 'Party Leader', 'RAID': 'Raid',
         'RAID_LEADER': 'Raid Leader', 'RAID_WARNING': 'Raid Warning', 'INSTANCE_CHAT': 'Instance', 'INSTANCE_CHAT_LEADER': 'Instance Leader'}
# "only players with BabelChat" covers these (the addon's setting)
GROUP_TYPES = {'WHISPER', 'PARTY', 'PARTY_LEADER', 'RAID', 'RAID_LEADER', 'RAID_WARNING', 'INSTANCE_CHAT', 'INSTANCE_CHAT_LEADER'}
NO_TR = {'SYSTEM', 'WHISPER_INFORM', 'BN_WHISPER_INFORM', 'TEXT_EMOTE', 'MONSTER_EMOTE', 'RAID_BOSS_EMOTE', 'ACHIEVEMENT',
         'GUILD_ACHIEVEMENT', 'LOOT', 'MONEY', 'SKILL', 'TRADESKILLS'}
NOT_FOUND = re.compile(r"^No player named '.+' is currently playing\.$")
SMILES = (':)', ':D', ';)', ':P', ':(', '<3', 'o/', '\\o/')
NAME_AT = chr(1)   # marks where the author's name goes in a line head
BAD = '#ff5a4a'   # a translation marked bad

# ---------- Windows ----------
# No keyboard hook, no keys sent to the game: the program only reads the screen strip and shows
# its own window (lower risk with Blizzard's rules: nothing that looks like a bot or a keylogger).
import ctypes
from ctypes import wintypes
GWL_EXSTYLE, WS_EX_NOACTIVATE, WS_EX_TOOLWINDOW = -20, 0x08000000, 0x00000080
user32 = ctypes.windll.user32

# ---------- window ----------
class Art:
    """The theme's pictures as PhotoImages; 1-px columns are stretched to any width by zoom()."""
    def __init__(self, root): self.root, self.base, self.wide = root, {}, {}
    def get(self, theme, key, w=None):
        k = (theme, key)
        if k not in self.base: self.base[k] = tk.PhotoImage(master=self.root, data=bc_art.ART[theme][key])
        if w is None: return self.base[k]
        w = max(1, int(w))
        if (theme, key, w) not in self.wide:
            self.wide[(theme, key, w)] = self.base[k].zoom(w, 1)
        return self.wide[(theme, key, w)]

class App:
    def __init__(self):
        load_fonts()
        self.db = read_saved()
        self.users, self.me = set(), set()
        self.lang = CFG.get('lang') if CFG.get('lang') in LANG_NAME else 'en'
        self.sync_addon()
        self.root = r = tk.Tk()
        r.title('BabelChat'); r.overrideredirect(True); r.attributes('-topmost', True)
        r.geometry(CFG['geom'])
        r.protocol('WM_DELETE_WINDOW', self.quit)
        self.theme = CFG.get('theme') if CFG.get('theme') in THEMES else 'Classic WoW'
        self.art = Art(r)
        self.q = queue.Queue()
        self.engine = engine.Engine(lambda job, out: self.q.put(('tr', (job, out))), save=not DEMO)
        self.class_col = {}  # name -> class colour (from the addon)
        self.entries = {}   # id -> message and its translation (right-click menu)
        self.game, self.collapsed, self.full_h, self.ph, self.marks = None, False, None, False, 0
        self.input_on = bool(CFG.get('input'))
        self.items, self.status_shown, self.redraw_due, self.dragging, self._menu = {}, None, False, False, None
        p = saved_file(); self.sv_seen, self.sv_checked = ((p, os.path.getmtime(p)) if p else None), time.time()
        self.tv = tk.StringVar(value=CFG.get('to') if CFG.get('to') in LANG_NAME else 'en')   # language of my own messages
        self.cv = cv = tk.Canvas(r, highlightthickness=0, bd=0)
        cv.pack(fill='both', expand=True)
        # optional input bar: our own field (the game's input stays the main one)
        self.entry = tk.Entry(cv, bd=0, highlightthickness=0, relief='flat')
        self.entry.bind('<Return>', self.send); self.entry.bind('<Escape>', lambda e: self.back_to_game())
        self.entry.bind('<Button-1>', self.focus_input, add='+')
        self.entry.bind('<FocusIn>', lambda e: self.hint(False))
        self.entry.bind('<FocusOut>', lambda e: self.root.after(60, self.focus_gone))
        # resize grip in the lower right corner, like the game's
        self.grip = tk.Canvas(cv, width=12, height=12, highlightthickness=0, bd=0, cursor='size_nw_se')
        self.grip.bind('<B1-Motion>', self.resize); self.grip.bind('<ButtonRelease-1>', lambda e: self.save_geom())
        self.bind_chrome()
        self.build_tabs()
        cv.bind('<Configure>', lambda e: self.layout())
        self.apply_theme(); self.hint(True)
        if DEMO:
            r.after(200, self.demo)
            if os.environ.get('BC_DEMO_QUIT'): r.after(int(float(os.environ['BC_DEMO_QUIT']) * 1000), self.quit)   # exit check
        else:
            self.engine.session(app=VERSION, lang=self.lang, only_users=bool(CFG.get('only_users')))
            threading.Thread(target=self.tail, daemon=True).start()
            # the real-time road: the addon's pixel strip (the log above gives the history)
            self.link = pixlink.Link(lambda rec: self.q.put(('link', rec)))
            # the model for your language is fetched at start (others when needed)
            if self.lang != 'en': self.engine.prefetch(('en', self.lang))
            # the live translator (local language model): downloaded once, started in the background
            self.engine.enable_llm(CFG.get('llm', True))
        r.after(100, self.pump)
        r.after(300, lambda: (self.no_activate(True), self.round_corners()))

    def L(self, key):
        row = bc_i18n.T.get(key) or {}
        return row.get(self.lang) or row.get('en') or key

    # ----- what the addon saved: language, the "only players with BabelChat" setting, those players -----
    def sync_addon(self):
        db = self.db
        self.users = {norm_name(k) for k in (db.get('users') or {})}
        self.me = {norm_name(x) for x in (db.get('me'), (db.get('chat') or {}).get('player')) if x}
        changed = False
        al = db.get('lang')   # chosen in the addon (welcome screen / settings): wins when it changes
        if al in LANG_NAME and al != CFG.get('addon_lang'):
            CFG['addon_lang'] = CFG['lang'] = self.lang = al; changed = True
        ou = bool(db.get('onlyUsers'))
        if ou != CFG.get('only_users_addon'):
            CFG['only_users_addon'] = CFG['only_users'] = ou; changed = True
        if changed: save_cfg()
        if db.get('shareCollect') and not DEMO:   # the player agreed in the addon
            export_share(db); share.install_id(CFG); save_cfg()
            if not getattr(self, 'sharing', False):
                self.sharing = True; threading.Thread(target=self.share_loop, daemon=True).start()
        return changed

    def watch_saved(self):
        # the game rewrites the addon's file on /reload and logout: pick the news up
        if DEMO or time.time() - self.sv_checked < 3: return
        self.sv_checked = time.time()
        p = saved_file()
        if not p: return
        seen = (p, os.path.getmtime(p))
        if seen == self.sv_seen: return
        self.sv_seen = seen
        old_lang, old_tabs = self.lang, self.tab_sig(self.db)
        self.db = read_saved(); self.sync_addon()
        if self.tab_sig(self.db) != old_tabs: self.reload_tabs(reread=False)
        if self.lang != old_lang: self.lang_changed()

    @staticmethod
    def tab_sig(db):
        wins = [w for w in ((db.get('chat') or {}).get('windows') or []) if isinstance(w, dict) and (w.get('docked') or w.get('id') == 1)]
        return sorted((w.get('docked') or 0, str(w.get('name')), tuple(sorted(w.get('types') or [])), tuple(sorted(w.get('channels') or []))) for w in wins)

    # ----- tabs: the game's docked chat windows, in the game's order -----
    def build_tabs(self):
        for tab in getattr(self, 'tabs', []): tab['text'].destroy()
        chat = self.db.get('chat') or {}
        wins = [w for w in (chat.get('windows') or []) if isinstance(w, dict) and (w.get('docked') or w.get('id') == 1)]
        wins.sort(key=lambda w: w.get('docked') or 0)
        if not wins: wins = [{'name': 'General', 'types': [], 'channels': []}]
        self.tabs = []
        for w in wins:
            t = tk.Text(self.cv, bd=0, wrap='word', state='disabled', padx=8, pady=5, highlightthickness=0,
                        cursor='arrow', exportselection=False)
            t.bind('<Button-3>', lambda e, t=t: self.context(e, t))
            # like the game: the chat follows new lines unless the reader scrolled up
            t.bind('<MouseWheel>', lambda e, t=t: self.root.after(30, self.wheel_done, t), add='+')
            t.bind('<Motion>', lambda e, t=t: self.hover_line(e, t)); t.bind('<Leave>', self.tip_hide)
            self.tabs.append({'name': str(w.get('name') or '?'), 'types': set(w.get('types') or []),
                              'chans': {c.split(' - ')[0].lower() for c in (w.get('channels') or [])}, 'text': t, 'new': False})
        self.cur = 0
        self.colors = dict(COLORS)
        for k, v in (chat.get('colors') or {}).items():
            c = to_hex(v) if isinstance(v, (list, tuple)) else None
            if c: self.colors[k] = c

    def reload_tabs(self, reread=True):
        # after /reload in the game the addon has saved the chat setup again
        if reread: self.db = read_saved(); self.sync_addon()
        self.build_tabs(); self.apply_theme()
        threading.Thread(target=self.history, daemon=True).start()

    # ----- look -----
    def fonts(self):
        T = THEMES[self.theme]; px = int(CFG.get('font_px') or 16)
        self.f_chat = tkfont.Font(root=self.root, family=T['chat'], size=-px)
        self.f_tab = tkfont.Font(root=self.root, family=T['ui'], size=-14)
        self.f_title = tkfont.Font(root=self.root, family=T['ui'], size=-18)
        self.f_small = tkfont.Font(root=self.root, family=T['ui'], size=-11)

    def style_text(self, t):
        T = THEMES[self.theme]; stamps = CFG.get('stamps', True)
        t.configure(bg=T['box'], fg=T['text'], font=self.f_chat, spacing1=0, spacing2=0, spacing3=0, insertbackground=T['box'],
                    selectbackground=T['menu_hot'], inactiveselectbackground=T['menu_hot'], selectforeground=T['text'])
        ind = self.f_chat.measure('[00:00] ') if stamps else 10
        t.tag_configure('stamp', foreground=T['stamp'], elide=not stamps)
        t.tag_configure('arrow', foreground=T['stamp'])
        t.tag_configure('tr', lmargin1=ind, lmargin2=ind + self.f_chat.measure('↳ '))
        t.tag_configure('sent', foreground=T['title'])   # (the a<id> tags of "bad" arrows are newer, so they win over 'arrow')

    def apply_theme(self):
        T = THEMES[self.theme]
        self.root.attributes('-alpha', CFG.get('opacity', 1.0))
        self.cv.configure(bg=T['frame'])
        self.fonts()
        for tab in self.tabs: self.style_text(tab['text'])
        self.entry.configure(bg=T['field'], fg=T['hint'] if self.ph else T['text'], insertbackground=T['title'], font=self.f_chat,
                             selectbackground=T['menu_hot'])
        self.layout()
        self.round_corners()

    def label(self, x, y, text, fill, font, anchor='w', tags=()):
        # the game draws its frame text with a dark shadow
        self.cv.create_text(x + 1, y + 1, text=text, fill='#000000', font=font, anchor=anchor, tags=tags)
        return self.cv.create_text(x, y, text=text, fill=fill, font=font, anchor=anchor, tags=tags)

    def tab_state(self, i):
        return 's' if i == self.cur else ('h' if self.items.get('hot') == ('tab', i) else 'n')

    def tab_fg(self, i):
        T = THEMES[self.theme]; st = self.tab_state(i)
        if st == 's': return T['tab_sel_fg']
        if st == 'h': return T['tab_hot_fg']
        return T['tab_new_fg'] if self.tabs[i]['new'] else T['tab_fg']

    def status_text(self):
        if engine.STATUS['dl']: return self.L('dl') % tuple(engine.STATUS['dl'])
        if llm.STATUS['dl']: return self.L('dl_llm') % tuple(llm.STATUS['dl'])
        if llm.STATUS['state'] == 'starting': return self.L('llm_start')
        return engine.STATUS['dict_err'] or ''

    def layout(self):
        cv, T, th = self.cv, THEMES[self.theme], self.theme
        W, H = cv.winfo_width(), cv.winfo_height()
        if W < 60 or H < 20: return
        A = lambda key, w=None: self.art.get(th, key, w)
        hot = self.items.get('hot')
        cv.delete('all'); self.items = {'hot': hot, 'tabs': {}}
        if len(self.art.wide) > 300: self.art.wide.clear()   # nothing on the canvas uses them now
        # frame
        cv.create_rectangle(0, 0, W - 1, H - 1, fill=T['frame'], outline=T['edge'])
        # title bar: logo, title, status, buttons
        cv.create_image(1, 1, image=A('col_bar', W - 2), anchor='nw', tags=('drag',))
        cv.create_line(1, 0, W - 1, 0, fill=T['edge_top'])
        cv.create_line(1, TITLE_H, W - 1, TITLE_H, fill=T['bar_line'])
        cv.create_image(2, 1, image=A('logo'), anchor='nw', tags=('drag',))
        self.label(38, TITLE_H // 2 + 1, 'BabelChat', T['title'], self.f_title, tags=('drag',))
        self.status_shown = self.status_text()
        self.items['status'] = cv.create_text(38 + self.f_title.measure('BabelChat') + 10, TITLE_H // 2 + 2, text=self.status_shown,
                                              fill=T['stamp'], font=self.f_small, anchor='w', tags=('drag',))
        bw, bh = SZ['BTN']; x = W - 4 - bw
        for key in ('close', 'min', 'gear'):
            img = A('btn_' + key + ('_hot' if hot == ('btn', key) else ''))
            self.items['btn_' + key] = cv.create_image(x, (TITLE_H - bh) // 2 + 1, image=img, anchor='nw', tags=('btn', 'b_' + key))
            x -= bw + 3
        if self.collapsed:
            for tab in self.tabs: tab['text'].place_forget()
            self.entry.place_forget(); self.grip.place_forget()
            return
        # tab strip
        y0 = TITLE_H + 1
        cv.create_image(1, y0, image=A('col_strip', W - 2), anchor='nw', tags=('drag',))
        ty, x = y0 + STRIP_H - TAB_H, 8
        for i, tab in enumerate(self.tabs):
            tw = max(50, self.f_tab.measure(tab['name']) + 34); st = self.tab_state(i)
            ids = [cv.create_image(x, ty, image=A('tab_%s_l' % st), anchor='nw', tags=('tab', 't%d' % i)),
                   cv.create_image(x + CAP, ty, image=A('tab_%s_m' % st, tw - 2 * CAP), anchor='nw', tags=('tab', 't%d' % i)),
                   cv.create_image(x + tw - CAP, ty, image=A('tab_%s_r' % st), anchor='nw', tags=('tab', 't%d' % i))]
            cv.create_text(x + tw // 2 + 1, ty + TAB_H // 2 + 2, text=tab['name'], fill='#000000', font=self.f_tab, tags=('tab', 't%d' % i))
            ids.append(cv.create_text(x + tw // 2, ty + TAB_H // 2 + 1, text=tab['name'], fill=self.tab_fg(i), font=self.f_tab, tags=('tab', 't%d' % i)))
            self.items['tabs'][i] = (ids, tw)
            x += tw + 4
        # "+": the tabs mirror the game's chat windows
        pw = 24; st = 'h' if hot == ('plus',) else 'n'
        self.items['plus'] = [cv.create_image(x, ty, image=A('tab_%s_l' % st), anchor='nw', tags=('plus',)),
                              cv.create_image(x + CAP, ty, image=A('tab_%s_m' % st, pw - 2 * CAP), anchor='nw', tags=('plus',)),
                              cv.create_image(x + pw - CAP, ty, image=A('tab_%s_r' % st), anchor='nw', tags=('plus',))]
        cv.create_image(x + pw // 2, ty + TAB_H // 2 + 1, image=A('plus'), tags=('plus',))
        ly = y0 + STRIP_H
        cv.create_line(1, ly, W - 1, ly, fill=T['box_line'])
        # message box
        bottom = H - 1 - (INPUT_H if self.input_on else 0)
        cv.create_rectangle(1, BOX_Y, W - 2, bottom - 1, fill=T['box'], outline='')
        self.box = (W - 2, bottom)
        for i, tab in enumerate(self.tabs):
            tab['full'] = False
            if i == self.cur: tab['text'].place(x=1, y=BOX_Y, width=W - 2, height=max(10, bottom - BOX_Y))
            else: tab['text'].place_forget()
        self.root.after_idle(self.fit)   # once the box has its new width
        # input bar
        if self.input_on:
            iy = H - 1 - INPUT_H
            cv.create_line(1, iy, W - 1, iy, fill=T['in_line'])
            cv.create_image(1, iy + 1, image=A('col_input', W - 2), anchor='nw')
            ibw, ibh = SZ['IBTN']; by = iy + 1 + (INPUT_H - 1 - ibh) // 2
            self.items['btn_chat'] = cv.create_image(5, by, image=A('btn_chat' + ('_hot' if hot == ('btn', 'chat') else '')), anchor='nw', tags=('btn', 'b_chat'))
            self.items['btn_smile'] = cv.create_image(W - 5 - ibw, by, image=A('btn_smile' + ('_hot' if hot == ('btn', 'smile') else '')), anchor='nw', tags=('btn', 'b_smile'))
            fx0, fx1 = 5 + ibw + 5, W - 5 - ibw - 5; fy = iy + 1 + (INPUT_H - 1 - FIELD_H) // 2
            cv.create_image(fx0, fy, image=A('field_l'), anchor='nw')
            cv.create_image(fx0 + CAP, fy, image=A('field_m', fx1 - fx0 - 2 * CAP), anchor='nw')
            cv.create_image(fx1 - CAP, fy, image=A('field_r'), anchor='nw')
            self.entry.place(x=fx0 + 7, y=fy + 4, width=max(10, fx1 - fx0 - 14), height=FIELD_H - 8)
        else:
            self.entry.place_forget()
        # resize grip
        self.grip.configure(bg=T['box']); self.grip.delete('all')
        self.grip.create_image(0, 0, image=A('grip'), anchor='nw')
        self.grip.place(x=W - 14, y=bottom - 14); self.grip.tk.call('raise', self.grip._w)   # Canvas.lift() raises items

    def round_corners(self):
        # Windows 11: small round corners and a border in the frame's colour
        try:
            h = self.hwnd(); dwm = ctypes.windll.dwmapi
            dwm.DwmSetWindowAttribute(h, 33, ctypes.byref(ctypes.c_int(3)), 4)
            e = THEMES[self.theme]['edge'].lstrip('#')
            dwm.DwmSetWindowAttribute(h, 34, ctypes.byref(ctypes.c_int(int(e[4:6] + e[2:4] + e[0:2], 16))), 4)
        except Exception: pass

    # ----- mouse on the frame -----
    def bind_chrome(self):
        cv = self.cv
        cv.tag_bind('drag', '<ButtonPress-1>', self.drag0)
        # motion and release on the canvas itself: a redraw cannot cut the drag off
        cv.bind('<B1-Motion>', self.drag, add='+'); cv.bind('<ButtonRelease-1>', self.drag_end, add='+')
        cv.tag_bind('btn', '<Enter>', lambda e: self.hover(self.btn_key(), True))
        cv.tag_bind('btn', '<Leave>', lambda e: self.hover(self.btn_key(), False))
        cv.tag_bind('btn', '<ButtonRelease-1>', self.click_btn)
        cv.tag_bind('tab', '<Enter>', lambda e: self.hover_tab(self.tab_index(), True))
        cv.tag_bind('tab', '<Leave>', lambda e: self.hover_tab(self.tab_index(), False))
        cv.tag_bind('tab', '<ButtonPress-1>', lambda e: self.select(self.tab_index()))
        cv.tag_bind('plus', '<Enter>', lambda e: self.hover_plus(True))
        cv.tag_bind('plus', '<Leave>', lambda e: self.hover_plus(False))
        cv.tag_bind('plus', '<ButtonRelease-1>', self.plus_menu)

    def btn_key(self):
        for t in self.cv.gettags('current'):
            if t.startswith('b_'): return t[2:]
    def tab_index(self):
        for t in self.cv.gettags('current'):
            if t[:1] == 't' and t[1:].isdigit(): return int(t[1:])

    def hover(self, key, on):
        if not key or ('btn_' + key) not in self.items: return
        self.items['hot'] = ('btn', key) if on else None
        self.cv.itemconfigure(self.items['btn_' + key], image=self.art.get(self.theme, 'btn_' + key + ('_hot' if on else '')))
    def hover_tab(self, i, on):
        if i is None or i not in self.items.get('tabs', {}): return
        self.items['hot'] = ('tab', i) if on else None
        ids, tw = self.items['tabs'][i]; st = self.tab_state(i); A = lambda k, w=None: self.art.get(self.theme, k, w)
        self.cv.itemconfigure(ids[0], image=A('tab_%s_l' % st)); self.cv.itemconfigure(ids[1], image=A('tab_%s_m' % st, tw - 2 * CAP))
        self.cv.itemconfigure(ids[2], image=A('tab_%s_r' % st)); self.cv.itemconfigure(ids[3], fill=self.tab_fg(i))
    def hover_plus(self, on):
        if 'plus' not in self.items: return
        self.items['hot'] = ('plus',) if on else None
        st = 'h' if on else 'n'; l, m, r = self.items['plus']; A = lambda k, w=None: self.art.get(self.theme, k, w)
        self.cv.itemconfigure(l, image=A('tab_%s_l' % st)); self.cv.itemconfigure(m, image=A('tab_%s_m' % st, 24 - 2 * CAP))
        self.cv.itemconfigure(r, image=A('tab_%s_r' % st))

    def click_btn(self, e):
        key = self.btn_key(); x, y = e.x_root, e.y_root
        if key == 'close': self.quit()
        elif key == 'min': self.toggle_collapse()
        elif key == 'gear': self.settings(x, y)
        elif key == 'chat': self.lang_menu(x, y)
        elif key == 'smile': self.smile_menu(x, y)

    def select(self, i):
        if i is None: return
        self.cur = i; self.tabs[i]['new'] = False; self.tabs[i]['follow'] = True; self.layout()

    def drag0(self, e): self._dx, self._dy, self.dragging = e.x, e.y, True
    def drag(self, e):
        if self.dragging: self.root.geometry(f'+{e.x_root - self._dx}+{e.y_root - self._dy}')
    def drag_end(self, e):
        if self.dragging: self.dragging = False; self.save_geom()
    def resize(self, e):
        x, y = self.root.winfo_rootx(), self.root.winfo_rooty()
        self.root.geometry(f'{max(280, e.x_root - x)}x{max(BOX_Y + 40, e.y_root - y)}')
    def save_geom(self):
        r = self.root; h = self.full_h if self.collapsed and self.full_h else r.winfo_height()
        CFG['geom'] = f'{r.winfo_width()}x{h}+{r.winfo_x()}+{r.winfo_y()}'; save_cfg()
    def toggle_collapse(self):
        # like minimizing the game's chat: only the title bar stays
        r = self.root
        if not self.collapsed:
            self.full_h = r.winfo_height(); self.collapsed = True
            r.geometry(f'{r.winfo_width()}x{TITLE_H + 2}')
        else:
            self.collapsed = False; r.geometry(f'{r.winfo_width()}x{self.full_h or 320}')
        self.layout()
    def quit(self):
        # Closing ends the whole program at once: translation and download threads, the
        # the models cannot keep a process alive behind a closed window.
        try: self.save_geom()
        except Exception: pass
        try: self.root.destroy()
        except Exception: pass
        os._exit(0)

    # ----- menus -----
    def menu(self, parent=None):
        T = THEMES[self.theme]
        if parent is None and self._menu is not None:   # the previous popup is closed by now
            try: self._menu.destroy()
            except tk.TclError: pass
        m = tk.Menu(parent or self.root, tearoff=0, bg=T['menu'], fg=T['text'], activebackground=T['menu_hot'], activeforeground=T['title'],
                    selectcolor=T['title'], disabledforeground=T['stamp'], font=(T['ui'], -13), bd=1, relief='solid')
        if parent is None: self._menu = m
        return m
    def settings(self, x, y):
        m = self.menu()
        lang = self.menu(m); self.lv = tk.StringVar(value=self.lang)
        for code in LANG_NAME: lang.add_radiobutton(label=NATIVE[code], value=code, variable=self.lv, command=self.set_lang)
        m.add_cascade(label=self.L('m_translate'), menu=lang)
        th = self.menu(m); self.thv = tk.StringVar(value=self.theme)
        for name in THEMES: th.add_radiobutton(label=name, value=name, variable=self.thv, command=lambda: self.set_theme(self.thv.get()))
        m.add_cascade(label=self.L('m_theme'), menu=th)
        fs = self.menu(m); self.fsv = tk.IntVar(value=int(CFG.get('font_px') or 16))
        for px in (12, 13, 14, 15, 16, 18, 20, 22): fs.add_radiobutton(label=str(px), value=px, variable=self.fsv, command=self.set_font)
        m.add_cascade(label=self.L('m_font'), menu=fs)
        self.stv = tk.BooleanVar(value=CFG.get('stamps', True)); m.add_checkbutton(label=self.L('m_stamps'), variable=self.stv, command=self.set_stamps)
        self.inv = tk.BooleanVar(value=self.input_on); m.add_checkbutton(label=self.L('m_input'), variable=self.inv, command=self.set_input)
        self.ouv = tk.BooleanVar(value=bool(CFG.get('only_users'))); m.add_checkbutton(label=self.L('m_only'), variable=self.ouv, command=self.set_only)
        self.llv = tk.BooleanVar(value=CFG.get('llm', True)); m.add_checkbutton(label=self.L('m_llm'), variable=self.llv, command=self.set_llm)
        m.add_separator()
        m.add_command(label=self.L('m_reload'), command=self.reload_tabs)
        m.add_command(label=self.L('m_folder'), command=self.open_folder)
        if CFG.get('install_id'):   # sharing: the anonymous id and deleting what was sent (privacy page)
            m.add_command(label=self.L('m_install') % CFG['install_id'][:8] + '…', command=lambda: self.copy(CFG['install_id']))
            m.add_command(label=self.L('m_delshare'), command=self.delete_shared)
        m.add_command(label=self.L('m_close'), command=self.quit)
        m.tk_popup(x, y)
    def plus_menu(self, e):
        m = self.menu()
        m.add_command(label=self.L('m_plus1'), state='disabled')
        m.add_command(label=self.L('m_plus2'), state='disabled')
        m.add_command(label=self.L('m_reload'), command=self.reload_tabs)
        m.tk_popup(e.x_root, e.y_root)
    def lang_menu(self, x, y):
        m = self.menu()
        m.add_command(label=self.L('m_mymsg'), state='disabled')
        for code in LANG_NAME: m.add_radiobutton(label=NATIVE[code], value=code, variable=self.tv, command=self.set_to)
        m.tk_popup(x, y)
    def smile_menu(self, x, y):
        m = self.menu()
        for s in SMILES: m.add_command(label=s, command=lambda s=s: self.put_text(s))
        m.tk_popup(x, y)
    def put_text(self, s):
        self.focus_input(); self.hint(False); self.entry.insert('insert', s)
    def share_loop(self):
        while True:
            try:
                if self.db.get('shareCollect'): share.send(os.path.join(SHARE_DIR, 'chat.jsonl'), CFG, VERSION, save_cfg)
            except Exception: pass
            time.sleep(share.EVERY)
    def delete_shared(self):
        def go():
            try: msg = self.L('msg_deleted') % share.delete(CFG)
            except Exception as e: msg = self.L('msg_delerr') % str(e)[:60]
            self.q.put(('note', msg))
        threading.Thread(target=go, daemon=True).start()
    def open_folder(self):
        try: os.startfile(APP)
        except Exception: pass

    def context(self, e, t):
        """right click on a line: mark a bad translation for the review, copy"""
        idx = t.index('@%d,%d' % (e.x, e.y))
        eid = next((int(n[1:]) for n in t.tag_names(idx) if n[:1] == 'e' and n[1:].isdigit()), None)
        ent = self.entries.get(eid)
        m = self.menu()
        if ent:
            if ent.get('out'):
                other = 'orig' if ent.get('shown') == 'tr' else 'tr'
                m.add_command(label=self.L('ctx_orig' if other == 'orig' else 'ctx_tr'), command=lambda: self.swap(eid, other))
            m.add_command(label=self.L('ctx_bad'), command=lambda: self.flag_bad(eid))
            if ent.get('out'): m.add_command(label=self.L('ctx_copy_tr'), command=lambda: self.copy(ent['out']))
            m.add_command(label=self.L('ctx_copy'), command=lambda: self.copy(ent['text']))
        else:
            line = t.get(idx + ' linestart', idx + ' lineend')
            m.add_command(label=self.L('ctx_copy'), command=lambda: self.copy(line))
        m.tk_popup(e.x_root, e.y_root)
    def flag_bad(self, eid):
        ent = self.entries.get(eid) or {}
        self.engine.flag(eid, 'bad', text=ent.get('text'), out=ent.get('out'), dst=ent.get('dst'))
        for tab in self.tabs:   # the mark shows: red arrow, underlined line
            t = tab['text']
            t.tag_configure('e%d' % eid, underline=True)
    def copy(self, s):
        self.root.clipboard_clear(); self.root.clipboard_append(s or '')

    def set_lang(self):
        self.lang = self.lv.get(); CFG['lang'] = self.lang; save_cfg(); self.lang_changed()
    def lang_changed(self):
        # the interface follows the language too; the placeholder is redrawn in it
        if self.ph: self.entry.delete(0, 'end'); self.ph = False; self.hint(True)
        if not DEMO and self.lang != 'en': self.engine.prefetch(('en', self.lang))
        self.layout()
    def set_to(self): CFG['to'] = self.tv.get(); save_cfg()
    def set_theme(self, v):
        self.theme = v; CFG['theme'] = v; save_cfg(); self.apply_theme()
    def set_font(self):
        CFG['font_px'] = self.fsv.get(); save_cfg(); self.apply_theme()
    def set_stamps(self):
        CFG['stamps'] = self.stv.get(); save_cfg()
        for tab in self.tabs: self.style_text(tab['text'])
        self.layout()   # hidden times change how many lines there are
    def set_input(self):
        on = self.inv.get()
        if not on and self.focused(): self.back_to_game()
        self.input_on = CFG['input'] = on; save_cfg(); self.layout()
    def set_only(self): CFG['only_users'] = self.ouv.get(); save_cfg()
    def set_llm(self):
        CFG['llm'] = self.llv.get(); save_cfg()
        if not DEMO: self.engine.enable_llm(CFG['llm'])

    # ----- focus: the window never takes it from the game, except for our input -----
    def hwnd(self): return int(self.root.wm_frame(), 16)
    def no_activate(self, on):
        try:
            h = self.hwnd(); st = user32.GetWindowLongW(h, GWL_EXSTYLE)
            st = (st | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW) if on else (st & ~WS_EX_NOACTIVATE)
            user32.SetWindowLongW(h, GWL_EXSTYLE, st)
        except Exception: pass
    def focused(self):
        try: return self.root.focus_get() is self.entry
        except Exception: return False   # focus_get() can fail while a menu is open
    def focus_input(self, e=None):
        if not self.input_on: return
        fg = user32.GetForegroundWindow()
        if fg and fg != self.hwnd(): self.game = fg
        self.no_activate(False)
        r = self.root; r.deiconify(); r.lift(); r.focus_force(); self.entry.focus_set()
        try: user32.SetForegroundWindow(self.hwnd())
        except Exception: pass
    def focus_gone(self):
        # clicked into the game (or Alt+Tab) without Enter/Esc: back to "never takes the focus"
        try: fg = user32.GetForegroundWindow()
        except Exception: fg = None
        if fg != self.hwnd(): self.no_activate(True)
        self.hint(True)
    def back_to_game(self):
        self.entry.delete(0, 'end'); self.ph = False
        self.no_activate(True)
        if self.game: user32.SetForegroundWindow(self.game)
        self.hint(True)
    def hint(self, on):
        T = THEMES[self.theme]
        if on and not self.ph and not self.entry.get() and not self.focused():
            self.entry.insert(0, self.L('hint')); self.entry.configure(fg=T['hint']); self.ph = True
        elif not on and self.ph:
            self.entry.delete(0, 'end'); self.entry.configure(fg=T['text']); self.ph = False

    # ----- the chat log -----
    def logpath(self): return os.path.join(CFG['wow'], 'Logs', 'WoWChatLog.txt')
    def history(self):
        log = self.logpath()
        if not os.path.exists(log): return
        with open(log, 'rb') as f:
            f.seek(max(0, os.path.getsize(log) - 60000))
            for line in f.read().decode('utf-8', 'replace').splitlines()[-150:]:
                p = parse(line)
                if p: self.q.put(('old', p))
    def tail(self):
        log = self.logpath()
        while not os.path.exists(log): time.sleep(2)
        f = open(log, 'rb')
        # history: the last 150 lines already in the log (no translation for them)
        f.seek(max(0, os.path.getsize(log) - 60000))
        for line in f.read().decode('utf-8', 'replace').splitlines()[-150:]:
            p = parse(line)
            if p: self.q.put(('old', p))
        buf, checked = b'', time.time()
        while True:
            chunk = f.readline()
            if chunk:
                buf += chunk
                if buf.endswith(b'\n'):   # the game may flush half a line: wait for its end
                    p = parse(buf.decode('utf-8', 'replace')); buf = b''
                    if p: self.q.put(('msg', p))
                continue
            time.sleep(0.2)
            if time.time() - checked > 3:
                checked = time.time()
                try:
                    if os.path.getsize(log) < f.tell():   # the log was cut or made anew
                        f.close(); f = open(log, 'rb'); buf = b''
                except OSError:
                    pass

    def pump(self):
        try:
            for _ in range(500):
                try: kind, data = self.q.get_nowait()
                except queue.Empty: break
                try:
                    if kind == 'msg':
                        if not self.link_live(): self.show(data)   # the log only while the pixel link is silent
                    elif kind == 'link': self.on_link(data)
                    elif kind == 'note': self.write(self.tabs[self.cur], data, 'sent')
                    elif kind == 'old': self.show(data, translate_it=False)
                    elif kind == 'tr': self.add_tr(*data)
                except Exception:
                    pass   # one odd line must not stop the chat
            self.watch_saved()
            st = self.status_text()
            if st != self.status_shown and 'status' in self.items:
                self.status_shown = st; self.cv.itemconfigure(self.items['status'], text=st)
        except Exception:
            pass
        finally:
            self.root.after(100, self.pump)

    def targets(self, typ, chan):
        out = []
        for tab in self.tabs:
            types, chans = tab['types'], tab['chans']
            # like the game: a channel shows only in tabs that list it ("CHANNEL" among
            # the message types is about channel notices, not about every channel)
            if typ == 'CHANNEL': hit = chan.lower() in chans
            else: hit = typ in types or (typ.endswith('_LEADER') and typ[:-7] in types) or (typ == 'WHISPER_INFORM' and 'WHISPER' in types)
            if hit or (not types and not chans): out.append(tab)
        return out or [self.tabs[0]]

    def ctag(self, col):
        for tab in self.tabs: tab['text'].tag_configure('c' + col, foreground=col)
        return 'c' + col

    def wheel_done(self, t):
        for tab in self.tabs:
            if tab['text'] is t: tab['follow'] = t.yview()[1] >= 0.999

    def fit(self):
        """Like the game's chat: the lines sit on the bottom of the box, a whole number of
        them (the top line is never cut in half); a few lines leave the space above empty."""
        if self.collapsed or not getattr(self, 'box', None) or not self.tabs: return
        tab = self.tabs[self.cur]; t = tab['text']; w, bottom = self.box
        lh = self.f_chat.metrics('linespace'); rows = max(1, (bottom - BOX_Y - 10) // lh)
        n = 0
        if t.compare('end-1c', '!=', '1.0'):
            try: n = t.count('1.0', 'end', 'update', 'displaylines')
            except tk.TclError: n = rows
            n = (n[0] if isinstance(n, (tuple, list)) else n) or 0
        tab['full'] = n >= rows
        h = min(rows, n) * lh + 10
        t.place(x=1, y=bottom - h, width=w, height=h)
        if tab.get('follow', True): t.see('end'); self.root.after_idle(t.see, 'end')

    def write(self, tab, *chunks, mark=False, flag=True):
        """append a line to a tab; follow the end only if the reader is at the end"""
        t = tab['text']
        t.configure(state='normal')
        # the newline goes before a line, not after it: the last line sits right on the bottom
        if t.compare('end-1c', '!=', '1.0'): t.insert('end', '\n')
        t.insert('end', *chunks)
        mk = None
        if mark:   # where the translation will go: right under this line
            self.marks += 1; mk = 'm%d' % self.marks
            t.mark_set(mk, 'end-1c'); t.mark_gravity(mk, 'left')
        n = int(t.index('end-1c').split('.')[0])
        if n > 1500: t.delete('1.0', '%d.0' % (n - 1000))
        t.configure(state='disabled')
        if tab.get('follow', True): t.see('end')
        if tab is self.tabs[self.cur]:
            if not tab.get('full'): self.fit()
        elif flag and not tab['new']:
            tab['new'] = True; self.redraw_soon()
        return mk

    def redraw_soon(self):
        if not self.redraw_due:
            self.redraw_due = True
            self.root.after(150, self._redraw)
    def _redraw(self):
        if self.dragging: self.root.after(150, self._redraw); return   # not while the window is dragged
        self.redraw_due = False; self.layout()

    def is_me(self, author): return norm_name(author) in self.me

    # once the pixel link has worked, the log is ignored for the session (the game writes it in one go
    # at logout: those lines were already shown) - the strip is hidden while the chat is quiet
    def link_live(self): return getattr(self, 'link', None) is not None and self.link.alive > 0

    def on_link(self, f):
        # a record from the addon's pixel strip, the moment it happened in the game
        if f[0] == 'C' and len(f) >= 7:
            typ, num, chan, author, lang, text = f[1:7]
            ncol = f[7] if len(f) > 7 and re.fullmatch(r'[0-9a-fA-F]{6}', f[7] or '') else ''
            if typ == 'CHANNEL': chan = chan.split(' - ')[0].strip()
            self.show((typ, chan, author.strip(), text, time.strftime('%H:%M'), num, ncol))
        elif f[0] == 'U' and len(f) >= 3:
            self.users.add(norm_name(f[1]))
        elif f[0] == 'M' and len(f) >= 3:
            self.me.add(norm_name(f[1]))
            if f[2] in LANG_NAME and f[2] != CFG.get('addon_lang'):   # the language chosen in the addon
                CFG['addon_lang'] = CFG['lang'] = self.lang = f[2]; save_cfg(); self.lang_changed()

    def show(self, p, translate_it=True):
        typ, chan, author, text, stamp, num = p[:6]
        # the server's answer to hidden addon whispers (ours and other addons'): noise, not chat
        if typ == 'SYSTEM' and NOT_FOUND.match(text): return
        col = self.colors.get('CHANNEL' + num) if typ == 'CHANNEL' and ('CHANNEL' + num) in self.colors else \
              self.colors.get(typ, THEMES[self.theme]['text'])
        who = NAME_AT if author else ''   # the name's place: it gets its class colour
        if typ == 'CHANNEL': head = '[' + (num + '. ' if num else '') + chan + '] ' + who + ': '
        elif typ in LABEL: head = '[' + LABEL[typ] + '] ' + who + ': '
        elif typ in ('SAY', 'MONSTER_SAY'): head = who + ' says: '
        elif typ in ('YELL', 'MONSTER_YELL'): head = who + ' yells: '
        elif typ in ('WHISPER', 'MONSTER_WHISPER', 'BN_WHISPER'): head = who + ' whispers: '
        elif typ == 'EMOTE': head = author + ' '
        elif typ in ('TEXT_EMOTE', 'MONSTER_EMOTE', 'RAID_BOSS_EMOTE', 'ACHIEVEMENT', 'GUILD_ACHIEVEMENT'):
            head, text = '', text.replace('%s', author)
        elif typ == 'WHISPER_INFORM': head = 'To ' + who + ': '
        else: head = who + ': ' if who else ''
        tag = self.ctag(col)
        # what gets translated: messages of other players and NPCs (not mine, not "To X")
        want = translate_it and bool(author) and typ not in NO_TR and not self.is_me(author)
        # the addon's setting: whispers, party and raid only from players with BabelChat
        if want and CFG.get('only_users') and typ in GROUP_TYPES and norm_name(author) not in self.users: want = False
        eid = self.engine.new_id() if want else None
        et = ('e%d' % eid,) if eid else ()
        # the name in its class colour, like in the game (the addon sends it with the line; remembered)
        if len(p) > 6 and p[6]: self.class_col[norm_name(author)] = '#' + p[6]
        ncol = self.class_col.get(norm_name(author))
        pre, _, post = head.partition(NAME_AT)
        parts = [pre, (tag,) + et]
        if NAME_AT in head: parts += ['[' + author + ']', ((self.ctag(ncol) if ncol else tag),) + et]
        xt = ('x%d' % eid,) if eid else ()
        parts += [post, (tag,) + et, text, (tag,) + et + xt]
        marks = []
        for tab in self.targets(typ, chan):
            self.write(tab, '[' + stamp + '] ', ('stamp',) + et, *parts, flag=translate_it)
            marks.append(tab['text'])
        if want:
            self.entries[eid] = {'text': text, 'out': None, 'dst': self.lang, 'shown': 'orig', 'tag': tag}
            if len(self.entries) > 5000:
                for k in list(self.entries)[:1000]: del self.entries[k]
            self.engine.submit({'id': eid, 'text': text, 'dst': self.lang, 'kind': 'in', 'type': typ, 'chan': chan,
                                'who': author, 'marks': marks, 'tag': tag})

    def add_tr(self, job, out):
        """the translation takes the place of the message text (the original: hover, right click)"""
        if job.get('kind') == 'out': return self.copied(job, out)
        ent = self.entries.get(job['id'])
        if ent is None: return
        ent['out'] = out
        if out: self.swap(job['id'], 'tr')

    def swap(self, eid, show):
        """put the translation ('tr') or the original ('orig') into the line of message eid, in every tab"""
        ent = self.entries.get(eid)
        if not ent or (show == 'tr' and not ent.get('out')): return
        ent['shown'] = show
        new = ent['out'] if show == 'tr' else ent['text']
        tags = (ent['tag'], 'e%d' % eid, 'x%d' % eid) + (('trd',) if show == 'tr' else ())
        for tab in self.tabs:
            t = tab['text']
            try:
                r = t.tag_ranges('x%d' % eid)
                if not r: continue
                t.configure(state='normal')
                start = t.index(r[0])
                t.delete(r[0], r[-1])
                t.insert(start, new, tags)
                t.configure(state='disabled')
                if tab.get('follow', True): t.see('end')
                if tab is self.tabs[self.cur] and not tab.get('full'): self.fit()
            except tk.TclError:
                pass

    # ----- the original on hover -----
    def hover_line(self, e, t):
        idx = t.index('@%d,%d' % (e.x, e.y))
        eid = next((int(n[1:]) for n in t.tag_names(idx) if n[:1] == 'x' and n[1:].isdigit()), None)
        ent = self.entries.get(eid)
        if not ent or not ent.get('out') or ent.get('shown') != 'tr':
            self.tip_hide(); return
        if getattr(self, 'tip_eid', None) == eid: return
        self.tip_hide(); self.tip_eid = eid
        self.tip_job = self.root.after(350, lambda: self.tip_show(ent['text'], e.x_root, e.y_root))
    def tip_show(self, text, x, y):
        T = THEMES[self.theme]
        w = self.tip = tk.Toplevel(self.root); w.overrideredirect(True); w.attributes('-topmost', True)
        tk.Label(w, text=self.L('tip_orig') + ' ' + text, bg=T['menu'], fg=T['text'], font=self.f_chat, wraplength=420,
                 justify='left', bd=1, relief='solid', padx=6, pady=3).pack()
        w.geometry('+%d+%d' % (x + 14, y + 16))
    def tip_hide(self, e=None):
        if getattr(self, 'tip_job', None): self.root.after_cancel(self.tip_job); self.tip_job = None
        if getattr(self, 'tip', None): self.tip.destroy(); self.tip = None
        self.tip_eid = None

    def send(self, e=None):
        text = '' if self.ph else self.entry.get().strip()
        if not text: self.back_to_game(); return
        cmd, msg = split_command(text)
        lang = self.out_lang(cmd)
        self.back_to_game()
        if not msg.strip():
            self.copied({'cmd': cmd, 'text': '', 'dst': lang}, None); return
        self.engine.submit({'id': self.engine.new_id(), 'text': msg, 'dst': lang, 'kind': 'out', 'cmd': cmd})
    def out_lang(self, cmd):
        """the language my message goes out in. Rule (user, 2026-11-27): General and Trade are
        always English, whatever I write in; elsewhere - the language picked in the input bar"""
        m = re.match(r'^/(\d{1,2})\s', cmd or '')
        if m:
            names = {str(c[0]): str(c[1]).lower() for c in ((self.db.get('chat') or {}).get('channels') or [])
                     if isinstance(c, (list, tuple)) and len(c) >= 2}
            name = names.get(m.group(1), {'1': 'general', '2': 'trade'}.get(m.group(1), ''))
            if name.startswith(('general', 'trade')): return 'en'
        elif re.match(r'^/(general|trade)\b', cmd or '', re.I):
            return 'en'
        return self.tv.get() if self.tv.get() in LANG_NAME else 'en'
    def copied(self, job, out):
        s = job.get('cmd', '') + (out or job['text'])
        self.copy(s)
        self.write(self.tabs[self.cur], f'→ {FLAG.get(job["dst"], "?")}: {s}   {self.L("paste")}', 'sent')

    def demo(self):
        # BC_DEMO=1: the design concept's messages instead of the chat log
        for p in [('CHANNEL', 'General', 'WhirlWindy', 'LF tank for RFC', '15:32', '1'),
                  ('CHANNEL', 'General', 'Archibald', 'WTS [Minor Healing Potion] x20', '15:33', '1'),
                  ('GUILD', '', 'Stabitha', 'anyone for DM?', '15:34', ''),
                  ('CHANNEL', 'Trade', 'FrostyMage', 'WTS [Deepmoss Tunic]', '15:35', '2'),
                  ('PARTY', '', 'Babylhunter', "let's go!", '15:36', ''),
                  ('CHANNEL', 'General', 'Brokenspear', 'LFM for WC', '15:37', '1'),
                  ('GUILD', '', 'Druid', 'good luck!', '15:38', '')]:
            self.show(p, translate_it=False)
        if os.environ.get('BC_DEMO_TR'):
            t = self.tabs[self.cur]; c = self.ctag(self.colors['CHANNEL'])
            mk = self.write(t, '[15:39] ', 'stamp', '[1. General] [Pater Pastitsios]: кто идет в мертвые копи, нужен хил', c, mark=True)
            self.entries[1] = {'text': 'кто идет в мертвые копи, нужен хил', 'out': None, 'dst': 'uk'}
            self.add_tr({'id': 1, 'marks': [(t['text'], mk)], 'tag': c}, 'хто йде в Мертві копальні, потрібен хілер')

if __name__ == '__main__':
    if os.environ.get('BC_SELFTEST'):   # build check: translate offline, write the result, exit
        out = os.environ['BC_SELFTEST']
        import traceback
        try: r = offline.translate('кто идет в мертвые копи, нужен хил', 'uk')
        except Exception: r = 'ERROR ' + traceback.format_exc()
        open(out, 'w', encoding='utf-8').write(str(r)); sys.exit(0)
    if DEMO:
        CFG['geom'] = os.environ.get('BC_DEMO_GEOM', '600x260+40+40')
        if os.environ.get('BC_DEMO_THEME'): CFG['theme'] = os.environ['BC_DEMO_THEME']
        CFG['input'] = bool(os.environ.get('BC_DEMO_INPUT'))
    App().root.mainloop()
    os._exit(0)
