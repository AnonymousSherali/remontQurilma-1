"""Click va Uzum sinov buyruqlari, hamda auditda topilgan webhook xatolari."""

import base64
import json
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.urls import reverse

from repair_service.models import ServiceRequest
from repair_service.tests import make_master

from .models import Milestone, Payment

CLICK = dict(CLICK_SERVICE_ID='77', CLICK_SECRET_KEY='maxfiy', SITE_URL='https://testserver')
UZUM = dict(UZUM_SERVICE_ID='55', UZUM_LOGIN='u', UZUM_PASSWORD='p', SITE_URL='https://testserver')


def run(command, *args):
    out = StringIO()
    call_command(command, *args, stdout=out)
    return out.getvalue()


@override_settings(**CLICK)
class ClickSandboxTests(TestCase):
    def setUp(self):
        make_master()

    def test_ssenariy_otadi_va_iz_qoldirmaydi(self):
        output = run('click_sandbox')
        self.assertNotIn('✗', output)
        self.assertIn('12. Bosqich holati', output)
        self.assertFalse(ServiceRequest.objects.exists())
        self.assertFalse(Payment.objects.exists())

    def test_xato_bolsa_buyruq_yiqiladi(self):
        from . import click
        with mock.patch.object(click, 'ERR_CANCELLED', -99), self.assertRaises(CommandError):
            with mock.patch.object(click, '_check_common', return_value=(-1, None)):
                run('click_sandbox')
        self.assertFalse(ServiceRequest.objects.exists())

    def test_keep_va_cleanup(self):
        output = run('click_sandbox', '--keep', '--amount', '15000')
        m = Milestone.objects.get()
        self.assertIn(f'merchant_trans_id:   {m.pk}', output)
        self.assertIn('15000.00', output)
        run('click_sandbox', '--cleanup')
        self.assertFalse(ServiceRequest.objects.exists())

    @override_settings(CLICK_SECRET_KEY='')
    def test_sozlanmagan(self):
        with self.assertRaises(CommandError):
            run('click_sandbox')


@override_settings(**UZUM)
class UzumSandboxTests(TestCase):
    def setUp(self):
        make_master()

    def test_ssenariy(self):
        output = run('uzum_sandbox')
        self.assertNotIn('✗', output)
        self.assertFalse(ServiceRequest.objects.exists())

    def test_json_obyekt_bolmasa_500_emas(self):
        auth = 'Basic ' + base64.b64encode(b'u:p').decode()
        for body in ([], 'x', {'serviceId': 55, 'params': 'x'}):
            response = self.client.post(reverse('uzum_endpoint', args=['check']), json.dumps(body),
                                        content_type='application/json', HTTP_AUTHORIZATION=auth)
            self.assertEqual(response.status_code, 400)


class MilestoneTitleTests(TestCase):
    def test_nom_ozbekcha_saqlanadi_ruscha_korsatiladi(self):
        from django.utils.translation import override

        from . import services
        order = ServiceRequest.objects.create(name='Mijoz', phone='+998901112233', master=make_master(),
                                              status=ServiceRequest.STATUS_ACCEPTED)
        services.propose_quote(order, 300000, 'thirds', '')
        with override('ru'):      # mijoz ruscha sahifada rozi bo'ldi
            services.approve_quote(order)
            milestone = order.milestones.first()
            self.assertNotEqual(milestone.label, milestone.title)
        self.assertEqual(milestone.title, '1-qism — ish boshlanganda')
