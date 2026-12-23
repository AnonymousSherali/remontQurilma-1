"""Xavfsizlik auditi: topilgan zaifliklar uchun regression testlar."""


from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from config import roles
from masters.models import Review
from payments import services
from payments.models import Milestone, Payment, Refund
from payments.tests import advance, make_order
from repair_service.models import ServiceRequest as SR
from repair_service.tests import make_master

User = get_user_model()


def staff(role):
    user = User.objects.create_user(f'xodim-{role}', password='Parol-12345', is_staff=True)
    user.groups.add(Group.objects.get(name=role))
    return user


class AdminActionPermissionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        roles.setup()

    def run_action(self, role, url_name, action, pk):
        self.client.force_login(staff(role))
        return self.client.post(reverse(f'admin:{url_name}_changelist'),
                                {'action': action, '_selected_action': [pk], 'index': 0})

    def bank_payment(self):
        order = make_order()
        advance(order, 'accept')
        services.propose_quote(order, 150000, 'on_completion')
        services.approve_quote(order)
        m = order.milestones.get()
        return m, Payment.objects.create(milestone=m, provider=Payment.PROVIDER_BANK, provider_id='TS-1-1',
                                         amount=m.amount_due)

    def test_marketolog_bank_tolovini_tasdiqlay_olmaydi(self):
        m, payment = self.bank_payment()
        self.run_action('Marketolog', 'payments_payment', 'confirm_bank_transfer', payment.pk)
        m.refresh_from_db()
        self.assertEqual(m.state, Milestone.STATE_PENDING)

    def test_moliyachi_bank_tolovini_tasdiqlaydi(self):
        m, payment = self.bank_payment()
        self.run_action('Moliyachi', 'payments_payment', 'confirm_bank_transfer', payment.pk)
        m.refresh_from_db()
        self.assertEqual(m.state, Milestone.STATE_HELD)

    def test_operator_buyurtmani_ommaviy_bekor_qila_olmaydi(self):
        order = make_order()
        self.run_action('Operator', 'repair_service_servicerequest', 'mark_cancelled', order.pk)
        order.refresh_from_db()
        self.assertEqual(order.status, SR.STATUS_NEW)

    def test_moliyachi_ustani_tasdiqlay_olmaydi(self):
        master = make_master(verified=False)
        self.run_action('Moliyachi', 'masters_master', 'verify', master.pk)
        master.refresh_from_db()
        self.assertFalse(master.is_verified)

    def test_hakam_qaytarishni_yopa_olmaydi(self):
        m, payment = self.bank_payment()
        refund = Refund.objects.create(milestone=m, payment=payment, amount=1000)
        self.run_action('Nizo hakami', 'payments_refund', 'mark_done', refund.pk)
        refund.refresh_from_db()
        self.assertNotEqual(refund.status, Refund.STATUS_DONE)

    def test_barcha_amallar_huquq_talab_qiladi(self):
        """Yangi amal qo'shilganda permissions unutilmasin."""
        from django.contrib import admin
        missing = []
        for model_admin in admin.site._registry.values():
            for name in model_admin.actions or []:
                func = getattr(model_admin, name) if isinstance(name, str) else name
                if not getattr(func, 'allowed_permissions', None):
                    missing.append(f'{type(model_admin).__name__}.{name}')
        self.assertEqual(missing, [])


class OperatorMasterFieldsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        roles.setup()

    def setUp(self):
        self.master = make_master(payout_card='8600111122223333', payout_holder='ALI VALIYEV')
        self.url = reverse('admin:masters_master_change', args=[self.master.pk])

    def test_operator_karta_va_loginni_ozgartira_olmaydi_va_raqamini_kormaydi(self):
        self.client.force_login(staff('Operator'))
        page = self.client.get(self.url)
        self.assertEqual(page.status_code, 200)
        form = page.context['adminform'].form
        for field in ('payout_card', 'payout_holder', 'pro_until', 'promoted_until', 'user'):
            self.assertNotIn(field, form.fields)
        self.assertNotContains(page, '8600111122223333')
        self.assertContains(page, '3333')

    def test_superuser_ozgartira_oladi(self):
        self.client.force_login(User.objects.create_superuser('boss', password='x'))
        self.assertIn('payout_card', self.client.get(self.url).context['adminform'].form.fields)


class DashboardPrivacyTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        roles.setup()

    def test_marketolog_bosh_sahifada_mijoz_telefonini_kormaydi(self):
        order = make_order()
        self.client.force_login(staff('Marketolog'))
        page = self.client.get(reverse('admin:index'))
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, order.phone[-7:-4] + '-' + order.phone[-4:-2])
        self.assertEqual(list(page.context['latest_requests']), [])

    def test_operator_koradi(self):
        make_order()
        self.client.force_login(staff('Operator'))
        self.assertEqual(len(self.client.get(reverse('admin:index')).context['latest_requests']), 1)


