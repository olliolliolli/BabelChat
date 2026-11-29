"""BabelChat's live translator: a small local language model (Gemma 3 4B) run by llama.cpp's
server on this PC - offline after a one-time download, no keys. It translates the way players
write: short, casual, with the reader's gamer slang; the game dictionary tells it the terms and
place names (English names stay English for languages the game has no official translation in).
The server is a hidden child process tied to BabelChat with a Windows job object: when the
program ends for any reason, the server ends with it."""
import os, io, json, time, socket, zipfile, threading, subprocess, urllib.request, ctypes
from ctypes import wintypes

APP = os.path.join(os.environ.get('APPDATA', '.'), 'BabelChat')
DIR = os.path.join(APP, 'llm')
BIN = os.path.join(DIR, 'bin')
MODEL = os.path.join(DIR, 'gemma-3-4b-it-Q4_K_M.gguf')
MODEL_URL = 'https://huggingface.co/ggml-org/gemma-3-4b-it-GGUF/resolve/main/gemma-3-4b-it-Q4_K_M.gguf'
# a bigger teacher for the overnight training data (the 4B model stays the live translator); ~8 GB of video memory
TEACHER = os.path.join(DIR, 'gemma-3-12b-it-Q4_K_M.gguf')
TEACHER_URL = 'https://huggingface.co/ggml-org/gemma-3-12b-it-GGUF/resolve/main/gemma-3-12b-it-Q4_K_M.gguf'
RELEASES = 'https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=20'
NAMES = {'en': 'English', 'uk': 'Ukrainian', 'de': 'German', 'fr': 'French', 'es': 'Spanish', 'it': 'Italian',
         'pt': 'Brazilian Portuguese', 'ru': 'Russian', 'pl': 'Polish'}
UA = {'User-Agent': 'BabelChat'}
STATUS = {'dl': None, 'state': 'off'}   # dl: (what, percent); state: off / downloading / starting / ready / failed

def server_exe():
    for root, _, files in os.walk(BIN):
        if 'llama-server.exe' in files: return os.path.join(root, 'llama-server.exe')
    return None
def have(): return os.path.exists(MODEL) and server_exe() is not None

def _get(url, dest, what):
    tmp = dest + '.part'
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r, open(tmp, 'wb') as f:
        total, done = int(r.headers.get('Content-Length') or 0), 0
        while True:
            chunk = r.read(1 << 20)
            if not chunk: break
            f.write(chunk); done += len(chunk)
            STATUS['dl'] = (what, int(done * 100 / total) if total else 0)
    os.replace(tmp, dest)

def download():
    """llama.cpp's server (Vulkan build: NVIDIA, AMD and Intel cards, no CUDA needed) and the model"""
    os.makedirs(DIR, exist_ok=True)
    STATUS['state'] = 'downloading'
    try:
        if server_exe() is None:
            rels = json.load(urllib.request.urlopen(urllib.request.Request(RELEASES, headers=UA), timeout=60))
            asset = next(a for r in rels for a in r.get('assets', []) if a['name'].endswith('-bin-win-vulkan-x64.zip'))
            z = os.path.join(DIR, 'llama.zip')
            _get(asset['browser_download_url'], z, 'llama.cpp')
            with zipfile.ZipFile(z) as zf: zf.extractall(BIN)
            os.remove(z)
        if not os.path.exists(MODEL):
            _get(MODEL_URL, MODEL, 'Gemma 3 4B')
        return True
    except Exception:
        STATUS['state'] = 'failed'
        return False
    finally:
        STATUS['dl'] = None

# ----- the server, tied to this process -----
_k32 = ctypes.windll.kernel32
class _JOBINFO(ctypes.Structure):
    _fields_ = [('PerProcessUserTimeLimit', ctypes.c_int64), ('PerJobUserTimeLimit', ctypes.c_int64), ('LimitFlags', wintypes.DWORD),
                ('MinimumWorkingSetSize', ctypes.c_size_t), ('MaximumWorkingSetSize', ctypes.c_size_t), ('ActiveProcessLimit', wintypes.DWORD),
                ('Affinity', ctypes.c_size_t), ('PriorityClass', wintypes.DWORD), ('SchedulingClass', wintypes.DWORD)]
class _IOCOUNT(ctypes.Structure):
    _fields_ = [(n, ctypes.c_uint64) for n in ('r', 'w', 'o', 'rb', 'wb', 'ob')]
class _EXTINFO(ctypes.Structure):
    _fields_ = [('Basic', _JOBINFO), ('Io', _IOCOUNT), ('ProcessMemoryLimit', ctypes.c_size_t), ('JobMemoryLimit', ctypes.c_size_t),
                ('PeakProcessMemoryUsed', ctypes.c_size_t), ('PeakJobMemoryUsed', ctypes.c_size_t)]
_k32.CreateJobObjectW.restype = wintypes.HANDLE
_k32.OpenProcess.restype = wintypes.HANDLE

