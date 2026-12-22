"""So'rovlar soni yozuvlar soniga qarab o'smasligi kerak (N+1)."""

from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from config import stats
from masters.models import Category, DayOff
from payments import payouts, services
from payments.models import Milestone, Quote
from repair_service import support, workflow
from repair_service.models import OrderEvent, ServiceRequest as SR, SupportMessage, SupportThread
from repair_service.tests import make_master


class QueryCountTests(TestCase):
    def add(self, start, count):
        for i in range(start, start + count):
            category = Category.objects.create(name=f'Yo\'nalish {i}', slug=f'y{i}')
            master = make_master(name=f'Usta {i}', phone=f'+99891000{i:04d}', categories=[category])
            order = SR.objects.create(name='M', phone=f'+99890000{i:04d}', master=master, category=category,
                                      status=SR.STATUS_CONFIRMED)
            Quote.objects.create(order=order, amount=100000, plan='cash', status=Quote.STATUS_APPROVED)
            Milestone.objects.create(order=order, position=1, title='1', amount=1000, fee_percent=Decimal(10),
                                     release_status='confirmed', state=Milestone.STATE_RELEASED,
                                     released_at=timezone.now())

    def count(self, func):
        with CaptureQueriesContext(connection) as queries:
            func()
        return len(queries)

    def assertConstant(self, func):
        self.add(0, 2)
        func()                       # keshlar (ContentType va h.k.)
        before = self.count(func)
        self.add(2, 4)
        self.assertEqual(self.count(func), before)

    def test_bosh_sahifa(self):
        self.assertConstant(lambda: self.client.get('/'))

    def test_ustalar_royxati(self):
        self.assertConstant(lambda: self.client.get('/ustalar/'))

    def test_statistika(self):
        self.assertConstant(lambda: stats.collect(30))

    def test_dam_olish_kuni_prefetch_bilan_ham_hisobga_olinadi(self):
        from masters.schedule import is_day_off
        from masters.models import Master
        master = make_master()
        today = timezone.localdate()
        DayOff.objects.create(master=master, start=today, end=today + timedelta(days=1))
        loaded = Master.objects.prefetch_related('days_off').get(pk=master.pk)
        with self.assertNumQueries(0):
            self.assertTrue(is_day_off(loaded))
            self.assertFalse(is_day_off(loaded, today + timedelta(days=2)))

    def test_yon_menyu_sonlari(self):
        self.add(0, 3)
        self.assertEqual(payouts.pending_masters_count(), len(payouts.pending()))
        waiting = SupportThread.objects.create(name='a')
        SupportMessage.objects.create(thread=waiting, text='salom')
        answered = SupportThread.objects.create(name='b')
        SupportMessage.objects.create(thread=answered, text='salom')
        SupportMessage.objects.create(thread=answered, text='javob', from_staff=True)
        SupportThread.objects.create(name='bo\'sh')
        self.assertEqual([t.pk for t in support.unanswered()], [waiting.pk])


class CronSelectionTests(TestCase):
    """auto_confirm / auto_release endi vaqtni bazada tanlaydi — chegara o'zgarmagan bo'lsin."""

    def order(self, status, hours, milestone_status=None):
        order = SR.objects.create(name='M', phone='+998901112233', master=self.master, status=status)
        event = OrderEvent.objects.create(order=order, status=status, actor='master')
        OrderEvent.objects.filter(pk=event.pk).update(created_at=timezone.now() - timedelta(hours=hours))
        if milestone_status:
            Quote.objects.create(order=order, amount=1000, plan='thirds', status=Quote.STATUS_APPROVED)
            Milestone.objects.create(order=order, position=1, title='1', amount=1000, fee_percent=Decimal(10),
                                     release_status=milestone_status, state=Milestone.STATE_HELD)
        return order

    def setUp(self):
        self.master = make_master()

    def test_auto_confirm(self):
        old, _new = self.order(SR.STATUS_COMPLETED, 73), self.order(SR.STATUS_COMPLETED, 71)
        self.assertEqual([o.pk for o in workflow.auto_confirm()], [old.pk])

    def test_auto_release(self):
        old = self.order(SR.STATUS_IN_PROGRESS, 49, SR.STATUS_IN_PROGRESS)
        self.order(SR.STATUS_IN_PROGRESS, 47, SR.STATUS_IN_PROGRESS)
        self.assertEqual([m.order_id for m in services.auto_release()], [old.pk])


class ReorderTelegramTests(TestCase):
    def test_qayta_chaqiruvda_telegram_xabari_sms_ornida(self):
        from masters.tests import verify_phone
        from otp.sms import ConsoleBackend
        from telegram_bot import client
        from django.urls import reverse
        category = Category.objects.create(name='S', slug='s')
        master = make_master(categories=[category])
        order = SR.objects.create(name='Mijoz', phone='+998901112233', master=master, category=category,
                                  status=SR.STATUS_CONFIRMED, telegram_chat_id=555)
        verify_phone(self.client, order.phone)
        ConsoleBackend.sent.clear()
        client.SENT.clear()
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(reverse('repair_service:reorder', args=[order.review_token]),
                                        {'problem_description': 'Yana kran oqyapti', 'address': 'Chilonzor 5', 'consent': 'on'})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(SR.objects.latest('pk').telegram_chat_id, 555)
        self.assertNotIn(order.phone, [phone for phone, _text in ConsoleBackend.sent])


class SentryScrubTests(TestCase):
    def test_telefon_va_kalit_yashiriladi(self):
        from config.sentry import scrub
        event = scrub({'message': 'SMS yuborilmadi: +998901234567 va +998 (90) 123-45-67',
                       'request': {'url': 'https://x.uz/buyurtma/0f8fad5b-d9cb-469f-a165-70867728950e/'},
                       'level': 'error', 'n': 5})
        text = str(event)
        self.assertNotIn('4567', text)
        self.assertNotIn('45-67', text)
        self.assertNotIn('0f8fad5b', text)
        self.assertEqual(event['n'], 5)
