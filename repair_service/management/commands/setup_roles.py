from django.core.management.base import BaseCommand

from config.roles import setup


class Command(BaseCommand):
    help = "Admin rollari (Operator, Nizo hakami, Moliyachi, Marketolog) — yaratadi (mavjudiga tegmaydi)"

    def add_arguments(self, parser):
        parser.add_argument('--reset', action='store_true',
                            help="Mavjud guruhlarni ham standart huquqlarga qaytarish")

    def handle(self, *args, **options):
        for name, count in setup(reset=options['reset']).items():
            self.stdout.write(f'{name}: {count} ta huquq')
        self.stdout.write(self.style.SUCCESS("Tayyor. Xodimga rol: Admin → Foydalanuvchilar → Guruhlar."))
