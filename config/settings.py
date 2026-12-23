"""
Django settings for TechService project.
"""

from pathlib import Path
import os
from urllib.parse import unquote, urlparse

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent


def load_dotenv(path):
    """.env faylini o'qib, muhit o'zgaruvchilariga yozadi.

    Tashqi kutubxonaga bog'liq emas. Allaqachon mavjud muhit o'zgaruvchilari
    ustidan yozilmaydi — serverdagi haqiqiy sozlama har doim ustun turadi.
    """
    if not path.exists():
        return
    for raw_line in path.read_text(encoding='utf-8').splitlines():
        line = raw_line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, _, value = line.partition('=')
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


load_dotenv(BASE_DIR / '.env')

# --- Security ---
# Production uchun: .env faylga ko'chiring yoki muhit o'zgaruvchisi qiling
SECRET_KEY = os.environ.get(
    'DJANGO_SECRET_KEY',
    'django-insecure-w@shm@ch1ne-rep@1r-serv1ce-k3y-ch@nge-1n-pr0duct10n'
)

# DJANGO_DEBUG ko'rsatilmasa: haqiqiy kalit berilgan (server) — False, kalitsiz (dasturchi kompyuteri) — True.
# Shunda serverda DJANGO_DEBUG ni unutish debug sahifalari, demo to'lov va OTP kodini ochib qo'ymaydi.
DEBUG = os.environ.get('DJANGO_DEBUG', 'True' if 'DJANGO_SECRET_KEY' not in os.environ else 'False') == 'True'

if not DEBUG and SECRET_KEY.startswith('django-insecure-'):
    # Standart kalit bilan production'da ishga tushirish — sessiya va parollarni tiklash
    # havolalarini soxtalashtirishga yo'l ochadi.
    raise ImproperlyConfigured("DJANGO_SECRET_KEY o'rnatilmagan. Yarating: "
                               "python -c \"import secrets; print(secrets.token_urlsafe(50))\"")

_allowed = os.environ.get('DJANGO_ALLOWED_HOSTS', '')
ALLOWED_HOSTS = [h.strip() for h in _allowed.split(',') if h.strip()] or (['*'] if DEBUG else [])
if '*' not in ALLOWED_HOSTS:
    # Serverning o'zidan tekshiruv (Docker HEALTHCHECK, deploy.sh: curl 127.0.0.1:8000/healthz/)
    ALLOWED_HOSTS += ['127.0.0.1', 'localhost']

# --- Applications ---
INSTALLED_APPS = [
    'unfold',  # zamonaviy admin dizayni — django.contrib.admin dan oldin turishi shart
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.humanize',  # narxlarni ajratuvchi bilan chiqarish uchun
    'django.contrib.sitemaps',  # /sitemap.xml
    'repair_service',
    'masters',
    'otp',
    'payments',
    'telegram_bot',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',  # /static/ — nginx bo'lmasa ham (Docker)
    'config.security.SecurityHeadersMiddleware',   # CSP va Permissions-Policy
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.locale.LocaleMiddleware',  # til: /ru/ prefiksi yoki tanlangan til
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'repair_service.analytics.AnalyticsMiddleware',  # manba va tashriflar (o'z bazamizda, DNT hurmat qilinadi)
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'repair_service.context_processors.site',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'

# --- Database ---
# DATABASE_URL bo'lmasa — SQLite (lokal ishlash). Production: PostgreSQL
#   DATABASE_URL=postgres://techservice:parol@127.0.0.1:5432/techservice
def database_from_url(url):
    parsed = urlparse(url)
    if parsed.scheme in ('postgres', 'postgresql'):
        return {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': unquote(parsed.path.lstrip('/')),
            'USER': unquote(parsed.username or ''),
            'PASSWORD': unquote(parsed.password or ''),
            'HOST': parsed.hostname or '',
            'PORT': str(parsed.port or ''),
            'CONN_MAX_AGE': int(os.environ.get('DATABASE_CONN_MAX_AGE') or 60),
            'CONN_HEALTH_CHECKS': True,
        }
    if parsed.scheme == 'sqlite':
        return {'ENGINE': 'django.db.backends.sqlite3', 'NAME': unquote(parsed.path) or BASE_DIR / 'db.sqlite3'}
    raise ImproperlyConfigured(f"DATABASE_URL: qo'llab-quvvatlanmaydigan sxema «{parsed.scheme}»")


_database_url = os.environ.get('DATABASE_URL', '')
DATABASES = {
    'default': database_from_url(_database_url) if _database_url else {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
    }
}

# --- Kesh ---
# Kesh spam/SMS cheklovlari, Eskiz tokeni va Telegram rasm navbati uchun ishlatiladi.
# LocMem har bir gunicorn worker'da alohida — production'da REDIS_URL yoki
# DJANGO_CACHE=db (python manage.py createcachetable) ishlating.
_redis_url = os.environ.get('REDIS_URL', '')
if _redis_url:
    CACHES = {'default': {'BACKEND': 'django.core.cache.backends.redis.RedisCache', 'LOCATION': _redis_url,
                          'KEY_PREFIX': 'techservice'}}
elif os.environ.get('DJANGO_CACHE') == 'db':
    CACHES = {'default': {'BACKEND': 'django.core.cache.backends.db.DatabaseCache', 'LOCATION': 'django_cache'}}
else:
    CACHES = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}

