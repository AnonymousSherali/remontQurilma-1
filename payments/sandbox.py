"""To'lov tizimlarini sinash uchun umumiy qism: sinov buyurtmasi, so'rovlar ketma-ketligi, tozalash.

Click va Uzum buyruqlari ikki xil ishlaydi:
- standart — so'rovlar shu jarayon ichida saytning o'z endpointiga boradi va oxirida HAMMASI bekor
  qilinadi (rollback): bazada iz qolmaydi, SMS/Telegram ketmaydi;
- --live — so'rovlar tarmoq orqali SITE_URL ga boradi (domen, HTTPS, proksi, .env ham tekshiriladi);
  sinov buyurtmasi oxirida o'chiriladi.
"""

import urllib.error
import urllib.request
from decimal import Decimal
from urllib.parse import urlparse

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.test import Client

from masters.models import Master
from repair_service import workflow
from repair_service.models import ServiceRequest

from . import services
from .models import Payment

SANDBOX_PHONE = '+998000000000'


def create_milestone(name, amount):
    """Narxi kelishilgan, to'lanmagan bitta bosqichli sinov buyurtmasi."""
    master = Master.objects.filter(is_verified=True).order_by('pk').first()
    if master is None:
        raise CommandError("Tasdiqlangan usta yo'q — avval bitta ustani tasdiqlang.")
    with transaction.atomic():
        order = ServiceRequest.objects.create(name=name, phone=SANDBOX_PHONE, master=master,
                                              problem_description=f'{name} sinovi')
        workflow.apply(order, workflow.MASTER, 'accept', note=name)
        services.propose_quote(order, Decimal(amount), 'on_completion', name)
        services.approve_quote(order)
        return order.milestones.get()


@transaction.atomic
def cleanup(name):
    orders = ServiceRequest.objects.filter(name=name, phone=SANDBOX_PHONE)
    count = orders.count()
    for payment in Payment.objects.filter(milestone__order__in=orders):
        payment.refunds.all().delete()
        payment.delete()
    for order in orders:
        for milestone in order.milestones.all():
            milestone.refunds.all().delete()
    orders.delete()
    return count


class SandboxCommand(BaseCommand):
    """Voris: name, required (sozlamalar), scenario(milestone) va describe(milestone)."""

    name = ''
    required = ()

    def add_arguments(self, parser):
        parser.add_argument('--amount', type=int, default=10000, help="so'mda (standart 10 000)")
        parser.add_argument('--live', action='store_true', help="so'rovlarni SITE_URL ga tarmoq orqali yuborish")
        parser.add_argument('--keep', action='store_true',
                            help="faqat sinov buyurtmasini yaratib, qiymatlarni chiqarish (provayder vositasi uchun)")
        parser.add_argument('--cleanup', action='store_true', help="sinov buyurtmalarini o'chirish")

    def handle(self, *args, **options):
        if options['cleanup']:
            self.stdout.write(self.style.SUCCESS(f"O'chirildi: {cleanup(self.name)} ta sinov buyurtmasi."))
            return
        missing = [n for n in self.required if not getattr(settings, n, '')]
        if missing:
            raise CommandError('.env da yo\'q: ' + ', '.join(missing))
        if options['keep']:
            self.describe(create_milestone(self.name, options['amount']))
            self.stdout.write(f'Tugagach: python manage.py {self.command_name} --cleanup')
            return
        self.live, self.failed, self.step = options['live'], 0, 0
        if self.live:
            try:
                self.scenario(create_milestone(self.name, options['amount']))
            finally:
                cleanup(self.name)
        else:
            with transaction.atomic():
                self.scenario(create_milestone(self.name, options['amount']))
                transaction.set_rollback(True)
        if self.failed:
            raise CommandError(f"{self.failed} ta qadam kutilgandek emas.")
        self.stdout.write(self.style.SUCCESS(
            f"Hamma qadam to'g'ri ({'tarmoq orqali' if self.live else 'ichki'}). Bu bizning tomonni tekshiradi — "
            "provayderning o'z sinovi baribir kerak."))

    def post(self, path, body, content_type, headers=None):
        """(HTTP holati, javob matni)."""
        headers = headers or {}
        if self.live:
            request = urllib.request.Request(settings.SITE_URL.rstrip('/') + path, data=body.encode(), method='POST',
                                             headers={'Content-Type': content_type, **headers})
            try:
                with urllib.request.urlopen(request, timeout=20) as response:
                    return response.status, response.read().decode()
            except urllib.error.HTTPError as error:
                return error.code, error.read().decode()
            except OSError as error:
                raise CommandError(f'{settings.SITE_URL} javob bermadi: {error}')
        host = urlparse(settings.SITE_URL).hostname or 'localhost'
        response = Client(headers=headers).post(path, body, content_type=content_type, secure=True, HTTP_HOST=host)
        return response.status_code, response.content.decode()

    def expect(self, title, actual, expected):
        self.step += 1
        ok = actual == expected
        self.failed += not ok
        line = f"{'✓' if ok else '✗'} {self.step}. {title}: {actual}" + ('' if ok else f' (kutilgan: {expected})')
        self.stdout.write((self.style.SUCCESS if ok else self.style.ERROR)(line))
