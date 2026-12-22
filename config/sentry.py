"""Sentry'ga ketadigan matnlardan shaxsiy ma'lumotni yashirish."""

import re

PHONE = re.compile(r'\+?998[\s()-]*\d{2}[\s()-]*\d{3}[\s-]*\d{2}[\s-]*\d{2}')
# Buyurtma, obuna va yordam havolalaridagi maxfiy kalit (UUID)
TOKEN = re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}', re.I)


def _clean(value):
    if isinstance(value, str):
        return TOKEN.sub('[kalit]', PHONE.sub('[telefon]', value))
    if isinstance(value, dict):
        return {k: _clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean(v) for v in value]
    return value


def scrub(event, hint=None):
    return _clean(event)
