"""Scorer-side raw floating fragments; covered by the judgelib fingerprint."""
import re


def tt_floating_idle(value):
    if not isinstance(value, dict) or 'floating_digits' not in value:
        return value
    digits = value['floating_digits']
    unjudgeable = {'__state__': 'UNJUDGEABLE'}
    if not isinstance(digits, list) or len(digits) != 3:
        return unjudgeable
    if any(not isinstance(d, dict) or not isinstance(d.get('text'), str)
           or not isinstance(d.get('box'), list) or len(d['box']) != 4
           or any(not isinstance(n, (int, float)) or isinstance(n, bool) for n in d['box'])
           for d in digits):
        return unjudgeable
    ordered = sorted(digits, key=lambda d: d['box'][0])
    if ordered[1]['text'] != ':' or any(not re.fullmatch(r'\d{1,3}|:', d['text']) for d in ordered):
        return unjudgeable
    raw = ''.join(d['text'] for d in ordered)
    return raw if re.fullmatch(r'\d{1,3}:\d{2}', raw) else unjudgeable