# Parol terib topishdan himoya (master va admin kirishi)
AUTHENTICATION_BACKENDS = ['config.security.ThrottledModelBackend']

# --- Password validation ---
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

# --- Internationalization ---
LANGUAGE_CODE = 'uz'
LANGUAGES = [
    ('uz', "O'zbekcha"),
    ('ru', 'Русский'),
]
LOCALE_PATHS = [BASE_DIR / 'locale']
TIME_ZONE = 'Asia/Tashkent'
USE_I18N = True
USE_TZ = True

# --- Static & Media files ---
STATIC_URL = '/static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_ROOT = BASE_DIR / 'staticfiles'
# Siqilgan va nomi xeshlangan statik fayllar (config/storage.py)
STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'config.storage.StaticStorage'},
}

MEDIA_URL = '/media/'
MEDIA_ROOT = Path(os.environ.get('DJANGO_MEDIA_ROOT') or BASE_DIR / 'media')  # bo'sh qiymat — standart
STATIC_ROOT = Path(os.environ.get('DJANGO_STATIC_ROOT') or STATIC_ROOT)
# Maxfiy fayllar (ustalarning shaxsini tasdiqlovchi hujjatlari) — MEDIA_ROOT dan TASHQARIDA,
# veb-server ularni hech qachon to'g'ridan-to'g'ri bermaydi; faqat admin ko'rish sahifasi orqali.
PRIVATE_MEDIA_ROOT = Path(os.environ.get('DJANGO_PRIVATE_MEDIA_ROOT') or BASE_DIR / 'private_media')

# --- Default primary key ---
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# --- CSRF ---
_csrf = os.environ.get('DJANGO_CSRF_TRUSTED_ORIGINS', '')
CSRF_TRUSTED_ORIGINS = [h.strip() for h in _csrf.split(',') if h.strip()]

# --- Production xavfsizligi ---
# Faqat DEBUG=False bo'lganda yoqiladi, shunda lokal ishlash buzilmaydi.
if not DEBUG:
    SECURE_SSL_REDIRECT = os.environ.get('DJANGO_SECURE_SSL_REDIRECT', 'True') == 'True'
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = int(os.environ.get('DJANGO_HSTS_SECONDS', 31536000))  # 1 yil
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    X_FRAME_OPTIONS = 'DENY'
    # Nginx/reverse-proxy orqasida HTTPS ni to'g'ri aniqlash uchun
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    # Health-check ichki tarmoqdan HTTP orqali so'raladi — HTTPS'ga yo'naltirilmaydi
    SECURE_REDIRECT_EXEMPT = [r'^healthz/$']
    SECURE_REFERRER_POLICY = 'strict-origin-when-cross-origin'
    SESSION_COOKIE_HTTPONLY = True

# --- Loglar ---
# gunicorn/systemd jurnaliga (journalctl -u techservice) chiqadi.
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {'plain': {'format': '%(asctime)s %(levelname)s %(name)s: %(message)s'}},
    'handlers': {'console': {'class': 'logging.StreamHandler', 'formatter': 'plain'}},
    'root': {'handlers': ['console'], 'level': os.environ.get('DJANGO_LOG_LEVEL', 'INFO')},
    'loggers': {
        'django': {'handlers': ['console'], 'level': os.environ.get('DJANGO_LOG_LEVEL', 'INFO'), 'propagate': False},
        # 404 lar shovqin — faqat ogohlantirish va xatolar
        'django.request': {'handlers': ['console'], 'level': 'ERROR', 'propagate': False},
    },
}

