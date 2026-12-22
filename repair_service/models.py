import uuid

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext_lazy as _


class ServiceRequest(models.Model):
    """Mijoz arizasi. Aniq ustaga yoki umumiy (admin usta biriktiradi)."""

    # Bosqichlar ketma-ketligi va kim o'zgartirishi — repair_service/workflow.py da.
    STATUS_NEW = 'new'                  # 01 Buyurtmachi: yaratildi
    STATUS_ACCEPTED = 'accepted'        # 02 Usta: qabul qildi
    STATUS_ARRIVED = 'arrived'          # 03 Usta: joyida
    STATUS_IN_PROGRESS = 'in_progress'  # 04 Usta: ishda
    STATUS_COMPLETED = 'completed'      # 05 Usta: bajarildi
    STATUS_CONFIRMED = 'confirmed'      # 06 Buyurtmachi: tasdiqladi
    STATUS_CANCELLED = 'cancelled'
    STATUS_DISPUTED = 'disputed'

    STATUS_CHOICES = [
        (STATUS_NEW, _('Yaratildi')),
        (STATUS_ACCEPTED, _('Qabul qilindi')),
        (STATUS_ARRIVED, _('Joyida')),
        (STATUS_IN_PROGRESS, _('Ishda')),
        (STATUS_COMPLETED, _('Bajarildi')),
        (STATUS_CONFIRMED, _('Tasdiqlandi')),
        (STATUS_CANCELLED, _('Bekor qilindi')),
        (STATUS_DISPUTED, _('Nizo')),
    ]
    # Asosiy oqim tartibi (timeline'dagi 01–06)
    FLOW = [STATUS_NEW, STATUS_ACCEPTED, STATUS_ARRIVED, STATUS_IN_PROGRESS, STATUS_COMPLETED, STATUS_CONFIRMED]
    OPEN_STATUSES = (STATUS_NEW, STATUS_ACCEPTED, STATUS_ARRIVED, STATUS_IN_PROGRESS, STATUS_COMPLETED)

    # Mijoz haqida ma'lumot
    name = models.CharField('Ism', max_length=100)
    phone = models.CharField('Telefon', max_length=20)
    email = models.EmailField('Email', blank=True, null=True)
    address = models.CharField('Manzil', max_length=255, blank=True)
    # Yuridik shaxs (tashkilot, do'kon, ofis) — schyot va dalolatnoma uchun (repair_service/business.py)
    company_name = models.CharField('Tashkilot nomi', max_length=200, blank=True)
    company_inn = models.CharField('Tashkilot STIR', max_length=9, blank=True)
    company_address = models.CharField('Yuridik manzil', max_length=255, blank=True)
    # Taxminiy joylashuv (GPS yoki tuman markazi) — ochiq buyurtmalar lentasida ustaga masofani
    # ko'rsatish uchun. Aniq manzil ustaga faqat buyurtmani olgandan keyin ko'rinadi.
    district = models.CharField('Tuman', max_length=40, blank=True)
    latitude = models.DecimalField('Kenglik', max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField('Uzunlik', max_digits=9, decimal_places=6, null=True, blank=True)

    # Muammo haqida ma'lumot
    category = models.ForeignKey(
        'masters.Category', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='requests', verbose_name="Yo'nalish",
    )
    master = models.ForeignKey(
        'masters.Master', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='requests', verbose_name='Usta',
    )
    problem_description = models.TextField('Muammo tavsifi', blank=True)
    # Mijoz katalogdan tanlagan xizmat — taxminiy narx shundan hisoblanadi
    catalog_item = models.ForeignKey(
        'Service', on_delete=models.SET_NULL, null=True, blank=True, related_name='requests',
        verbose_name='Katalogdagi xizmat',
    )
    quantity = models.PositiveSmallIntegerField('Miqdori', default=1)
    appliance_type = models.CharField('Texnika turi', max_length=100, blank=True)
    brand = models.CharField('Brend', max_length=100, blank=True)

    # Kelish vaqti: mijoz qulay kun/oraliqni aytadi, usta aniq vaqtni belgilaydi (repair_service/schedule.py)
    SLOT_CHOICES = [
        ('morning', _('Ertalab 08:00–12:00')),
        ('day', _('Kunduzi 12:00–16:00')),
        ('evening', _('Kechqurun 16:00–20:00')),
        ('late', _('Kech 20:00–22:00')),
    ]
    preferred_date = models.DateField('Qulay kun', null=True, blank=True)
    preferred_slot = models.CharField('Qulay vaqt', max_length=10, choices=SLOT_CHOICES, blank=True)
    visit_at = models.DateTimeField('Usta keladigan vaqt', null=True, blank=True)
    visit_reminded = models.BooleanField('Eslatma yuborilgan', default=False)

    # Ariza holati
    status = models.CharField('Holat', max_length=20, choices=STATUS_CHOICES, default=STATUS_NEW)

    # Shaxsga doir ma'lumotlarni qayta ishlashga rozilik (qonun talabi)
    consent = models.BooleanField("Ma'lumotlarni qayta ishlashga rozilik", default=False)

    # SMS orqali yuboriladigan buyurtma sahifasi tilini eslab qolamiz
    language = models.CharField('Til', max_length=5, default='uz')
    # Tasdiqlangan buyurtma rasmlari usta portfoliosida ko'rinishi mumkinmi (mijoz o'chira oladi)
    photos_in_portfolio = models.BooleanField('Rasmlar portfolioda', default=True)
    # Lentaga qayta tushgan vaqt (usta voz kechganda). Bo'sh bo'lsa — yaratilgan vaqt hisoblanadi.
    open_since = models.DateTimeField('Lentada (qachondan)', null=True, blank=True)
    # Buyurtmadan voz kechgan ustalar — lentada ularga qayta ko'rsatilmaydi
    declined_by = models.ManyToManyField('masters.Master', blank=True, related_name='declined_orders',
                                         verbose_name='Voz kechgan ustalar')
    # Qayerdan kelgan (repair_service/analytics.py): UTM yoki yo'naltiruvchi sayt, kirish sahifasi
    source = models.CharField('Manba', max_length=60, blank=True, db_index=True)
    medium = models.CharField('Kanal', max_length=60, blank=True)
    campaign = models.CharField('Kampaniya', max_length=100, blank=True)
    landing_path = models.CharField('Kirish sahifasi', max_length=200, blank=True)
    # Mijoz "Telegram'da kuzatish" ni bosgan bo'lsa — xabarlar SMS o'rniga Telegram'ga (bepul)
    telegram_chat_id = models.BigIntegerField('Mijoz Telegram chati', null=True, blank=True, db_index=True)

    nps_invited_at = models.DateTimeField('NPS so\'rovnomasi yuborilgan', null=True, blank=True)
    # Mijozning maxfiy havolasi: /buyurtma/<kalit>/ (kuzatish) va /baho/<kalit>/
    review_token = models.UUIDField('Baho kaliti', default=uuid.uuid4, unique=True, editable=False)

    # Tizim maydonlari
    created_at = models.DateTimeField('Yaratilgan sana', default=timezone.now)
    updated_at = models.DateTimeField('Yangilangan sana', auto_now=True)

    # Administrator izohlari
    admin_notes = models.TextField('Administrator izohlari', blank=True)

    class Meta:
        verbose_name = "Ta'mirlash arizasi"
        verbose_name_plural = "Ta'mirlash arizalari"
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['status', '-created_at'], name='sr_status_created'),   # lenta, admin, cron
            models.Index(fields=['phone'], name='sr_phone'),                            # «Buyurtmalarim»
            models.Index(fields=['-created_at'], name='sr_created'),
        ]

    def __str__(self):
        return f"Ariza #{self.id} - {self.name} ({self.phone})"

    @property
    def is_business(self):
        return bool(self.company_inn)

    @property
    def catalog_estimate(self):
        """Katalog bo'yicha taxminiy narx (tanlanmagan bo'lsa None)."""
        if self.catalog_item_id is None or self.catalog_item.is_free:
            return None
        return self.catalog_item.estimate(self.quantity)

    def reached(self, status):
        """Buyurtma shu bosqichga yetganmi (yoki undan o'tganmi)."""
        if self.status not in self.FLOW or status not in self.FLOW:
            return False
        return self.FLOW.index(self.status) >= self.FLOW.index(status)

    def get_review_url(self):
        return reverse('masters:review', args=[self.review_token])

    def get_customer_url(self):
        return reverse('repair_service:order', args=[self.review_token])

    def get_master_url(self):
        return reverse('masters:order', args=[self.pk])

    @property
    def can_be_reviewed(self):
        """Baho: usta "Bajarildi" deganidan keyin (tasdiqlash bilan birga) yoki tasdiqlangach."""
        return (
            self.status in (self.STATUS_COMPLETED, self.STATUS_CONFIRMED)
            and self.master_id is not None
            and not hasattr(self, 'review')
        )


