"""QoreWitness seals for Loafing poses.

For each pose, find the camera minute its still came from, wait until QoreWitness has sealed
that minute, check the clip against the receipt, and pack both into an evidence ZIP that the
QoreWitness verifier page accepts (clips/ + receipts/ + READ-ME-FIRST.txt).
"""
import datetime as dt, glob, hashlib, io, json, os, re, zipfile
import numpy as np
from PIL import Image

RECEIPTS = os.environ.get('LOAFING_RECEIPTS', '/camera/receipts')
WAIT_HOURS = 6          # give up when no receipt shows up within this time
README = """Loafing: one sealed minute
==========================

This ZIP holds the camera minute that the Loafing pose "{name}" ({when}) comes from.

  clips/{clip}    one minute of original video from the corgi bed camera
  receipts/{receipt}    the receipt QoreWitness wrote when it sealed that minute

How to check it
---------------
1. Open https://qorewitness.fnoufnou.com/verifier.html in any browser. No account needed.
2. Drop this whole ZIP on the page.
   A green "Original" means the clip is exactly what the camera recorded, and that its
   fingerprint was on the QoreChain test network at the time shown.

The still and the 3-second loop on Loafing are cropped, turned and re-encoded copies of this
clip, so only the clip itself can be checked. QoreChain's test network can be reset.

Footage: CC0. https://loafing.fnoufnou.com/#p{id}
"""


def seg_time(name):
    m = re.match(r'^seg_(\d{8}T\d{6})Z\.mp4$', name)
    return dt.datetime.strptime(m.group(1), '%Y%m%dT%H%M%S').replace(tzinfo=dt.timezone.utc)


def find_receipt(seg):
    """The receipt whose segment list holds this file, or (None, None)."""
    t = int(seg_time(seg).timestamp())
    w = t - t % 600
    for ws in (w, w - 600, w + 600):
        p = os.path.join(RECEIPTS, f'camera-1-{ws}.json')
        if not os.path.exists(p):
            continue
        with open(p) as f:
            r = json.load(f)
        for s in r.get('segments', []):
            if s.get('file') == seg:
                return p, r
    return None, None


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def small(im):
    return np.asarray(im.convert('L').resize((48, 100), Image.BILINEAR), np.float32)


def match_segment(still_path, start, seg_dir, grab, portrait, minute_of):
    """For poses made before segments were recorded on them: the segment whose frame matches the still."""
    try:
        ref = small(Image.open(still_path))
    except OSError:
        return None
    best, best_err = None, 1e9
    for k in range(0, 6):
        tgt = start + dt.timedelta(minutes=k)
        utc = tgt.astimezone(dt.timezone.utc)
        pat = utc.strftime('seg_%Y%m%dT%H%M') + '*Z.mp4'
        prev = (utc - dt.timedelta(minutes=1)).strftime('seg_%Y%m%dT%H%M') + '*Z.mp4'
        for path in glob.glob(os.path.join(seg_dir, pat)) + glob.glob(os.path.join(seg_dir, prev)):
            name = os.path.basename(path)
            if minute_of(name) != tgt:
                continue
            try:
                err = float(np.mean((small(portrait(grab(name))) - ref) ** 2))
            except Exception:
                continue
            if err < best_err:
                best, best_err = name, err
    return best if best_err < 60 else None


def build(pose, seg, seg_dir, pub, tz):
    """Returns ('ok', proof) | ('wait', None) | ('gone', reason)."""
    clip = os.path.join(seg_dir, seg)
    if not os.path.exists(clip):
        return 'gone', 'clip no longer on the camera box'
    rpath, rec = find_receipt(seg)
    if not rec:
        age = dt.datetime.now(dt.timezone.utc) - seg_time(seg)
        return ('gone', 'no receipt') if age > dt.timedelta(hours=WAIT_HOURS) else ('wait', None)
    entry = next(s for s in rec['segments'] if s['file'] == seg)
    digest = sha256_file(clip)
    if '0x' + digest != entry.get('sha256', '').lower():
        return 'gone', 'clip does not match its receipt'
    rname = os.path.basename(rpath)
    when = dt.datetime.fromisoformat(pose['start']).strftime('%A %-d %B %Y, %H:%M')
    out = os.path.join(pub, 'media', 'c', pose['id'] + '.zip')
    os.makedirs(os.path.dirname(out), exist_ok=True)
    tmp = out + '.tmp'
    with zipfile.ZipFile(tmp, 'w') as z:
        z.writestr('READ-ME-FIRST.txt', README.format(name=pose['name'], when=when, clip=seg, receipt=rname,
                                                      id=pose['id']), compress_type=zipfile.ZIP_DEFLATED)
        z.write(clip, 'clips/' + seg, compress_type=zipfile.ZIP_STORED)
        z.write(rpath, 'receipts/' + rname, compress_type=zipfile.ZIP_DEFLATED)
    os.replace(tmp, out)
    chain = rec.get('chain', {})
    return 'ok', {
        'zip': f"c/{pose['id']}.zip", 'bytes': os.path.getsize(out), 'sha256': digest,
        'recorded': seg_time(seg).astimezone(tz).isoformat(timespec='seconds'),
        'block': str(chain.get('blockNumber', '')), 'tx': chain.get('txHash', ''),
        'chain': chain.get('evmChainId', ''),
    }


def prune_local(pub, last_sync_ok, keep_days=3):
    """The server keeps the ZIPs for a year; the camera box keeps only recent ones it has already sent."""
    cut = min(last_sync_ok, (dt.datetime.now() - dt.timedelta(days=keep_days)).timestamp())
    for p in glob.glob(os.path.join(pub, 'media', 'c', '*.zip')):
        if os.path.getmtime(p) < cut:
            os.remove(p)