# --- Xatolar monitoringi (ixtiyoriy): SENTRY_DSN berilsa va sentry-sdk o'rnatilgan bo'lsa ---
# IP, cookie va so'rov tanasi yuborilmaydi (send_default_pii, max_request_body_size), funksiya
# o'zgaruvchilari ham (ularda mijoz telefoni bo'lishi mumkin). Matnlardagi telefon va buyurtma
# kalitlari before_send'da yashiriladi (config/sentry.py).
SENTRY_DSN = os.environ.get('SENTRY_DSN', '')
if SENTRY_DSN:
    try:
        import sentry_sdk
    except ImportError:  # pragma: no cover — requirements-prod.txt da bor
        sentry_sdk = None
    if sentry_sdk is not None:
        from config.sentry import scrub
        sentry_sdk.init(
            dsn=SENTRY_DSN, send_default_pii=False, include_local_variables=False,
            max_request_body_size='never', before_send=scrub, before_send_transaction=scrub,
            environment=os.environ.get('SENTRY_ENVIRONMENT', 'production'),
            traces_sample_rate=float(os.environ.get('SENTRY_TRACES_SAMPLE_RATE', '0')),
        )

# --- Kirish ---
LOGIN_URL = 'masters:login'
LOGIN_REDIRECT_URL = 'masters:dashboard'
LOGOUT_REDIRECT_URL = 'repair_service:index'

# --- Sayt kontaktlari (shablonlarda {{ SITE.phone }} va h.k.) ---
# Haqiqiy ma'lumotlarni .env orqali kiriting — standart qiymatlar namunaviy!
SITE_INFO = {
    'name': os.environ.get('SITE_NAME', 'TechService'),
    'phone': os.environ.get('SITE_PHONE', '+998901234567'),
    'email': os.environ.get('SITE_EMAIL', 'info@techservice.uz'),
    'address': os.environ.get('SITE_ADDRESS', 'Toshkent shahar'),
    'telegram': os.environ.get('SITE_TELEGRAM', ''),  # masalan: techservice_uz
    'hours': os.environ.get('SITE_HOURS', "Har kuni 08:00–22:00"),
    # Yuridik ma'lumotlar — oferta va maxfiylik siyosati sahifalarida ko'rsatiladi
    'legal_name': os.environ.get('SITE_LEGAL_NAME', ''),       # masalan: «TechService» MChJ
    'legal_inn': os.environ.get('SITE_LEGAL_INN', ''),         # STIR
    'legal_address': os.environ.get('SITE_LEGAL_ADDRESS', ''),
    # Bank rekvizitlari — yuridik shaxslarga schyot (bank o'tkazmasi) uchun
    'bank_name': os.environ.get('SITE_BANK_NAME', ''),
    'bank_account': os.environ.get('SITE_BANK_ACCOUNT', ''),   # 20 xonali hisob raqami
    'bank_mfo': os.environ.get('SITE_BANK_MFO', ''),           # 5 xonali MFO
    'vat_percent': os.environ.get('SITE_VAT_PERCENT', ''),     # bo'sh — «QQSsiz»
}
# Oferta va maxfiylik siyosati matni yurist tomonidan tasdiqlanmaguncha True qoldiring —
# sahifalarda "loyiha" degan ogohlantirish chiqadi.
LEGAL_DRAFT = os.environ.get('LEGAL_DRAFT', 'True') == 'True'

# Saytning to'liq manzili — SMS'dagi havolalar uchun (https://techservice.uz)
SITE_URL = os.environ.get('SITE_URL', 'http://127.0.0.1:8000')

# --- SMS (otp/sms.py) ---
SMS_BACKEND = os.environ.get('SMS_BACKEND', 'console')  # console | eskiz
ESKIZ_EMAIL = os.environ.get('ESKIZ_EMAIL', '')
ESKIZ_PASSWORD = os.environ.get('ESKIZ_PASSWORD', '')
SMS_SENDER = os.environ.get('SMS_SENDER', '4546')

