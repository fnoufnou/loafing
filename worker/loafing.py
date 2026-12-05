"""Loafing ingest worker.

Reads the camera's 60-second segments (read-only), decides each minute whether the corgi is
in bed, cuts the stay into poses, makes a still, a 3-second loop and a name for each pose,
and syncs the public data to the web server.
"""
import datetime as dt, io, json, math, os, random, re, signal, subprocess, sys, time
from zoneinfo import ZoneInfo
import numpy as np
from PIL import Image
from feat import Feat, saturation
import names
import seal

SEG_DIR = os.environ.get('LOAFING_SEGMENTS', '/camera/segments')
DATA = os.environ.get('LOAFING_DATA', '/data')
PUB = os.path.join(DATA, 'pub')
TZ = ZoneInfo(os.environ.get('LOAFING_TZ', 'Europe/Amsterdam'))
SYNC = os.environ.get('LOAFING_SYNC', '')            # user@host, empty = no sync
SYNC_KEY = os.environ.get('LOAFING_SYNC_KEY', '/keys/id_ed25519')
SYNC_KNOWN = os.environ.get('LOAFING_SYNC_KNOWN_HOSTS', '/keys/known_hosts')
CATCHUP = int(os.environ.get('LOAFING_CATCHUP_MINUTES', '180'))
FRAME_AT = 28.5          # seconds into the segment: still = first frame of the loop
SIM_NEW = 0.88           # below this for 2 minutes = new pose
MIN_POSE = 5             # minutes before a pose is published
SEG_RE = re.compile(r'^seg_(\d{8}T\d{6})Z\.mp4$')
HERE = os.path.dirname(os.path.abspath(__file__))
PROBES = json.load(open(os.path.join(HERE, 'probes.json')))
W_IN = np.array(PROBES['inbed']['coef'], np.float32); B_IN = PROBES['inbed']['intercept']
W_P = np.array(PROBES['pose']['coef'], np.float32); B_P = np.array(PROBES['pose']['intercept'], np.float32)
GROUPS = PROBES['pose']['classes']; MIN_CONF = 0.7; NIGHT_SAT = PROBES['night_sat_max']
running = True


def log(*a):
    print(dt.datetime.now(dt.timezone.utc).strftime('%H:%M:%S'), *a, flush=True)


def stop(*_):
    global running
    running = False


def wjson(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w') as f:
        json.dump(obj, f, separators=(',', ':'))
    os.replace(tmp, path)


def rjson(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def seg_time(name):
    return dt.datetime.strptime(SEG_RE.match(name).group(1), '%Y%m%dT%H%M%S').replace(tzinfo=dt.timezone.utc)


def minute_of(seg_name):
    """The local minute a segment stands for (taken at FRAME_AT seconds)."""
    t = seg_time(seg_name) + dt.timedelta(seconds=FRAME_AT)
    return t.astimezone(TZ).replace(second=0, microsecond=0)


def iso(t):
    return t.astimezone(TZ).isoformat(timespec='minutes')


def ffmpeg(args, timeout=60):
    r = subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin', *args],
                       capture_output=True, timeout=timeout)
    if r.returncode:
        raise RuntimeError(r.stderr.decode(errors='replace')[-300:])
    return r.stdout


def grab(seg, scale=None):
    vf = ['-vf', f'scale={scale}'] if scale else []
    png = ffmpeg(['-ss', str(FRAME_AT), '-i', os.path.join(SEG_DIR, seg), '-frames:v', '1', *vf,
                  '-f', 'image2pipe', '-c:v', 'png', '-'])
    return Image.open(io.BytesIO(png)).convert('RGB')


def portrait(im):
    """Same framing as the published stills: drop the old OSD band, turn clockwise."""
    w, h = im.size
    c = round(h * 52 / 720)
    return im.crop((0, c, w, h - c)).transpose(Image.Transpose.ROTATE_270)


def make_still(seg, path):
    im = portrait(grab(seg))
    buf = io.BytesIO()
    im.save(buf, 'WEBP', quality=74, method=6)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + '.tmp', 'wb') as f:
        f.write(buf.getvalue())
    os.replace(path + '.tmp', path)
    return buf.getvalue(), im