class SelfReviewTests(TestCase):
    def test_tasdiqlangan_buyurtmaga_ham_otp_siz_baho_yozib_bolmaydi(self):
        """Usta buyurtma havolasini biladi — avtomatik tasdiqlangandan keyin o'ziga 5 yulduz qo'ya olmasin."""
        order = make_order()
        SR.objects.filter(pk=order.pk).update(status=SR.STATUS_CONFIRMED)
        order.refresh_from_db()
        response = self.client.post(order.get_review_url(), {
            'quality': 5, 'punctuality': 5, 'price': 5, 'politeness': 5, 'comment': 'zo\'r', 'author_name': 'Men'})
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Review.objects.exists())


class NonAsciiSignatureTests(TestCase):
    """compare_digest(str) ASCII bo'lmagan qiymatda TypeError beradi — autentifikatsiyasiz 500 bo'lmasin."""

    @override_settings(CLICK_SECRET_KEY='k', CLICK_SERVICE_ID='1')
    def test_click(self):
        response = self.client.post(reverse('click_prepare'), {'action': '0', 'sign_string': 'ў'})
        self.assertEqual(response.json()['error'], -1)

    @override_settings(UZUM_LOGIN='l', UZUM_PASSWORD='p')
    def test_uzum(self):
        import base64
        auth = 'Basic ' + base64.b64encode('ў:ў'.encode()).decode()
        response = self.client.post(reverse('uzum_endpoint', args=['check']), '{}',
                                    content_type='application/json', HTTP_AUTHORIZATION=auth)
        self.assertEqual(response.status_code, 401)

    @override_settings(TELEGRAM_WEBHOOK_SECRET='s')
    def test_telegram(self):
        response = self.client.post(reverse('telegram_webhook'), '{}', content_type='application/json',
                                    HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN='\xff')
        self.assertEqual(response.status_code, 403)

    def test_telegram_havola(self):
        from telegram_bot import order_links
        import time
        self.assertIsNone(order_links.parse(f'o1-{int(time.time())}-ў'))


class LoginThrottleTests(TestCase):
    def setUp(self):
        cache.clear()
        self.master = make_master()
        self.user = self.master.user or User.objects.create_user('998901112233', password='x')
        self.user.set_password('Togri-Parol-1')
        self.user.is_staff = True
        self.user.save()
        self.addCleanup(cache.clear)

    def attempt(self, password, url='masters:login', ip='10.0.0.1'):
        return self.client.post(reverse(url), {'username': self.user.username, 'password': password},
                                HTTP_X_REAL_IP=ip)

    def test_kop_xato_urinishdan_keyin_togri_parol_ham_vaqtincha_otmaydi(self):
        for _i in range(5):
            self.attempt('xato')
        page = self.attempt('Togri-Parol-1')
        self.assertEqual(page.status_code, 200)
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertContains(page, 'urinish')

    def test_boshqa_ip_bloklanmaydi(self):
        for _i in range(5):
            self.attempt('xato')
        self.assertEqual(self.attempt('Togri-Parol-1', ip='10.0.0.2').status_code, 302)

    def test_togri_kirish_hisobni_nolga_tushiradi(self):
        for _round in range(2):
            for _i in range(4):
                self.attempt('xato')
            self.assertEqual(self.attempt('Togri-Parol-1').status_code, 302)
            self.client.logout()

    def test_admin_kirish_ham_himoyalangan(self):
        for _i in range(5):
            self.attempt('xato', url='admin:login')
        self.attempt('Togri-Parol-1', url='admin:login')
        self.assertNotIn('_auth_user_id', self.client.session)


class SecurityHeaderTests(TestCase):
    def test_ommaviy_sahifa_csp(self):
        response = self.client.get('/')
        csp = response['Content-Security-Policy']
        script = next(p for p in csp.split(';') if p.strip().startswith('script-src'))
        self.assertNotIn('unsafe-inline', script)
        self.assertIn("frame-ancestors 'none'", csp)
        self.assertIn("object-src 'none'", csp)
        self.assertIn('geolocation=(self)', response['Permissions-Policy'])

    def test_sahifada_inline_skript_yoq(self):
        """CSP inline skriptni bloklaydi: shablonga onclick/<script> qaytib qo'shilmasin."""
        import re
        from pathlib import Path
        from django.conf import settings
        bad = []
        for path in Path(settings.BASE_DIR, 'templates').rglob('*.html'):
            if 'admin' in path.parts:
                continue
            text = path.read_text()
            if re.search(r'\bon(click|submit|change|load|input|error|keyup)=[\"\']', text) or re.search(r'<script(?![^>]*\bsrc=)', text):
                bad.append(path.name)
        self.assertEqual(bad, [])


class ErrorPageTests(TestCase):
    def test_404_bezakli_va_ruscha(self):
        response = self.client.get('/ru/yoq-sahifa/')
        self.assertContains(response, 'Страница не найдена', status_code=404)

    def test_500_bazasiz_ochiladi(self):
        from django.template.loader import render_to_string
        self.assertIn('Texnik nosozlik', render_to_string('500.html'))