# --- To'lovlar (payments) ---
# Mijozga taklif qilinadigan tizimlar, vergul bilan: demo | payme | click
PAYMENT_PROVIDERS = os.environ.get('PAYMENT_PROVIDERS', os.environ.get('PAYMENT_PROVIDER', 'demo'))
ALLOW_DEMO_PAYMENTS = os.environ.get('ALLOW_DEMO_PAYMENTS', 'False') == 'True'
PLATFORM_FEE_PERCENT = float(os.environ.get('PLATFORM_FEE_PERCENT', 10))
AUTO_CONFIRM_HOURS = int(os.environ.get('AUTO_CONFIRM_HOURS', 72))
AUTO_RELEASE_HOURS = int(os.environ.get('AUTO_RELEASE_HOURS', 48))
PAYME_MERCHANT_ID = os.environ.get('PAYME_MERCHANT_ID', '')
PAYME_KEY = os.environ.get('PAYME_KEY', '')
PAYME_TEST = os.environ.get('PAYME_TEST', 'True') == 'True'
PAYME_ACCOUNT_KEY = os.environ.get('PAYME_ACCOUNT_KEY', 'milestone_id')
CLICK_SERVICE_ID = os.environ.get('CLICK_SERVICE_ID', '')
CLICK_MERCHANT_ID = os.environ.get('CLICK_MERCHANT_ID', '')
CLICK_SECRET_KEY = os.environ.get('CLICK_SECRET_KEY', '')
CLICK_MERCHANT_USER_ID = os.environ.get('CLICK_MERCHANT_USER_ID', '')
# Click Merchant API orqali avtomatik pul qaytarish (payment/reversal). Avval Click bilan sinab ko'ring!
CLICK_AUTO_REFUND = os.environ.get('CLICK_AUTO_REFUND', 'False') == 'True'
UZUM_SERVICE_ID = os.environ.get('UZUM_SERVICE_ID', '')
UZUM_LOGIN = os.environ.get('UZUM_LOGIN', '')
UZUM_PASSWORD = os.environ.get('UZUM_PASSWORD', '')
UZUM_ACCOUNT_KEY = os.environ.get('UZUM_ACCOUNT_KEY', 'account')

# --- Ustalar uchun tariflar (payments/tariffs.py). Narxlar namunaviy! ---
TARIFF_PRICES = {
    'top_7': int(os.environ.get('TARIFF_TOP_7_PRICE', 50000)),
    'top_30': int(os.environ.get('TARIFF_TOP_30_PRICE', 150000)),
    'pro_30': int(os.environ.get('TARIFF_PRO_30_PRICE', 200000)),
}
PRO_FEE_PERCENT = float(os.environ.get('PRO_FEE_PERCENT', 5))
# Yangi ochiq buyurtmani dastlab faqat PRO ustalar ola oladigan vaqt (daqiqa)
FEED_PRO_HEAD_START_MINUTES = int(os.environ.get('FEED_PRO_HEAD_START_MINUTES', 10))
ACTIVE_ORDERS_LIMIT = int(os.environ.get('ACTIVE_ORDERS_LIMIT', 5))
PRO_ACTIVE_ORDERS_LIMIT = int(os.environ.get('PRO_ACTIVE_ORDERS_LIMIT', 10))

# --- Kafolat ---
# Namunaviy qiymatlar: muddat va kompensatsiya chegarasini biznes egasi belgilaydi.
WARRANTY_DAYS = int(os.environ.get('WARRANTY_DAYS', 30))
# Usta shu vaqt ichida javob bermasa, mijoz murojaatni administratorga o'tkaza oladi
WARRANTY_RESPONSE_HOURS = int(os.environ.get('WARRANTY_RESPONSE_HOURS', 48))
# "Usta tuzatdi" holatida mijoz shuncha kun javob bermasa — murojaat yopiladi
WARRANTY_AUTO_CLOSE_DAYS = int(os.environ.get('WARRANTY_AUTO_CLOSE_DAYS', 7))
# Platforma to'laydigan kompensatsiyaning yuqori chegarasi (so'm)
GUARANTEE_MAX_AMOUNT = int(os.environ.get('GUARANTEE_MAX_AMOUNT', 1_000_000))

# --- Kelish vaqti va yozishma ---
VISIT_REMINDER_HOURS = int(os.environ.get('VISIT_REMINDER_HOURS', 2))
# Buyurtma tasdiqlangach yozishma yana necha kun ochiq turadi
CHAT_OPEN_DAYS = int(os.environ.get('CHAT_OPEN_DAYS', 30))
# Telegram ulanmagan tomonga yangi xabar haqida SMS — shu oraliqda bir martadan ko'p emas
CHAT_SMS_INTERVAL_MINUTES = int(os.environ.get('CHAT_SMS_INTERVAL_MINUTES', 30))

