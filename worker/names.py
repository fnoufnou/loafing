"""Pose names for Loafing.

Two namers:
- vision: asks Claude to name the still (only when ANTHROPIC_API_KEY is set).
- local: builds "The {Adjective} {Noun}" from the pose group, time of day and night vision.
The local namer is always the fallback.
"""
import base64, json, os, random, re, urllib.request

GROUP_NOUNS = {
    'curl': ['Croissant', 'Cinnamon Roll', 'Crescent', 'Pretzel', 'Swirl', 'Bagel', 'Doughnut',
             'Pinwheel', 'Comma', 'Cashew', 'Danish', 'Snail', 'Bun', 'Seashell'],
    'upright': ['Loaf', 'Brioche', 'Sourdough', 'Muffin', 'Bread Roll', 'Teapot', 'Dumpling', 'Potato',
                'Tea Cosy', 'Marshmallow', 'Biscuit', 'Side-Eye', 'Lookout', 'Inspector', 'Supervisor',
                'Sentry', 'Snack Detector', 'Bed Guard', 'Periscope', 'Critic'],
    'stretched': ['Puddle', 'Noodle', 'Baguette', 'Dough', 'Ragdoll', 'Rug', 'Flatbread', 'Spaghetti',
                  'Draft Excluder', 'Pool Noodle', 'Melt', 'Upside-Down Cake', 'Flipped Pancake',
                  'Starfish', 'Turtle', 'Overturned Canoe'],
    'neutral': ['Nap', 'Snooze', 'Bundle', 'Blanket Burrito', 'Fluffball', 'Daydream', 'Doze', 'Floof',
                'Snoozer', 'Pillow', 'Nap Attempt', 'Power Nap'],
}
NIGHT_EXTRA = {'upright': ['Night Watch', 'Stargazer']}
ADJ = {
    'night': ['Midnight', 'Moonlit', 'Starlit', 'Night-Shift', 'Nocturnal', 'Dreaming'],
    'morning': ['Breakfast', 'Sunrise', 'Morning', 'Early-Bird', 'Dawn'],
    'afternoon': ['Afternoon', 'Golden', 'Siesta', 'Lazy', 'Sunlit'],
    'evening': ['Evening', 'Sunset', 'Twilight', 'After-Dinner'],
    'generic': ['Sleepy', 'Cozy', 'Orange', 'Fluffy', 'Toasty', 'Velvet', 'Buttered', 'Snoozy', 'Tiny',
                'Grand', 'Quiet'],
}
CURATED = {
    'curl': ['The Cinnamon Swirl Supreme', 'The Croissant in Progress', 'The Tightly Wound Bun',
             'The Do Not Disturb Doughnut', 'The Pastry Case', 'The Little Orange Moon'],
    'upright': ['The Loaf on Patrol', 'The Bed Bouncer', 'The One Eye Open', 'The Snack Radar',
                'The Neighbourhood Watch', 'The Very Good Listener'],
    'stretched': ['The Full Length Feature', 'The Long Story Short', 'The Corgi Rug Deluxe',
                  'The Melted Butter', 'The Starfish Special', 'The Floor Model'],
    'neutral': ['The Nap in Progress', 'The Quiet Hour', 'The Blanket Situation', 'The Nap Supreme',
                'The Fluff Report', 'The Comfort Zone'],
}
NAME_RE = re.compile(r"^The( (?:[A-Z][A-Za-z'\-]*|of|in|the|a|an|on|to|at|with|for|and|is|that|you)){1,6}$")


def daypart(hour, night):
    if night or hour >= 23 or hour < 6:
        return 'night'
    return 'morning' if hour < 11 else 'afternoon' if hour < 17 else 'evening'


def local_name(group, night, hour, used, rng=random):
    """group: curl/upright/stretched, or neutral when the classifier is unsure."""
    used = {u.lower() for u in used}
    part = daypart(hour, night)
    if rng.random() < 0.2:
        free = [c for c in CURATED[group] if c.lower() not in used]
        if free:
            return rng.choice(free)
    nouns = GROUP_NOUNS[group] + (NIGHT_EXTRA.get(group, []) if night else [])
    for _ in range(200):
        adj = rng.choice(ADJ[part] if rng.random() < 0.6 else ADJ['generic'])
        noun = rng.choice(nouns)
        if adj.split('-')[0].lower() in noun.lower():
            continue
        name = f'The {adj} {noun}'
        if name.lower() not in used:
            return name
    return f'The {rng.choice(ADJ["generic"])} {rng.choice(nouns)} {rng.randint(2, 99)}'


PROMPT = (
    "You name photos of a corgi resting in her dog bed, for a calm and cute website called Loafing. "
    "Look at the photo and give this pose one short, funny, kind name that matches what you see: "
    "for example curled up tight, a compact loaf, stretched out flat, belly up, head up and watching, "
    "half off the bed, buried in the blanket. The photo is turned upright, so the camera looks down on the bed. "
    "Black and white means night vision. "
    "Style: start with 'The', 2 to 5 more words, Title Case, bread and pastry puns welcome, gentle humour. "
    "Examples: The Midnight Croissant, The Loaf That Is Watching You, The Flipped Pancake, "
    "The Snack Detector, The Moonlit Puddle, The Total Ragdoll. "
    "Never use a dog name or mention people. "
    'Reply with JSON only: {"name": "...", "pose": "curl|upright|stretched|other"}'
)


def vision_name(webp_bytes, when_text, used, key, model, timeout=25):
    body = {
        'model': model, 'max_tokens': 100,
        'system': PROMPT,
        'messages': [{'role': 'user', 'content': [
            {'type': 'image', 'source': {'type': 'base64', 'media_type': 'image/webp',
                                         'data': base64.b64encode(webp_bytes).decode()}},
            {'type': 'text', 'text': f'Taken: {when_text}. Do not reuse any of these names: '
                                     + '; '.join(list(used)[-80:])},
        ]}],
    }
    req = urllib.request.Request('https://api.anthropic.com/v1/messages', data=json.dumps(body).encode(),
                                 headers={'x-api-key': key, 'anthropic-version': '2023-06-01',
                                          'content-type': 'application/json'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        out = json.load(r)
    text = ''.join(b.get('text', '') for b in out.get('content', []) if b.get('type') == 'text')
    m = re.search(r'\{.*\}', text, re.S)
    data = json.loads(m.group(0)) if m else {}
    name = ' '.join(str(data.get('name', '')).split())
    lowered = {u.lower() for u in used}
    if len(name) > 34 or not NAME_RE.match(name) or name.lower() in lowered:
        return None, None
    pose = data.get('pose') if data.get('pose') in ('curl', 'upright', 'stretched', 'other') else None
    return name, pose


def pick(group, conf, min_conf, night, local_dt, used, webp_bytes, log=print):
    """Returns (name, source, group_used)."""
    key = os.environ.get('ANTHROPIC_API_KEY', '').strip()
    if key and webp_bytes:
        try:
            when = local_dt.strftime('%A ') + daypart(local_dt.hour, night)
            name, pose = vision_name(webp_bytes, when, used, key,
                                     os.environ.get('LOAFING_NAMER_MODEL', 'claude-haiku-5-5'))
            if name:
                return name, 'vision', pose or group
        except Exception as e:  # network, quota, bad reply: fall back
            log(f'vision namer failed: {type(e).__name__}: {e}')
    g = group if conf >= min_conf else 'neutral'
    return local_name(g, night, local_dt.hour, used), 'local', g
