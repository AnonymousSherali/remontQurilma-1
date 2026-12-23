"""Payme sandbox (test.paycom.uz «Песочница») uchun tayyorgarlik.

    python manage.py payme_sandbox            # sinov buyurtmasi + to'lanmagan bosqich
    python manage.py payme_sandbox --amount 15000
    python manage.py payme_sandbox --cleanup  # sinov buyurtmalarini o'chirish

Sandbox formasiga kerak bo'ladigan qiymatlarni chiqaradi: endpoint, hisob (milestone_id) va summa
tiyinda. Faqat PAYME_TEST=True bo'lganda ishlaydi — haqiqiy kassada sinov buyurtmasi yaratilmaydi.
"""

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.urls import reverse

from payments import sandbox
from payments.models import Milestone

SANDBOX_NAME = 'Payme sandbox'


class Command(BaseCommand):
    help = "Payme sandbox uchun sinov buyurtmasi va to'lanmagan bosqich"

    def add_arguments(self, parser):
        parser.add_argument('--amount', type=int, default=10000, help="so'mda (standart 10 000)")
        parser.add_argument('--cleanup', action='store_true', help="sinov buyurtmalarini o'chirish")

    def handle(self, *args, **options):
        if not settings.PAYME_TEST:
            raise CommandError('Faqat PAYME_TEST=True (sinov kassasi) bilan ishlaydi.')
        if options['cleanup']:
            count = sandbox.cleanup(SANDBOX_NAME)
            self.stdout.write(self.style.SUCCESS(f"O'chirildi: {count} ta sinov buyurtmasi."))
            return
        milestone = sandbox.create_milestone(SANDBOX_NAME, options['amount'])
        endpoint = settings.SITE_URL.rstrip('/') + reverse('payme_endpoint')
        self.stdout.write(self.style.SUCCESS('Sandbox uchun qiymatlar:'))
        self.stdout.write(f'  Endpoint:            {endpoint}')
        self.stdout.write(f'  Hisob maydoni:       {settings.PAYME_ACCOUNT_KEY} = {milestone.pk}')
        self.stdout.write(f'  Summa (tiyinda):     {int(milestone.amount_due) * 100}')
        self.stdout.write(f'  Noto\'g\'ri summa:     {int(milestone.amount_due) * 100 + 100}  (-31001 kutiladi)')
        self.stdout.write(f'  Mavjud bo\'lmagan hisob: {Milestone.objects.order_by("-pk").first().pk + 1000}'
                          '  (-31050 kutiladi)')
        self.stdout.write("Har bir to'liq sinovdan keyin yangi bosqich kerak bo'lsa — buyruqni qayta ishga tushiring.")
        self.stdout.write('Tugagach: python manage.py payme_sandbox --cleanup')