# --- Ustalarga haftalik to'lov (payments/payouts.py) ---
PAYOUT_WEEKDAY = int(os.environ.get('PAYOUT_WEEKDAY') or 0)            # 0 — dushanba … 6 — yakshanba
PAYOUT_MIN_AMOUNT = int(os.environ.get('PAYOUT_MIN_AMOUNT') or 50000)   # kichik summa keyingi haftaga o'tadi
PAYOUT_DELAY_HOURS = int(os.environ.get('PAYOUT_DELAY_HOURS') or 24)    # chiqarilgandan keyin kutish
PAYOUT_PROVIDER = os.environ.get('PAYOUT_PROVIDER') or 'manual'         # payments/payout_providers.py

# --- Yangi ustalar: birinchi tasdiqlanganda bepul TOP (kun; 0 — o'chiq) ---
NEW_MASTER_FREE_TOP_DAYS = int(os.environ.get('NEW_MASTER_FREE_TOP_DAYS') or 30)

# --- Promo-kodlar va referal (payments/promos.py). Qiymatlar namunaviy! ---
# Chegirma platforma hisobidan (usta to'liq oladi) — narxning shu foizidan oshmaydi
PROMO_MAX_SHARE_PERCENT = int(os.environ.get('PROMO_MAX_SHARE_PERCENT') or 50)
REFERRAL_DISCOUNT_PERCENT = int(os.environ.get('REFERRAL_DISCOUNT_PERCENT') or 10)     # do'stga
REFERRAL_MAX_DISCOUNT = int(os.environ.get('REFERRAL_MAX_DISCOUNT') or 50000)
REFERRAL_REWARD_PERCENT = int(os.environ.get('REFERRAL_REWARD_PERCENT') or 10)         # taklif qilganga
REFERRAL_REWARD_MAX = int(os.environ.get('REFERRAL_REWARD_MAX') or 50000)
REFERRAL_REWARD_DAYS = int(os.environ.get('REFERRAL_REWARD_DAYS') or 180)
MASTER_REFERRAL_TOP_DAYS = int(os.environ.get('MASTER_REFERRAL_TOP_DAYS') or 7)

# --- Ustalar ishonchliligi (masters/reliability.py) ---
RELIABILITY_WINDOW_DAYS = int(os.environ.get('RELIABILITY_WINDOW_DAYS') or 90)
RELIABILITY_MIN_ORDERS = int(os.environ.get('RELIABILITY_MIN_ORDERS') or 3)

# --- Ustalar hujjatlari ---
# Tasdiqlangandan shuncha kun o'tgach pasport/selfi fayllari o'chiriladi (0 — saqlanadi).
# Muddatni yurist bilan belgilang: kamroq saqlash — kamroq xavf.
ID_DOCUMENTS_KEEP_DAYS = int(os.environ.get('ID_DOCUMENTS_KEEP_DAYS') or 0)

# --- Brauzer bildirishnomalari (Web Push) ---
# Kalitlar: python manage.py webpush_keys. Bo'sh bo'lsa — push o'chiq.
WEBPUSH_PUBLIC_KEY = os.environ.get('WEBPUSH_PUBLIC_KEY', '')
WEBPUSH_PRIVATE_KEY = os.environ.get('WEBPUSH_PRIVATE_KEY', '')
WEBPUSH_SUBJECT = os.environ.get('WEBPUSH_SUBJECT', '')   # mailto:... (bo'sh — SITE_EMAIL)

# --- Marketing xabarnomalari (repair_service/marketing.py) ---
# Faqat shu soatlar oralig'ida (mahalliy vaqt) va har cron'da shuncha xabar
CAMPAIGN_HOURS = tuple(int(x) for x in (os.environ.get('CAMPAIGN_HOURS') or '9-21').split('-'))
CAMPAIGN_BATCH = int(os.environ.get('CAMPAIGN_BATCH') or 500)

# --- NPS so'rovnomasi: tasdiqlangandan necha soat keyin eslatma (faqat Telegram/push) ---
NPS_INVITE_HOURS = int(os.environ.get('NPS_INVITE_HOURS') or 24)

# --- Tahlil (repair_service/analytics.py) ---
ANALYTICS_RETENTION_DAYS = int(os.environ.get('ANALYTICS_RETENTION_DAYS') or 180)