class OrderEvent(models.Model):
    """Buyurtma tarixidagi har bir qadam: kim, qachon, nima qildi.

    Timeline'dagi vaqtlar shu yerdan olinadi; nizolarda dalil bo'lib xizmat qiladi.
    """

    ACTOR_CUSTOMER = 'customer'
    ACTOR_MASTER = 'master'
    ACTOR_ADMIN = 'admin'
    ACTOR_SYSTEM = 'system'
    ACTOR_CHOICES = [
        (ACTOR_CUSTOMER, _('Buyurtmachi')),
        (ACTOR_MASTER, _('Usta')),
        (ACTOR_ADMIN, _('Administrator')),
        (ACTOR_SYSTEM, _('Tizim')),
    ]

    order = models.ForeignKey(ServiceRequest, on_delete=models.CASCADE, related_name='events', verbose_name='Buyurtma')
    status = models.CharField('Holat', max_length=20, choices=ServiceRequest.STATUS_CHOICES)
    actor = models.CharField('Kim', max_length=10, choices=ACTOR_CHOICES)
    # Usta amallarida — qaysi usta (buyurtma keyin boshqa ustaga o'tishi mumkin). Ishonchlilik reytingi uchun.
    master = models.ForeignKey('masters.Master', on_delete=models.SET_NULL, null=True, blank=True,
                               related_name='events', verbose_name='Usta')
    note = models.CharField('Izoh', max_length=500, blank=True)
    created_at = models.DateTimeField('Vaqt', default=timezone.now)

    class Meta:
        verbose_name = 'Buyurtma tarixi'
        verbose_name_plural = 'Buyurtma tarixi'
        ordering = ['created_at', 'pk']

    def save(self, *args, **kwargs):
        if self.actor == self.ACTOR_MASTER and self.master_id is None:
            self.master_id = self.order.master_id
        super().save(*args, **kwargs)

    def __str__(self):
        return f'#{self.order_id} {self.get_status_display()} ({self.get_actor_display()})'


