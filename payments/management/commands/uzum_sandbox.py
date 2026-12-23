"""Uzum Bank: check → create → confirm → reverse ketma-ketligini .env dagi login bilan sinash.

    python manage.py uzum_sandbox [--live | --keep | --cleanup]

DIQQAT: payments/uzum.py Uzum'ning rasmiy hujjati bilan solishtirilmagan. Bu buyruq kodning o'z ichida
izchil ishlashini tekshiradi, Uzum kutgan formatga mosligini EMAS (docs/INTEGRATSIYALAR.md, 4-bo'lim).
"""

import base64
import json
import time
import uuid

from django.conf import settings
from django.urls import reverse

from payments import uzum
from payments.sandbox import SandboxCommand


class Command(SandboxCommand):
    help = 'Uzum Bank webhook sinovi'
    name = 'Uzum sandbox'
    command_name = 'uzum_sandbox'
    required = ('UZUM_SERVICE_ID', 'UZUM_LOGIN', 'UZUM_PASSWORD')

    def describe(self, milestone):
        self.stdout.write(self.style.SUCCESS('Uzum sinovi uchun qiymatlar:'))
        url = settings.SITE_URL.rstrip('/') + reverse('uzum_endpoint', args=['check'])
        self.stdout.write(f"  Webhook:             {url.replace('check', '<check|create|confirm|reverse|status>')}")
        self.stdout.write(f'  serviceId:           {settings.UZUM_SERVICE_ID}')
        self.stdout.write(f'  params.{settings.UZUM_ACCOUNT_KEY}:      {milestone.pk}')
        self.stdout.write(f'  amount (tiyinda):    {int(milestone.amount_due) * 100}')

    def send(self, operation, password=None, **body):
        token = base64.b64encode(f'{settings.UZUM_LOGIN}:{password or settings.UZUM_PASSWORD}'.encode()).decode()
        payload = {'serviceId': int(settings.UZUM_SERVICE_ID) if settings.UZUM_SERVICE_ID.isdigit()
                   else settings.UZUM_SERVICE_ID, 'timestamp': int(time.time() * 1000), **body}
        status, text = self.post(reverse('uzum_endpoint', args=[operation]), json.dumps(payload),
                                 'application/json', {'Authorization': f'Basic {token}'})
        try:
            data = json.loads(text)
        except ValueError:
            return f'HTTP {status}'
        return data.get('errorCode') or data.get('status')

    def scenario(self, milestone):
        params = {settings.UZUM_ACCOUNT_KEY: str(milestone.pk)}
        amount, first, second = int(milestone.amount_due) * 100, str(uuid.uuid4()), str(uuid.uuid4())
        self.expect("Noto'g'ri parol", self.send('check', password='xato', params=params), uzum.ERR_ACCESS)
        self.expect("Mavjud bo'lmagan hisob", self.send('check', params={settings.UZUM_ACCOUNT_KEY: '999999999'}),
                    uzum.ERR_ACCOUNT)
        self.expect('check', self.send('check', params=params), 'OK')
        self.expect("create: noto'g'ri summa", self.send('create', transId=first, params=params, amount=amount + 100),
                    uzum.ERR_AMOUNT)
        self.expect('create', self.send('create', transId=first, params=params, amount=amount), 'CREATED')
        self.expect('create: takroriy transId', self.send('create', transId=first, params=params, amount=amount),
                    uzum.ERR_TRANS_EXISTS)
        self.expect("reverse (to'lanmagan)", self.send('reverse', transId=first), 'REVERSED')
        self.expect('confirm: bekor qilingan', self.send('confirm', transId=first), uzum.ERR_CANCELLED)
        self.expect('yangi create', self.send('create', transId=second, params=params, amount=amount), 'CREATED')
        self.expect('confirm', self.send('confirm', transId=second), 'CONFIRMED')
        self.expect('takroriy confirm', self.send('confirm', transId=second), 'CONFIRMED')
        self.expect('status', self.send('status', transId=second), 'CONFIRMED')
        milestone.refresh_from_db()
        self.expect('Bosqich holati', milestone.state, milestone.STATE_HELD)
        self.expect("reverse (to'langan)", self.send('reverse', transId=second), 'REVERSED')
        self.expect("noma'lum transId", self.send('status', transId=str(uuid.uuid4())), uzum.ERR_TRANS_NOT_FOUND)