# --- SEO ---
# Sinov serverida True qiling — robots.txt butun saytni qidiruvdan yopadi
SEO_DISALLOW_ALL = os.environ.get('SEO_DISALLOW_ALL', 'False') == 'True'

# --- Integratsiyalar (ixtiyoriy) ---
YANDEX_MAPS_API_KEY = os.environ.get('YANDEX_MAPS_API_KEY', '')
TELEGRAM_BOT_TOKEN = os.environ.get('TELEGRAM_BOT_TOKEN', '')
TELEGRAM_CHAT_ID = os.environ.get('TELEGRAM_CHAT_ID', '')
TELEGRAM_BOT_USERNAME = os.environ.get('TELEGRAM_BOT_USERNAME', '')  # @ belgisisiz, masalan techservice_uz_bot
TELEGRAM_WEBHOOK_SECRET = os.environ.get('TELEGRAM_WEBHOOK_SECRET', '')
REQUEST_RATE_LIMIT = int(os.environ.get('REQUEST_RATE_LIMIT', 5))  # 10 daqiqada bir IP'dan

# --- Yuklanadigan fayllar ---
FILE_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024
DATA_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024

# --- Admin dizayni (django-unfold) ---
from django.urls import reverse_lazy  # noqa: E402
from django.utils.text import format_lazy  # noqa: E402


def _can(perm):
    """Yon menyu bandi faqat shu huquqi bor xodimga ko'rinadi."""
    return lambda request: request.user.has_perm(perm)