class OrderMessage(models.Model):
    """Buyurtma ichidagi yozishma (mijoz ↔ usta). Qoidalar — repair_service/chat.py da."""

    order = models.ForeignKey(ServiceRequest, on_delete=models.CASCADE, related_name='messages',
                              verbose_name='Buyurtma')
    sender = models.CharField('Kim', max_length=10, choices=OrderEvent.ACTOR_CHOICES)
    text = models.TextField('Xabar', max_length=1000)
    created_at = models.DateTimeField('Yuborilgan', default=timezone.now)
    read_at = models.DateTimeField("O'qilgan", null=True, blank=True)

    class Meta:
        verbose_name = 'Xabar'
        verbose_name_plural = 'Yozishmalar'
        ordering = ['created_at', 'id']
        indexes = [models.Index(fields=['order', 'id'])]

    def __str__(self):
        return f'#{self.order_id} · {self.get_sender_display()}: {self.text[:40]}'


class PushSubscription(models.Model):
    """Brauzer bildirishnomalariga obuna (repair_service/webpush.py). Usta — akkaunti bilan, mijoz — telefoni bilan."""

    endpoint = models.URLField('Manzil', max_length=1000, unique=True)
    p256dh = models.CharField('Kalit', max_length=200)
    auth = models.CharField('Auth', max_length=100)
    master = models.ForeignKey('masters.Master', on_delete=models.CASCADE, null=True, blank=True,
                               related_name='push_subscriptions', verbose_name='Usta')
    phone = models.CharField('Mijoz telefoni', max_length=20, blank=True, db_index=True)
    user_agent = models.CharField('Brauzer', max_length=200, blank=True)
    created_at = models.DateTimeField('Yaratilgan', auto_now_add=True)

    class Meta:
        verbose_name = 'Push obuna'
        verbose_name_plural = 'Push obunalar'

    def __str__(self):
        return f'{self.master or self.phone} · {self.endpoint[:40]}'