def make_loop(seg, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp.mp4'
    ffmpeg(['-y', '-ss', str(FRAME_AT), '-t', '3', '-i', os.path.join(SEG_DIR, seg),
            '-vf', 'crop=iw:ih*620/720:0:ih*52/720,transpose=1,scale=432:-2,fps=15,'
                   'split[a][b];[b]reverse[r];[a][r]concat=n=2:v=1:a=0',
            '-an', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '30', '-pix_fmt', 'yuv420p',
            '-movflags', '+faststart', tmp], timeout=120)
    os.replace(tmp, path)


def sigmoid(x):
    return 1 / (1 + math.exp(-x))


def softmax(z):
    e = np.exp(z - z.max())
    return e / e.sum()


class Worker:
    def __init__(self):
        self.feat = Feat(os.path.join(HERE, 'feat.onnx'))
        self.st = rjson(os.path.join(DATA, 'state.json'), {})
        self.poses = rjson(os.path.join(PUB, 'poses.json'), [])
        self.now = rjson(os.path.join(PUB, 'now.json'), {})
        self.days = {}
        self.dirty = False

    # ---------- persistence ----------
    def day(self, key):
        if key not in self.days:
            self.days[key] = rjson(os.path.join(PUB, 'days', key + '.json'), {'date': key, 'm': '-' * 1440})
        return self.days[key]

    def mark(self, t, ch):
        d = self.day(t.strftime('%Y-%m-%d'))
        i = t.hour * 60 + t.minute
        d['m'] = d['m'][:i] + ch + d['m'][i + 1:]

    def save(self):
        for k, d in self.days.items():
            wjson(os.path.join(PUB, 'days', k + '.json'), d)
        self.days = {k: v for k, v in self.days.items() if k >= (dt.date.today() - dt.timedelta(days=2)).isoformat()}
        wjson(os.path.join(PUB, 'poses.json'), self.poses)
        wjson(os.path.join(PUB, 'now.json'), self.now)
        wjson(os.path.join(DATA, 'state.json'), self.st)

    def pose_by_id(self, pid):
        for p in reversed(self.poses):
            if p['id'] == pid:
                return p
        return None

    # ---------- per minute ----------
    def step(self, seg):
        t = minute_of(seg)
        im = grab(seg, '640:360')
        f = self.feat(im)
        fn = f / (np.linalg.norm(f) + 1e-9)
        p_in = sigmoid(float(f @ W_IN + B_IN))
        raw = 1 if p_in > 0.5 else 0
        st = self.st
        prev_raw = st.get('raw')
        state = st.get('state')  # smoothed: 1 in bed, 0 out
        if state is None:
            state = raw
            st['since'] = iso(t)
        elif raw != state and prev_raw == raw:
            state = raw  # two minutes in a row: flip, starting at the previous minute
            flip_t = dt.datetime.fromisoformat(st['prev_t'])
            st['since'] = iso(flip_t)
            self.mark(flip_t, str(raw))
            if raw == 0:
                self.end_pose()
                self.empty_still(seg, t)
            else:
                pend = st.get('prev')
                self.start_pose(st['prev_seg'], flip_t, np.array(pend, np.float32) if pend else fn)
        st['raw'] = raw
        st['state'] = state
        st['prev_t'] = iso(t)
        st['prev_seg'] = seg
        st['prev'] = fn.round(5).tolist()
        self.mark(t, str(state))
        if state == 1 and raw == 1:
            self.track(seg, t, fn, f)
        elif state == 0 and (not st.get('empty_at') or
                             t - dt.datetime.fromisoformat(st['empty_at']) >= dt.timedelta(hours=1)):
            self.empty_still(seg, t)
        self.now.update({'updated': iso(t), 'state': 'in' if state else 'out', 'since': st['since']})
        self.now['pose'] = st.get('cur', {}).get('id') if state == 1 else None
        st['last_seg'] = seg
        self.dirty = True

    def start_pose(self, seg, t, ref):
        self.st['cur'] = {'start': iso(t), 'ref': ref.round(5).tolist(), 'frames': [[iso(t), seg]],
                          'pend': None, 'id': None, 'probs': []}

    def end_pose(self):
        cur = self.st.pop('cur', None)
        if cur and cur.get('id'):
            p = self.pose_by_id(cur['id'])
            if p:
                p['live'] = False
                self.now['last'] = p['id']

    def track(self, seg, t, fn, f):
        cur = self.st.get('cur')
        if not cur:
            self.start_pose(seg, t, fn)
            cur = self.st['cur']
        ref = np.array(cur['ref'], np.float32)
        sim = float(fn @ ref)
        if sim >= SIM_NEW:
            if cur['pend']:
                cur['frames'].append(cur['pend'][:2])
                cur['pend'] = None
            cur['frames'].append([iso(t), seg])
            r = 0.9 * ref + 0.1 * fn
            cur['ref'] = (r / np.linalg.norm(r)).round(5).tolist()
        elif not cur['pend']:
            cur['pend'] = [iso(t), seg, fn.round(5).tolist()]
            return
        else:
            pt, pseg, pf = cur['pend']
            self.end_pose()
            r = np.array(pf, np.float32) + fn
            self.start_pose(pseg, dt.datetime.fromisoformat(pt), r / np.linalg.norm(r))
            cur = self.st['cur']
            cur['frames'].append([iso(t), seg])
        # pose group per minute, averaged at publish time for the name
        if len(cur['probs']) < 10:
            cur['probs'].append(softmax(W_P @ f + B_P).round(4).tolist())
        n = len(cur['frames'])
        if cur['id']:
            p = self.pose_by_id(cur['id'])
            if p:
                p['end'] = iso(t + dt.timedelta(minutes=1))
                p['mins'] = n
        elif n >= MIN_POSE:
            self.publish(cur, t)

    def publish(self, cur, t):
        start = dt.datetime.fromisoformat(cur['start'])
        pid = start.strftime('%Y%m%d-%H%M')
        while self.pose_by_id(pid):
            pid += 'b'
        seg = cur['frames'][2][1]  # settled frame, two minutes in
        still = os.path.join(PUB, 'media', 's', pid + '.webp')
        webp, im = make_still(seg, still)
        make_loop(seg, os.path.join(PUB, 'media', 'v', pid + '.mp4'))
        night = saturation(im) < NIGHT_SAT
        probs = np.mean(np.array(cur['probs'] or [[1 / len(GROUPS)] * len(GROUPS)]), axis=0)
        g = int(probs.argmax())
        since = (start - dt.timedelta(days=60)).isoformat()
        used = [p['name'] for p in self.poses if p['start'] >= since]
        name, src, group = names.pick(GROUPS[g], float(probs[g]), MIN_CONF, night, start, used, webp, log)
        p = {'id': pid, 'start': iso(start), 'end': iso(t + dt.timedelta(minutes=1)), 'mins': len(cur['frames']),
             'name': name, 'group': group, 'night': int(night), 'img': f's/{pid}.webp', 'loop': f'v/{pid}.mp4',
             'live': True, 'namer': src, 'seg': seg}
        self.poses.append(p)
        cur['id'] = pid
        self.now['pose'] = pid
        log('pose', pid, repr(name), src, GROUPS[g], round(float(probs[g]), 2), 'night' if night else 'day')

    def empty_still(self, seg, t):
        name = t.strftime('%Y%m%d-%H%M')
        make_still(seg, os.path.join(PUB, 'media', 'e', name + '.webp'))
        self.now['empty'] = f'e/{name}.webp'
        self.st['empty_at'] = iso(t)

    # ---------- QoreWitness seals ----------
    def seals(self, budget=20):
        """Attach an evidence ZIP to poses whose camera minute QoreWitness has sealed."""
        done = 0
        for p in reversed(self.poses):
            if 'proof' in p or p.get('namer') == 'hand' or done >= budget:
                continue
            start = dt.datetime.fromisoformat(p['start'])
            if dt.datetime.now(TZ) - start > dt.timedelta(days=5) and not p.get('seg'):
                p['proof'] = None
                continue
            seg = p.get('seg') or seal.match_segment(os.path.join(PUB, 'media', p['img']), start, SEG_DIR,
                                                      grab, portrait, minute_of)
            if not seg:
                p['proof'] = None
                log('seal', p['id'], 'no matching clip')
                continue
            p['seg'] = seg
            try:
                state, proof = seal.build(p, seg, SEG_DIR, PUB, TZ)
            except Exception as e:
                log('seal', p['id'], type(e).__name__, str(e)[:200])
                continue
            if state == 'ok':
                p['proof'] = proof
                log('seal', p['id'], 'sealed in block', proof['block'])
            elif state == 'gone':
                p['proof'] = None
                log('seal', p['id'], proof)
            done += 1
            self.dirty = True
        seal.prune_local(PUB, self.st.get('last_sync_ok', 0))

    # ---------- loop ----------
    def pending(self):
        segs = sorted(n for n in os.listdir(SEG_DIR) if SEG_RE.match(n))[:-1]  # newest one is still being written
        last = self.st.get('last_seg')
        if last:
            segs = [s for s in segs if s > last]
        return segs[-CATCHUP:]

    def sync(self):
        if not SYNC or not self.dirty:
            return
        cmd = ['rsync', '-rt', '--timeout=60', '--chmod=Du=rwx,Dgo=rx,Fu=rw,Fgo=r', '--exclude=*.tmp*',
               '-e', f'ssh -i {SYNC_KEY} -o UserKnownHostsFile={SYNC_KNOWN} -o StrictHostKeyChecking=yes '
                     f'-o BatchMode=yes -o ConnectTimeout=20',
               PUB + '/', f'{SYNC}:/']
        r = subprocess.run(cmd, capture_output=True, timeout=600)
        if r.returncode:
            log('sync failed', r.returncode, r.stderr.decode(errors='replace')[-300:])
        else:
            self.dirty = False
            self.st['last_sync_ok'] = time.time()

    def run(self):
        log('loafing worker up, data', DATA, 'sync', SYNC or 'off', 'namer',
            'vision' if os.environ.get('ANTHROPIC_API_KEY') else 'local')
        while running:
            t0 = time.time()
            todo = self.pending()
            for i, seg in enumerate(todo):
                if not running:
                    break
                try:
                    self.step(seg)
                except Exception as e:
                    log('skip', seg, type(e).__name__, str(e)[:200])
                    self.st['last_seg'] = seg
                if i % 30 == 29:
                    self.save()
                    self.sync()
            try:
                self.seals()
            except Exception as e:
                log('seals', type(e).__name__, str(e)[:200])
            if todo or self.dirty:
                self.save()
                self.sync()
            time.sleep(max(5, 60 - (time.time() - t0)))


if __name__ == '__main__':
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    Worker().run()
