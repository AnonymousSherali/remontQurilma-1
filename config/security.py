"""Umumiy xavfsizlik: mijoz IP'si, parol terib topishdan himoya, Content-Security-Policy.

Kirishdan himoya (master va admin kirish sahifalari uchun bitta joyda — autentifikatsiya backendi):
- bitta login + bitta IP: 5 ta xato urinishdan keyin 15 daqiqa kutish;
- bitta login (har xil IP'lardan): soatiga 50 ta;
- bitta IP (har xil loginlar): soatiga 100 ta — mobil operatorlar bitta IP'ni ko'p mijozga beradi,
  shuning uchun chegara yuqori.
Faqat xato urinishlar hisoblanadi. Hisob keshda (Redis) — gunicorn worker'lari uchun umumiy.
"""

import hashlib

from django import forms
from django.contrib.auth.backends import ModelBackend
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.utils.translation import gettext as _
from unfold.forms import AuthenticationForm as UnfoldAuthenticationForm


def client_ip(request):
    """Nginx/Caddy orqasida X-Real-IP'ni ishonchli proksi qo'yadi. X-Forwarded-For ishlatilmaydi:
    uni mijoz soxtalashtira oladi."""
    return request.META.get('HTTP_X_REAL_IP') or request.META.get('REMOTE_ADDR') or ''


def hit(key, timeout):
    """Atomik hisoblagich: parallel so'rovlar chegaradan o'tib ketmasin. Qaytaradi: joriy son."""
    cache.add(key, 0, timeout=timeout)
    try:
        return cache.incr(key)
    except ValueError:            # add va incr orasida muddati tugadi
        cache.set(key, 1, timeout=timeout)
        return 1


# ---------- Kirish ----------

def _login_limits(request, username):
    ip = client_ip(request)
    name = hashlib.sha256(str(username).strip().lower().encode()).hexdigest()[:32]
    return (
        (f'login:pair:{name}:{ip}', 5, 15 * 60),
        (f'login:user:{name}', 50, 60 * 60),
        (f'login:ip:{ip}', 100, 60 * 60),
    )


def login_locked(request, username):
    return any((cache.get(key) or 0) >= limit for key, limit, _timeout in _login_limits(request, username))


class ThrottledModelBackend(ModelBackend):
    def authenticate(self, request, username=None, password=None, **kwargs):
        if username is None or password is None:
            return super().authenticate(request, username=username, password=password, **kwargs)
        if request is not None and login_locked(request, username):
            raise PermissionDenied   # parol tekshirilmaydi ham
        user = super().authenticate(request, username=username, password=password, **kwargs)
        if request is not None:
            limits = _login_limits(request, username)
            if user is None:
                for key, _limit, timeout in limits:
                    hit(key, timeout)
            else:
                cache.delete(limits[0][0])
        return user


class ThrottleMessageMixin:
    """Kirish formasi: bloklangan bo'lsa «parol noto'g'ri» emas, haqiqiy sabab ko'rsatiladi."""

    def get_invalid_login_error(self):
        if self.request is not None and login_locked(self.request, self.cleaned_data.get('username', '')):
            return forms.ValidationError(
                _("Juda ko'p xato urinish. 15 daqiqadan keyin qayta urinib ko'ring yoki parolni tiklang."),
                code='locked')
        return super().get_invalid_login_error()


class AdminLoginForm(ThrottleMessageMixin, UnfoldAuthenticationForm):
    pass


# ---------- Sarlavhalar ----------

YANDEX = 'https://api-maps.yandex.ru https://*.api-maps.yandex.ru https://yastatic.net'
YANDEX_DATA = 'https://*.maps.yandex.net https://yandex.ru https://*.yandex.ru'

BASE = {
    'default-src': "'self'",
    'script-src': "'self'",
    'style-src': "'self' 'unsafe-inline'",     # shablonlarda style="" bor; skript emas — xavfi past
    'img-src': "'self' data: blob:",
    'font-src': "'self' data:",
    'connect-src': "'self'",
    'frame-src': 'https://www.youtube-nocookie.com',   # darslar videosi
    'worker-src': "'self'",
    'manifest-src': "'self'",
    'object-src': "'none'",
    'base-uri': "'self'",
    'frame-ancestors': "'none'",
}
# Yandex xarita bor sahifalar (rasmiy hujjat: yandex.ru/maps-api → CSP): 'unsafe-eval' faqat shu yerda
MAPS = {
    **BASE,
    'script-src': f"'self' {YANDEX} {YANDEX_DATA} 'unsafe-eval'",
    'style-src': f"'self' 'unsafe-inline' blob: {YANDEX}",
    'img-src': f"'self' data: blob: {YANDEX} {YANDEX_DATA}",
    'font-src': f"'self' data: {YANDEX}",
    'connect-src': f"'self' {YANDEX} {YANDEX_DATA}",
    'worker-src': f"'self' data: blob: {YANDEX}",
    'frame-src': f'https://www.youtube-nocookie.com {YANDEX}',
}
# Admin (django-unfold, Alpine.js) inline skript va eval ishlatadi — kirish faqat xodimlarga
ADMIN = {**BASE, 'script-src': "'self' 'unsafe-inline' 'unsafe-eval'"}

PERMISSIONS_POLICY = 'geolocation=(self), camera=(), microphone=(), payment=(), usb=()'


def _join(policy):
    return '; '.join(f'{name} {value}' for name, value in policy.items())


class SecurityHeadersMiddleware:
    """CSP: saytga begona skript kiritilsa ham (XSS) brauzer uni bajarmaydi."""

    policies = {'base': _join(BASE), 'maps': _join(MAPS), 'admin': _join(ADMIN)}

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response.headers.setdefault('Permissions-Policy', PERMISSIONS_POLICY)
        if 'html' in response.get('Content-Type', '') and 'Content-Security-Policy' not in response:
            if request.path.startswith('/admin/'):
                kind = 'admin'
            elif not response.streaming and b'data-map' in response.content:
                kind = 'maps'
            else:
                kind = 'base'
            response['Content-Security-Policy'] = self.policies[kind]
        return response
