"""Click Shop API: Prepare/Complete ketma-ketligini .env dagi kalit bilan sinash.

    python manage.py click_sandbox           # ichki, bazada iz qoldirmaydi
    python manage.py click_sandbox --live    # SITE_URL ga tarmoq orqali (Click yuborgandek)
    python manage.py click_sandbox --keep    # Click texnik yordami/vositasi uchun buyurtma va qiymatlar
    python manage.py click_sandbox --cleanup
"""

import json
import time
from urllib.parse import urlencode

from django.conf import settings
from django.urls import reverse

from payments import click
from payments.sandbox import SandboxCommand


class Command(SandboxCommand):
    help = 'Click Prepare/Complete sinovi'
    name = 'Click sandbox'
    command_name = 'click_sandbox'
    required = ('CLICK_SERVICE_ID', 'CLICK_SECRET_KEY')

    def describe(self, milestone):
        base = settings.SITE_URL.rstrip('/')
        self.stdout.write(self.style.SUCCESS('Click sinov vositasi uchun qiymatlar:'))
        self.stdout.write(f"  Prepare URL:         {base}{reverse('click_prepare')}")
        self.stdout.write(f"  Complete URL:        {base}{reverse('click_complete')}")
        self.stdout.write(f'  service_id:          {settings.CLICK_SERVICE_ID}')
        self.stdout.write(f'  merchant_trans_id:   {milestone.pk}')
        self.stdout.write(f"  amount (so'mda):     {milestone.amount_due:.2f}")

    def send(self, stage, trans_id, *, bad_sign=False, prepare_id='', **override):
        data = {
            'click_trans_id': trans_id, 'service_id': settings.CLICK_SERVICE_ID, 'click_paydoc_id': trans_id,
            'merchant_trans_id': self.key, 'amount': self.amount, 'action': 0 if stage == 'prepare' else 1,
            'error': 0, 'error_note': '', 'sign_time': time.strftime('%Y-%m-%d %H:%M:%S'), **override}
        if stage == 'complete':
            data['merchant_prepare_id'] = prepare_id
        data['sign_string'] = 'notogri' if bad_sign else click.make_sign(data, prepare_id)
        status, text = self.post(reverse(f'click_{stage}'), urlencode(data), 'application/x-www-form-urlencoded')
        try:
            return json.loads(text)
        except ValueError:
            return {'error': f'HTTP {status}'}

    def scenario(self, milestone):
        self.key, self.amount = str(milestone.pk), f'{milestone.amount_due:.2f}'
        first = int(time.time() * 1000)
        second = first + 1
        check = lambda title, reply, code: self.expect(title, reply.get('error'), code)  # noqa: E731
        check("Noto'g'ri imzo rad etiladi", self.send('prepare', first, bad_sign=True), click.ERR_SIGN)
        check("Noto'g'ri summa rad etiladi", self.send('prepare', first, amount='1.00'), click.ERR_AMOUNT)
        check("Mavjud bo'lmagan hisob", self.send('prepare', first, merchant_trans_id='999999999'),
              click.ERR_ORDER_NOT_FOUND)
        reply = self.send('prepare', first)
        check('Prepare', reply, click.OK)
        prepare_id = str(reply.get('merchant_prepare_id', ''))
        check("Mijoz to'lamadi (error=-5017) — bekor", self.send('complete', first, prepare_id=prepare_id,
                                                                 error=-5017), click.ERR_CANCELLED)
        check('Bekor qilingan tranzaksiya qayta ochilmaydi', self.send('complete', first, prepare_id=prepare_id),
              click.ERR_CANCELLED)
        reply = self.send('prepare', second)
        check('Yangi Prepare', reply, click.OK)
        prepare_id = str(reply.get('merchant_prepare_id', ''))
        check("Noma'lum prepare_id", self.send('complete', second, prepare_id='999999999'),
              click.ERR_TRANSACTION_NOT_FOUND)
        check('Complete', self.send('complete', second, prepare_id=prepare_id), click.OK)
        check("Takroriy Complete — «to'langan»", self.send('complete', second, prepare_id=prepare_id),
              click.ERR_ALREADY_PAID)
        check("To'langan bosqichga yangi Prepare", self.send('prepare', second + 1), click.ERR_ALREADY_PAID)
        milestone.refresh_from_db()
        self.expect('Bosqich holati', milestone.state, milestone.STATE_HELD)