UNFOLD = {
    'SITE_TITLE': 'TechService admin',
    'SITE_HEADER': 'TechService',
    'SITE_SUBHEADER': 'Boshqaruv paneli',
    'SITE_URL': '/',
    'SITE_SYMBOL': 'handyman',
    'SHOW_HISTORY': True,
    'SHOW_VIEW_ON_SITE': True,
    'LOGIN': {'form': 'config.security.AdminLoginForm'},
    'DASHBOARD_CALLBACK': 'config.dashboard.dashboard_callback',
    'COLORS': {
        'primary': {
            '50': '236 253 245', '100': '209 250 229', '200': '167 243 208', '300': '110 231 183',
            '400': '52 211 153', '500': '16 185 129', '600': '5 150 105', '700': '4 120 87',
            '800': '6 95 70', '900': '6 78 59', '950': '2 44 34',
        },
    },
    'SIDEBAR': {
        'show_search': True,
        'show_all_applications': False,
        'navigation': [
            {
                'title': 'Asosiy',
                'items': [
                    {'title': 'Boshqaruv paneli', 'icon': 'dashboard', 'link': reverse_lazy('admin:index')},
                    {'title': 'Statistika', 'permission': _can('payments.view_payment'), 'icon': 'monitoring', 'link': reverse_lazy('admin_stats')},
                    {
                        'title': 'Yordam', 'permission': _can('repair_service.view_supportthread'), 'icon': 'support_agent', 'link': reverse_lazy('admin_support'),
                        'badge': 'config.dashboard.badge_support',
                    },
                    {
                        'title': 'Nizolar', 'permission': _can('repair_service.view_servicerequest'), 'icon': 'gavel', 'link': reverse_lazy('admin_disputes'),
                        'badge': 'config.dashboard.badge_disputes',
                    },
                    {
                        'title': 'Arizalar', 'permission': _can('repair_service.view_servicerequest'), 'icon': 'assignment',
                        'link': reverse_lazy('admin:repair_service_servicerequest_changelist'),
                        'badge': 'config.dashboard.badge_new_requests',
                    },
                ],
            },
            {
                'title': 'Ustalar',
                'items': [
                    {
                        'title': 'Ustalar', 'permission': _can('masters.view_master'), 'icon': 'engineering',
                        'link': reverse_lazy('admin:masters_master_changelist'),
                        'badge': 'config.dashboard.badge_pending_masters',
                    },
                    {'title': 'Kategoriyalar', 'permission': _can('masters.view_category'), 'icon': 'category',
                     'link': reverse_lazy('admin:masters_category_changelist')},
                    {'title': 'Baholar', 'permission': _can('masters.view_review'), 'icon': 'star', 'link': reverse_lazy('admin:masters_review_changelist')},
                    {"title": "O'quv darslari", 'permission': _can('masters.view_lesson'), 'icon': 'school', 'link': reverse_lazy('admin:masters_lesson_changelist')},
                    {'title': 'Ish rasmlari', 'permission': _can('repair_service.view_orderphoto'), 'icon': 'photo_library',
                     'link': reverse_lazy('admin:repair_service_orderphoto_changelist')},
                    {'title': 'Kafolat murojaatlari', 'permission': _can('repair_service.view_warrantyclaim'), 'icon': 'verified_user',
                     'link': reverse_lazy('admin:repair_service_warrantyclaim_changelist'),
                     'badge': 'config.dashboard.badge_escalated_claims'},
                ],
            },
            {
                'title': "To'lovlar",
                'items': [
                    {'title': 'Pul qaytarishlar', 'permission': _can('payments.view_refund'), 'icon': 'currency_exchange',
                     'link': reverse_lazy('admin:payments_refund_changelist'),
                     'badge': 'config.dashboard.badge_refunds'},
                    {"title": "To'lov bosqichlari", 'permission': _can('payments.view_milestone'), 'icon': 'account_balance_wallet',
                     'link': reverse_lazy('admin:payments_milestone_changelist')},
                    {'title': "Ustalarga to'lanishi kerak", 'permission': _can('payments.view_payout'), 'icon': 'payments',
                     'link': reverse_lazy('admin:payments_payout_pending'),
                     'badge': 'config.dashboard.badge_pending_payouts'},
                    {'title': "O'tkazmalar tarixi", 'permission': _can('payments.view_payout'), 'icon': 'history',
                     'link': reverse_lazy('admin:payments_payout_changelist')},
                    {'title': 'Narx takliflari', 'permission': _can('payments.view_quote'), 'icon': 'request_quote',
                     'link': reverse_lazy('admin:payments_quote_changelist')},
                    {'title': 'A/B testlar', 'permission': _can('repair_service.view_experiment'), 'icon': 'science',
                     'link': reverse_lazy('admin:repair_service_experiment_changelist')},
                    {'title': 'Xabarnomalar', 'permission': _can('repair_service.view_campaign'), 'icon': 'campaign',
                     'link': reverse_lazy('admin:repair_service_campaign_changelist')},
                    {'title': 'Promo-kodlar', 'permission': _can('payments.view_promocode'), 'icon': 'redeem',
                     'link': reverse_lazy('admin:payments_promocode_changelist')},
                    {'title': 'Tarif xaridlari', 'permission': _can('payments.view_purchase'), 'icon': 'workspace_premium',
                     'link': reverse_lazy('admin:payments_purchase_changelist')},
                    {"title": "Bank o'tkazmalari (schyot)", 'permission': _can('payments.view_payment'), 'icon': 'request_page',
                     'link': format_lazy('{}?provider__exact=bank&state__exact=1',
                                         reverse_lazy('admin:payments_payment_changelist'))},
                    {'title': 'Tranzaksiyalar', 'permission': _can('payments.view_payment'), 'icon': 'receipt_long',
                     'link': reverse_lazy('admin:payments_payment_changelist')},
                    {'title': 'SMS kodlar', 'permission': _can('otp.view_phonecode'), 'icon': 'sms', 'link': reverse_lazy('admin:otp_phonecode_changelist')},
                ],
            },
            {
                'title': 'Sayt kontenti',
                'items': [
                    {'title': 'Narxlar', 'permission': _can('repair_service.view_service'), 'icon': 'sell', 'link': reverse_lazy('admin:repair_service_service_changelist')},
                    {'title': 'Brendlar', 'permission': _can('repair_service.view_brand'), 'icon': 'verified', 'link': reverse_lazy('admin:repair_service_brand_changelist')},
                    {'title': "Sharhlar (qo'lda)", 'permission': _can('repair_service.view_testimonial'), 'icon': 'reviews',
                     'link': reverse_lazy('admin:repair_service_testimonial_changelist')},
                ],
            },
            {
                'title': 'Foydalanuvchilar',
                'items': [
                    {'title': 'Foydalanuvchilar', 'permission': _can('auth.view_user'), 'icon': 'person', 'link': reverse_lazy('admin:auth_user_changelist')},
                    {'title': 'Guruhlar', 'permission': _can('auth.view_group'), 'icon': 'group', 'link': reverse_lazy('admin:auth_group_changelist')},
                ],
            },
        ],
    },
}