def _tie_to_us(pid):
    """the child dies when BabelChat's process ends (the job's last handle closes)"""
    job = _k32.CreateJobObjectW(None, None)
    info = _EXTINFO(); info.Basic.LimitFlags = 0x2000   # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    _k32.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info))
    h = _k32.OpenProcess(0x1F0FFF, False, pid)
    _k32.AssignProcessToJobObject(wintypes.HANDLE(job), wintypes.HANDLE(h))
    return job

class Server:
    def __init__(self, model=None):
        self.proc, self.port, self.job, self.lock = None, None, None, threading.Lock()
        self.model = model or MODEL

    def start(self):
        STATUS['state'] = 'starting'
        exe = server_exe()
        for gpu in (99, 0):   # the whole model on the video card; if that fails, the processor
            s = socket.socket(); s.bind(('127.0.0.1', 0)); self.port = s.getsockname()[1]; s.close()
            args = [exe, '-m', self.model, '--host', '127.0.0.1', '--port', str(self.port), '-ngl', str(gpu), '-c', '2048',
                    '--threads', '4', '--parallel', '1', '--no-webui']
            self.proc = subprocess.Popen(args, cwd=os.path.dirname(exe), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                         creationflags=0x08000000)   # CREATE_NO_WINDOW
            self.job = _tie_to_us(self.proc.pid)
            for _ in range(240):   # loading takes a few seconds
                if self.proc.poll() is not None: break
                try:
                    with urllib.request.urlopen('http://127.0.0.1:%d/health' % self.port, timeout=2) as r:
                        if r.status == 200: STATUS['state'] = 'ready'; return True
                except Exception:
                    pass
                time.sleep(0.5)
            try: self.proc.kill()
            except Exception: pass
        STATUS['state'] = 'failed'
        return False

    def ask(self, messages, max_tokens=200, temperature=0.2):
        body = json.dumps({'messages': messages, 'temperature': temperature, 'top_p': 0.9, 'max_tokens': max_tokens}).encode()
        req = urllib.request.Request('http://127.0.0.1:%d/v1/chat/completions' % self.port, body, {'Content-Type': 'application/json'})
        with self.lock, urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)['choices'][0]['message']['content'].strip()

# ----- the prompt -----
EXAMPLES = {
 'uk': [('selling Summon Services to Tanaris, Winterspring /W me for Invite -Price 2g', 'Продам саммон у Tanaris і Winterspring, пишіть у пп — кину інвайт. Ціна 2г'),
        ('want to buy darna portal', 'Куплю портал у Darnassus'), ('want to buy [Arcanite Bar] x5, pst', 'Куплю [Arcanite Bar] x5, пишіть'),
        ('LF tank for RFC', 'Шукаємо танка в RFC'), ('need 1 more heal for UBRS, pst', 'Треба ще одного хіла в UBRS, пишіть'),
        ('LF2M dps for BRD runs', 'Шукаємо ще двох дд на проходи BRD'),
        ('кто идет в мертвые копи, нужен хил', 'Хто йде в Deadmines? Потрібен хіл'),
        ('lol that wipe was my fault, sorry guys', 'лол, той вайп через мене, вибачте'),
        ('anyone know when the server restarts?', 'хтось знає, коли рестарт сервера?')],
 'ru': [('selling Summon Services to Tanaris, Winterspring /W me for Invite -Price 2g', 'Продам саммон в Танарис и Зимние Ключи, пишите в лс — кину инвайт. Цена 2з'),
        ('want to buy darna portal', 'Куплю портал в Дарнас'),
        ('LF tank for RFC', 'Ищем танка в Огненную пропасть'), ('need 1 more heal for UBRS, pst', 'Нужен ещё один хил в ВЧГ, пишите'),
        ('lol that wipe was my fault, sorry guys', 'лол, этот вайп из-за меня, сорян')],
}
def system_prompt(dst, notes):
    lang = NAMES[dst]
    s = ('You translate chat messages from World of Warcraft (classic, server WoW: Forever) into %s. Write the message exactly '
         'the way a native %s-speaking player would type it in game chat: short, casual and natural, with the gamer slang %s '
         'players really use, the same tone, no extra words. Keep player names, item names in [brackets], numbers and prices '
         '(2g, 50s) as they are; every place name, abbreviation and number of the message must be in your answer. Never explain, never add quotes or notes: answer with the translated message only.') % (lang, lang, lang)
    s += ('\nMost messages are ordinary talk between players, not trade: translate exactly what is written, '
          'never add items, names, prices or offers that are not in the message.')
    if notes: s += '\nUse these names and terms:\n' + '\n'.join(notes)
    return s

def translate(server, text, dst, notes):
    msgs = [{'role': 'system', 'content': system_prompt(dst, notes)}]
    for a, b in EXAMPLES.get(dst, []):
        msgs += [{'role': 'user', 'content': a}, {'role': 'assistant', 'content': b}]
    msgs.append({'role': 'user', 'content': text})
    out = server.ask(msgs, max_tokens=min(400, 40 + len(text) * 2))
    return out.strip().strip('"').strip()