class MarketingConsent(models.Model):
    """Mijozning aksiya va yangiliklar olishga roziligi (ixtiyoriy, alohida belgilanadi)."""

    phone = models.CharField('Telefon', max_length=20, unique=True)
    token = models.UUIDField('Obunani bekor qilish kaliti', default=uuid.uuid4, unique=True, editable=False)
    language = models.CharField('Til', max_length=5, default='uz')
    source = models.CharField('Qayerda berilgan', max_length=30, blank=True)
    consented_at = models.DateTimeField('Rozilik berilgan', default=timezone.now)
    unsubscribed_at = models.DateTimeField('Bekor qilingan', null=True, blank=True)

    class Meta:
        verbose_name = 'Marketing roziligi'
        verbose_name_plural = 'Marketing roziliklari'

    def __str__(self):
        return self.phone

    @property
    def is_active(self):
        return self.unsubscribed_at is None


class Campaign(models.Model):
    """Ommaviy xabarnoma (aksiya, yangilik). Yuborish — cron (process_orders), partiyalab."""

    AUDIENCE_CUSTOMERS, AUDIENCE_INACTIVE, AUDIENCE_CATEGORY, AUDIENCE_MASTERS = (
        'customers', 'inactive', 'category', 'masters')
    AUDIENCE_CHOICES = [
        (AUDIENCE_CUSTOMERS, 'Rozilik bergan barcha mijozlar'),
        (AUDIENCE_INACTIVE, "Rozilik bergan, uzoq vaqt buyurtma qilmagan mijozlar"),
        (AUDIENCE_CATEGORY, "Rozilik bergan, tanlangan yo'nalishda buyurtma qilgan mijozlar"),
        (AUDIENCE_MASTERS, 'Tasdiqlangan ustalar (xizmat xabari)'),
    ]
    STATUS_DRAFT, STATUS_SCHEDULED, STATUS_SENDING, STATUS_DONE, STATUS_CANCELLED = (
        'draft', 'scheduled', 'sending', 'done', 'cancelled')
    STATUS_CHOICES = [(STATUS_DRAFT, 'Qoralama'), (STATUS_SCHEDULED, 'Rejalashtirilgan'),
                      (STATUS_SENDING, 'Yuborilmoqda'), (STATUS_DONE, 'Yuborildi'), (STATUS_CANCELLED, 'Bekor qilindi')]

    title = models.CharField('Nomi (ichki)', max_length=120)
    text_uz = models.TextField("Matn (o'zbekcha)", max_length=500)
    text_ru = models.TextField('Matn (ruscha)', max_length=500, blank=True, help_text="Bo'sh bo'lsa — o'zbekcha")
    link = models.CharField('Havola', max_length=200, blank=True, help_text="Masalan: /narxlar/ yoki to'liq URL")
    promo = models.ForeignKey('payments.PromoCode', on_delete=models.SET_NULL, null=True, blank=True,
                              verbose_name='Promo-kod', help_text="Matn oxiriga kod qo'shiladi")
    audience = models.CharField('Kimga', max_length=12, choices=AUDIENCE_CHOICES, default=AUDIENCE_CUSTOMERS)
    category = models.ForeignKey('masters.Category', on_delete=models.SET_NULL, null=True, blank=True,
                                 verbose_name="Yo'nalish", help_text="«Tanlangan yo'nalish» auditoriyasi uchun")
    inactive_days = models.PositiveSmallIntegerField('Necha kundan beri buyurtma yo\'q', default=60)
    use_push = models.BooleanField('Brauzer bildirishnomasi', default=True)
    use_telegram = models.BooleanField('Telegram', default=True)
    use_sms = models.BooleanField('SMS (pullik)', default=False)
    status = models.CharField('Holat', max_length=10, choices=STATUS_CHOICES, default=STATUS_DRAFT)
    scheduled_at = models.DateTimeField('Yuborish vaqti', null=True, blank=True)
    sent = models.PositiveIntegerField('Yuborildi', default=0)
    failed = models.PositiveIntegerField('Yetkazilmadi', default=0)
    skipped = models.PositiveIntegerField("Kanal yo'q", default=0)
    created_at = models.DateTimeField('Yaratilgan', auto_now_add=True)
    finished_at = models.DateTimeField('Tugagan', null=True, blank=True)

    class Meta:
        verbose_name = 'Xabarnoma (kampaniya)'
        verbose_name_plural = 'Xabarnomalar (kampaniyalar)'
        ordering = ['-created_at']

    def __str__(self):
        return self.title


