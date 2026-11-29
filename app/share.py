"""Sending the shared chat to revaddons.com - only when the player turned sharing on in the addon.
The package is the new part of %APPDATA%\\BabelChat\\share\\chat.jsonl (anonymous: no authors, names
replaced with <player>, see export_share in babelchat.pyw), gzip, at most every 15 minutes. The
position in the file moves only after the server accepted the package (200). Privacy page:
https://revaddons.com/babelchat/privacy/ - the player can delete everything sent from this install."""
import os, io, gzip, json, time, uuid, urllib.request, urllib.error

URL = 'https://revaddons.com/api/babelchat/share'
PRIVACY = 'https://revaddons.com/babelchat/privacy/'
EVERY = 15 * 60            # seconds between packages
MAX_GZ = 1_800_000         # under the server's 2 MB
STATE = {'last': None}     # the last result, for the window

def install_id(cfg):
    """one random id per install (no personal data); the player can see it and delete by it"""
    if not cfg.get('install_id'):
        cfg['install_id'] = str(uuid.uuid4())
    return cfg['install_id']

def _post(lines, cfg, version):
    body = gzip.compress(b''.join(lines))
    req = urllib.request.Request(URL, data=body, method='POST', headers={
        'Content-Type': 'application/gzip', 'X-BabelChat-Install': install_id(cfg), 'X-BabelChat-Version': version,
        'User-Agent': 'BabelChat/' + version})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        try: return e.code, json.load(e)
        except Exception: return e.code, {}

def send(path, cfg, version, save):
    """send what is new in path; returns accepted lines or None. cfg keeps share_pos / share_retry_at."""
    if not os.path.exists(path) or time.time() < cfg.get('share_retry_at', 0): return None
    pos = int(cfg.get('share_pos', 0))
    with open(path, 'rb') as f:
        f.seek(pos); data = f.read()
    lines = [l if l.endswith(b'\n') else l + b'\n' for l in data.splitlines(keepends=True) if l.strip()]
    if not lines: return 0
    if not data.endswith(b'\n'):   # the exporter is still writing the last line
        lines = lines[:-1]; data = data[:data.rfind(b'\n') + 1]
    accepted, done = 0, 0
    queue = [lines]
    while queue:
        part = queue.pop(0)
        if len(gzip.compress(b''.join(part))) > MAX_GZ and len(part) > 1:   # too big: halves
            h = len(part) // 2; queue[:0] = [part[:h], part[h:]]; continue
        code, ans = _post(part, cfg, version)
        if code == 200:
            accepted += int(ans.get('accepted', 0))
        elif code in (400, 413):
            if len(part) > 1:   # split and try the halves; a single bad line is skipped
                h = len(part) // 2; queue[:0] = [part[:h], part[h:]]; continue
        else:                  # 429, 5xx, no network: later, from the same place
            cfg['share_retry_at'] = time.time() + 3600
            cfg['share_pos'] = pos + done; save()
            STATE['last'] = ('wait', code)
            return accepted
        done += sum(len(l) for l in part)
        cfg['share_pos'] = pos + done; save()
    STATE['last'] = ('ok', accepted)
    return accepted

def delete(cfg):
    """delete everything this install has sent; returns the number deleted or raises"""
    req = urllib.request.Request(URL, method='DELETE', headers={'X-BabelChat-Install': install_id(cfg), 'User-Agent': 'BabelChat'})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r).get('deleted', 0)