class CampaignDelivery(models.Model):
    campaign = models.ForeignKey(Campaign, on_delete=models.CASCADE, related_name='deliveries')
    recipient = models.CharField('Qabul qiluvchi', max_length=30)   # telefon yoki «m<usta id>»
    channel = models.CharField('Kanal', max_length=10, blank=True)
    ok = models.BooleanField('Yetkazildi', default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [('campaign', 'recipient')]


class NpsResponse(models.Model):
    """«Bizni do'stingizga tavsiya qilasizmi?» (0–10). NPS = 9–10 foizi − 0–6 foizi."""

    order = models.OneToOneField(ServiceRequest, on_delete=models.CASCADE, related_name='nps',
                                 verbose_name='Buyurtma')
    score = models.PositiveSmallIntegerField('Baho (0–10)')
    comment = models.TextField('Izoh', max_length=1000, blank=True)
    followed_up = models.BooleanField("Bog'lanildi", default=False,
                                      help_text="Norozi mijoz bilan gaplashib, muammo hal qilinganda belgilang")
    created_at = models.DateTimeField('Vaqt', auto_now_add=True)

    class Meta:
        verbose_name = 'NPS javobi'
        verbose_name_plural = 'NPS javoblari'
        ordering = ['-created_at']

    def __str__(self):
        return f'#{self.order_id}: {self.score}'

    @property
    def group(self):
        return 'promoter' if self.score >= 9 else 'passive' if self.score >= 7 else 'detractor'


class SupportThread(models.Model):
    """Saytdagi «Yordam» vidjeti orqali operator bilan yozishma (repair_service/support.py)."""

    token = models.UUIDField('Kalit', default=uuid.uuid4, unique=True, editable=False)
    name = models.CharField('Ism', max_length=100, blank=True)
    phone = models.CharField('Telefon', max_length=20, blank=True)
    master = models.ForeignKey('masters.Master', on_delete=models.SET_NULL, null=True, blank=True,
                               related_name='support_threads', verbose_name='Usta')
    page = models.CharField('Qaysi sahifadan', max_length=200, blank=True)
    is_closed = models.BooleanField('Yopilgan', default=False)
    created_at = models.DateTimeField('Boshlangan', auto_now_add=True)
    last_message_at = models.DateTimeField('Oxirgi xabar', default=timezone.now, db_index=True)

    class Meta:
        verbose_name = 'Yordam suhbati'
        verbose_name_plural = 'Yordam suhbatlari'
        ordering = ['-last_message_at']

    def __str__(self):
        return f'#{self.pk} {self.name or self.phone or "mehmon"}'


class SupportMessage(models.Model):
    thread = models.ForeignKey(SupportThread, on_delete=models.CASCADE, related_name='messages')
    from_staff = models.BooleanField('Operatordan', default=False)
    staff = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    text = models.TextField('Xabar', max_length=1000)
    created_at = models.DateTimeField(default=timezone.now)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['created_at', 'id']


class Experiment(models.Model):
    """A/B test (repair_service/experiments.py). Shablonda: {% ab 'kalit' as v %}."""

    key = models.SlugField('Kalit', unique=True, help_text="Shablondagi {% ab '…' %} bilan bir xil")
    name = models.CharField('Nomi', max_length=120)
    description = models.TextField('Nimani tekshiramiz', blank=True)
    variants = models.CharField('Variantlar', max_length=60, default='a,b',
                                help_text="Vergul bilan; birinchisi — hozirgi (nazorat) varianti")
    is_active = models.BooleanField('Faol', default=False)
    started_at = models.DateTimeField('Boshlangan', null=True, blank=True)
    winner = models.CharField("G'olib (qo'llangan)", max_length=20, blank=True,
                              help_text="To'ldirilsa — test to'xtaydi va hamma shu variantni ko'radi")

    class Meta:
        verbose_name = 'A/B test'
        verbose_name_plural = 'A/B testlar'

    def __str__(self):
        return self.name

    @property
    def variant_list(self):
        return [v.strip() for v in self.variants.split(',') if v.strip()] or ['a']


class ExperimentExposure(models.Model):
    experiment = models.ForeignKey(Experiment, on_delete=models.CASCADE, related_name='exposures')
    visitor = models.CharField(max_length=32)
    variant = models.CharField(max_length=20)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        unique_together = [('experiment', 'visitor')]


class AnalyticsEvent(models.Model):
    """Yengil tahlil hodisasi (shaxsiy ma'lumotsiz): tashrif, forma boshlandi, ariza."""

    PAGE_VIEW, FORM_START, REQUEST, MASTER_SIGNUP = 'page_view', 'form_start', 'request', 'master_signup'
    NAME_CHOICES = [(PAGE_VIEW, 'Sahifa ochildi'), (FORM_START, "Forma to'ldirish boshlandi"), (REQUEST, 'Ariza'),
                    (MASTER_SIGNUP, "Usta ro'yxatdan o'tdi")]

    name = models.CharField('Hodisa', max_length=20, choices=NAME_CHOICES, db_index=True)
    visitor = models.CharField('Tashrifchi (tasodifiy ID)', max_length=32, db_index=True)
    path = models.CharField('Sahifa', max_length=200)
    source = models.CharField('Manba', max_length=60, blank=True, db_index=True)
    medium = models.CharField('Kanal', max_length=60, blank=True)
    campaign = models.CharField('Kampaniya', max_length=100, blank=True)
    landing_path = models.CharField('Kirish sahifasi', max_length=200, blank=True)
    created_at = models.DateTimeField('Vaqt', default=timezone.now, db_index=True)

    class Meta:
        verbose_name = 'Tahlil hodisasi'
        verbose_name_plural = 'Tahlil hodisalari'


def _photo_path(instance, filename):
    # Tasodifiy nom: rasm manzilini taxmin qilib bo'lmasin
    return f'orders/{instance.order_id}/{uuid.uuid4().hex}.jpg'


def _thumb_path(instance, filename):
    return f'orders/{instance.order_id}/thumb_{uuid.uuid4().hex}.jpg'


class OrderPhoto(models.Model):
    """Buyurtma rasmi: mijozning muammo rasmi yoki ustaning "oldin/keyin" rasmlari.

    Yuklashda EXIF (GPS joylashuv, telefon modeli) o'chiriladi — repair_service/photos.py.
    """

    KIND_PROBLEM = 'problem'
    KIND_BEFORE = 'before'
    KIND_AFTER = 'after'
    KIND_CHOICES = [
        (KIND_PROBLEM, _('Muammo')),
        (KIND_BEFORE, _('Oldin')),
        (KIND_AFTER, _('Keyin')),
    ]

    order = models.ForeignKey(ServiceRequest, on_delete=models.CASCADE, related_name='photos', verbose_name='Buyurtma')
    kind = models.CharField('Turi', max_length=10, choices=KIND_CHOICES)
    uploaded_by = models.CharField('Kim yukladi', max_length=10, choices=OrderEvent.ACTOR_CHOICES)
    image = models.ImageField('Rasm', upload_to=_photo_path)
    thumbnail = models.ImageField('Kichik nusxa', upload_to=_thumb_path, blank=True)
    caption = models.CharField('Izoh', max_length=200, blank=True)
    is_hidden = models.BooleanField(
        'Portfoliodan yashirilgan', default=False,
        help_text="Admin moderatsiyasi: nomaqbul rasm portfolioda ko'rinmaydi (buyurtmada qoladi)",
    )
    created_at = models.DateTimeField('Yuklangan', auto_now_add=True)

    class Meta:
        verbose_name = 'Buyurtma rasmi'
        verbose_name_plural = 'Buyurtma rasmlari'
        ordering = ['created_at']

    def __str__(self):
        return f'#{self.order_id} {self.get_kind_display()}'



class WarrantyClaim(models.Model):
    """Kafolat bo'yicha murojaat: tasdiqlangan ish kafolat muddati ichida yana buzilsa.

    Qoidalar — repair_service/warranty.py da.
    """

    STATUS_OPEN = 'open'            # ustaga yuborildi
    STATUS_FIXED = 'fixed'          # usta "tuzatdim" dedi — mijoz javobi kutilmoqda
    STATUS_RESOLVED = 'resolved'    # mijoz tasdiqladi
    STATUS_ESCALATED = 'escalated'  # administrator ko'rib chiqadi
    STATUS_REJECTED = 'rejected'    # administrator rad etdi (kafolat holati emas)
    STATUS_COMPENSATED = 'compensated'  # platforma kompensatsiya to'ladi
    STATUS_CHOICES = [
        (STATUS_OPEN, _('Ustaga yuborildi')),
        (STATUS_FIXED, _('Usta tuzatdi')),
        (STATUS_RESOLVED, _('Hal bo\'ldi')),
        (STATUS_ESCALATED, _('Administratorda')),
        (STATUS_REJECTED, _('Rad etildi')),
        (STATUS_COMPENSATED, _('Kompensatsiya to\'landi')),
    ]
    ACTIVE_STATUSES = (STATUS_OPEN, STATUS_FIXED, STATUS_ESCALATED)

    order = models.ForeignKey(ServiceRequest, on_delete=models.CASCADE, related_name='warranty_claims',
                              verbose_name='Buyurtma')
    description = models.TextField('Muammo tavsifi', max_length=2000)
    status = models.CharField('Holat', max_length=20, choices=STATUS_CHOICES, default=STATUS_OPEN)
    master_note = models.TextField('Usta izohi', blank=True)
    resolution = models.TextField('Administrator xulosasi', blank=True,
                                  help_text='Mijozga ko\'rinadi (rad etish yoki kompensatsiya sababi).')
    compensation = models.DecimalField("Kompensatsiya (so'm)", max_digits=12, decimal_places=2,
                                       null=True, blank=True)
    created_at = models.DateTimeField('Yaratilgan', default=timezone.now)
    updated_at = models.DateTimeField('Yangilangan', auto_now=True)
    closed_at = models.DateTimeField('Yopilgan', null=True, blank=True)

    class Meta:
        verbose_name = 'Kafolat murojaati'
        verbose_name_plural = 'Kafolat murojaatlari'
        ordering = ['-created_at']

    def __str__(self):
        return f'Kafolat #{self.pk} (buyurtma #{self.order_id})'

    @property
    def is_active(self):
        return self.status in self.ACTIVE_STATUSES


class Service(models.Model):
    """Narxlar katalogidagi xizmat: "Kran almashtirish — 80 000 so'm".

    Platforma narxi — mijoz oldindan biladi. Usta joyida boshqa narx aytishi
    mumkin, lekin katalogdan 20% dan ko'p farq qilsa sababini yozishi shart va
    mijoz farqni ko'radi (payments.forms / QuoteForm).
    """

    PRICE_FIXED = 'fixed'
    PRICE_FROM = 'from'
    PRICE_TYPE_CHOICES = [
        (PRICE_FIXED, _("Qat'iy narx")),
        (PRICE_FROM, _('...dan (minimal narx)')),
    ]

    UNIT_SERVICE = 'service'
    UNIT_CHOICES = [
        (UNIT_SERVICE, _('xizmat')),
        ('piece', _('dona')),
        ('meter', _('metr')),
        ('sqm', _('m²')),
        ('point', _('nuqta')),
        ('hour', _('soat')),
    ]

    category = models.ForeignKey(
        'masters.Category', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='services', verbose_name="Yo'nalish",
    )
    name = models.CharField('Xizmat nomi', max_length=200)
    name_ru = models.CharField('Xizmat nomi (ruscha)', max_length=200, blank=True)
    description = models.TextField('Tavsif', blank=True)
    description_ru = models.TextField('Tavsif (ruscha)', blank=True)
    includes = models.TextField(
        'Narxga nima kiradi', blank=True,
        help_text="Har bir qator — alohida band. Masalan: «Eski kranni yechish», «Germetik»",
    )
    includes_ru = models.TextField('Narxga nima kiradi (ruscha)', blank=True)
    price_from = models.DecimalField(
        'Narx', max_digits=10, decimal_places=2, default=0,
        help_text="0 bo'lsa saytda «Bepul» deb ko'rsatiladi",
    )
    price_type = models.CharField('Narx turi', max_length=10, choices=PRICE_TYPE_CHOICES, default=PRICE_FROM)
    unit = models.CharField('Birlik', max_length=10, choices=UNIT_CHOICES, default=UNIT_SERVICE)
    duration_minutes = models.PositiveIntegerField(
        'Taxminiy vaqt (daqiqa)', null=True, blank=True, help_text="Mijozga «~1 soat» ko'rinishida chiqadi",
    )
    warranty_days = models.PositiveSmallIntegerField(
        'Kafolat (kun)', null=True, blank=True,
        help_text="Bo'sh — umumiy muddat (WARRANTY_DAYS). 0 — bu xizmatga kafolat berilmaydi.",
    )
    is_popular = models.BooleanField('Ommabop', default=False, help_text="Bosh sahifada ko'rsatiladi")
    is_active = models.BooleanField('Faol', default=True)
    order = models.IntegerField("Ko'rsatish tartibi", default=0)

    class Meta:
        verbose_name = 'Katalogdagi xizmat'
        verbose_name_plural = 'Narxlar katalogi'
        ordering = ['order', 'name']

    def __str__(self):
        return self.name

    @property
    def is_free(self):
        return not self.price_from

    @property
    def is_per_unit(self):
        return self.unit != self.UNIT_SERVICE

    def includes_list(self, lang=None):
        text = self.includes_ru if (lang or '').startswith('ru') and self.includes_ru else self.includes
        return [line.strip(' •-') for line in text.splitlines() if line.strip(' •-')]

    def estimate(self, quantity=1):
        return self.price_from * max(int(quantity or 1), 1)


class Testimonial(models.Model):
    """Admin qo'lda kiritadigan sharhlar.

    Diqqat: bular tekshirilmagan. Saytda faqat ustalar uchun haqiqiy baholar
    (masters.Review) bo'lmaganda zaxira sifatida ko'rsatiladi.
    """

    client_name = models.CharField('Mijoz ismi', max_length=100)
    text = models.TextField('Sharh matni')
    rating = models.IntegerField('Reyting', default=5, choices=[(i, i) for i in range(1, 6)])
    is_published = models.BooleanField('Nashr qilingan', default=True)
    created_at = models.DateTimeField('Yaratilgan sana', default=timezone.now)

    class Meta:
        verbose_name = 'Sharh (qo\'lda)'
        verbose_name_plural = "Sharhlar (qo'lda)"
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.client_name}dan sharh ({self.rating}/5)"


class Brand(models.Model):
    """Texnika brendlari modeli"""

    name = models.CharField('Brend nomi', max_length=100)
    logo = models.ImageField('Logo', upload_to='brands/', blank=True)
    is_active = models.BooleanField('Faol', default=True)
    order = models.IntegerField("Ko'rsatish tartibi", default=0)

    class Meta:
        verbose_name = 'Brend'
        verbose_name_plural = 'Brendlar'
        ordering = ['order', 'name']

    def __str__(self):
        return self.name
