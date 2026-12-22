from django.contrib import admin, messages
from django.contrib.auth.admin import GroupAdmin as BaseGroupAdmin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.models import Group, User
from django.utils.html import format_html
from unfold.admin import ModelAdmin, TabularInline
from unfold.decorators import action, display
from unfold.forms import AdminPasswordChangeForm, UserChangeForm, UserCreationForm

from payments.admin import MilestoneInline

from django.db import transaction

from . import workflow
from .customer_notify import notify_master_new_order
from . import warranty
from . import marketing
from . import experiments
from .models import Brand, Campaign, Experiment, NpsResponse, MarketingConsent, OrderEvent, OrderMessage, OrderPhoto, Service, ServiceRequest, Testimonial, WarrantyClaim
from .phone import format_phone

admin.site.site_header = 'TechService boshqaruv paneli'
admin.site.site_title = 'TechService admin'
admin.site.index_title = 'Boshqaruv paneli'

STATUS_COLORS = {
    'Yaratildi': 'info',
    'Qabul qilindi': 'primary',
    'Joyida': 'warning',
    'Ishda': 'warning',
    'Bajarildi': 'success',
    'Tasdiqlandi': 'success',
    'Bekor qilindi': 'default',
    'Nizo': 'danger',
}


class OrderPhotoInline(TabularInline):
    model = OrderPhoto
    extra = 0
    fields = ['preview', 'kind', 'uploaded_by', 'caption', 'is_hidden', 'created_at']
    readonly_fields = ['preview', 'kind', 'uploaded_by', 'caption', 'created_at']
    verbose_name_plural = 'Rasmlar (nizoda dalil)'

    def has_add_permission(self, request, obj=None):
        return False

    @display(description='Rasm')
    def preview(self, obj):
        thumb = obj.thumbnail or obj.image
        return format_html('<a href="{}" target="_blank"><img src="{}" style="height:64px;border-radius:6px"></a>',
                           obj.image.url, thumb.url) if thumb else '—'


class OrderMessageInline(TabularInline):
    model = OrderMessage
    extra = 0
    can_delete = False
    fields = ['created_at', 'sender', 'text', 'read_at']
    readonly_fields = fields
    verbose_name_plural = 'Yozishma (mijoz ↔ usta)'

    def has_add_permission(self, request, obj=None):
        return False


class OrderEventInline(TabularInline):
    model = OrderEvent
    extra = 0
    can_delete = False
    fields = ['created_at', 'status', 'actor', 'note']
    readonly_fields = fields
    verbose_name_plural = 'Buyurtma tarixi (timeline)'

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(ServiceRequest)
class ServiceRequestAdmin(ModelAdmin):
    list_display = ['id', 'client', 'phone_display', 'category', 'master', 'status_badge', 'created_at']
    list_display_links = ['id', 'client']
    list_filter = ['status', 'category', 'source', 'created_at']
    list_filter_submit = True
    search_fields = ['name', 'phone', 'email', 'address', 'problem_description', 'master__full_name']
    readonly_fields = ['created_at', 'updated_at', 'consent', 'review_link']
    autocomplete_fields = ['master', 'catalog_item']
    date_hierarchy = 'created_at'
    list_per_page = 25
    actions = ['mark_cancelled']
    inlines = [MilestoneInline, OrderPhotoInline, OrderMessageInline, OrderEventInline]

    fieldsets = [
        ("Mijoz", {'fields': ['name', 'phone', 'email', 'address', 'consent']}),
        ("Buyurtma", {'fields': ['category', 'master', ('catalog_item', 'quantity'), 'problem_description',
                                 'appliance_type', 'brand']}),
        ("Kelish vaqti", {'fields': [('preferred_date', 'preferred_slot'), 'visit_at']}),
        ("Holat va izohlar", {'fields': ['status', 'admin_notes', 'review_link']}),
        ("Tashkilot (yuridik shaxs)", {'fields': ['company_name', 'company_inn', 'company_address'],
                                       'classes': ['collapse']}),
        ("Manba", {'fields': [('source', 'medium'), ('campaign', 'landing_path')], 'classes': ['collapse']}),
        ("Tizim ma'lumotlari", {'fields': ['created_at', 'updated_at'], 'classes': ['collapse']}),
    ]

    def get_queryset(self, request):
        return super().get_queryset(request).select_related('category', 'master')

    @display(description='Mijoz', ordering='name', header=True)
    def client(self, obj):
        return obj.name, obj.address or (obj.problem_description[:60] if obj.problem_description else '')

    @display(description='Telefon', ordering='phone')
    def phone_display(self, obj):
        return format_html('<a href="tel:{}">{}</a>', obj.phone, format_phone(obj.phone))

    @display(description='Holat', ordering='status', label=STATUS_COLORS)
    def status_badge(self, obj):
        return obj.get_status_display()

    @display(description='Baho havolasi')
    def review_link(self, obj):
        if hasattr(obj, 'review'):
            return format_html('✅ Mijoz baho qoldirgan: ★ {}', obj.review.overall)
        if not obj.can_be_reviewed:
            return "Usta 'Bajarildi' deganidan keyin paydo bo'ladi"
        return format_html(
            '<a href="{0}" target="_blank" rel="noopener">{0}</a><br>'
            '<small>Shu havolani mijozga yuboring (SMS/Telegram) — u ustani baholaydi.</small>',
            obj.get_review_url(),
        )

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        # Admin holatni o'zgartirsa ham timeline'da ko'rinsin
        if change and 'status' in form.changed_data:
            workflow.admin_set_status(obj, obj.status, note=f'{request.user}')
        # Admin ustani biriktirsa — usta xabar oladi (avval xabar bormasdi)
        if obj.master_id and 'master' in form.changed_data:
            transaction.on_commit(lambda: notify_master_new_order(obj))

    @action(permissions=['change'], description="Tanlanganlarni bekor qilish", icon='cancel')
    def mark_cancelled(self, request, queryset):
        count = 0
        for order in queryset.exclude(status__in=[ServiceRequest.STATUS_CONFIRMED, ServiceRequest.STATUS_CANCELLED]):
            order.status = ServiceRequest.STATUS_CANCELLED
            order.save(update_fields=['status', 'updated_at'])
            workflow.admin_set_status(order, order.status, note=f'{request.user}')
            count += 1
        messages.success(request, f'{count} ta buyurtma bekor qilindi.')


@admin.register(Service)
class ServiceAdmin(ModelAdmin):
    list_display = ['name', 'category', 'price_display', 'duration_minutes', 'is_popular', 'is_active', 'order']
    list_filter = ['is_active', 'is_popular', 'category', 'price_type']
    search_fields = ['name', 'name_ru', 'description']
    list_editable = ['is_popular', 'is_active', 'order']
    fieldsets = [
        (None, {'fields': ['category', 'name', 'description', 'includes']}),
        ('Narx', {'fields': [('price_from', 'price_type', 'unit'), 'duration_minutes', 'warranty_days']}),
        ('Ruscha', {'fields': ['name_ru', 'description_ru', 'includes_ru'], 'classes': ['collapse']}),
        ('Ko\'rinish', {'fields': ['is_popular', 'is_active', 'order']}),
    ]

    @display(description='Narx', ordering='price_from')
    def price_display(self, obj):
        if not obj.price_from:
            return 'Bepul'
        text = f"{obj.price_from:,.0f}".replace(',', ' ') + " so'm"
        if obj.price_type == obj.PRICE_FROM:
            text += 'dan'
        if obj.is_per_unit:
            text += f' / {obj.get_unit_display()}'
        return text


@admin.register(OrderPhoto)
class OrderPhotoAdmin(ModelAdmin):
    """Portfolio moderatsiyasi: nomaqbul rasmni saytdan yashirish (buyurtmada dalil sifatida qoladi)."""

    list_display = ['preview', 'order', 'kind', 'uploaded_by', 'master', 'in_portfolio', 'is_hidden', 'created_at']
    list_filter = ['kind', 'uploaded_by', 'is_hidden', 'created_at']
    list_editable = ['is_hidden']
    search_fields = ['order__id', 'order__master__full_name', 'caption']
    readonly_fields = ['order', 'kind', 'uploaded_by', 'image', 'thumbnail', 'created_at']
    list_per_page = 40

    def has_add_permission(self, request):
        return False

    @display(description='Rasm')
    def preview(self, obj):
        thumb = obj.thumbnail or obj.image
        return format_html('<img src="{}" style="height:56px;border-radius:6px">', thumb.url) if thumb else '—'

    @display(description='Usta')
    def master(self, obj):
        return obj.order.master or '—'

    @display(description='Portfolioda', boolean=True)
    def in_portfolio(self, obj):
        return (obj.order.status == ServiceRequest.STATUS_CONFIRMED and obj.order.photos_in_portfolio
                and obj.kind != OrderPhoto.KIND_PROBLEM and not obj.is_hidden)


@admin.register(WarrantyClaim)
class WarrantyClaimAdmin(ModelAdmin):
    """Kafolat murojaatlari. "Administratorda" holatidagilar qaror kutmoqda."""

    list_display = ['id', 'order', 'master', 'status_badge', 'compensation', 'created_at']
    list_filter = ['status', 'created_at']
    list_filter_submit = True
    search_fields = ['order__id', 'order__name', 'order__phone', 'order__master__full_name', 'description']
    readonly_fields = ['order', 'description', 'master_note', 'paid_info', 'created_at', 'updated_at', 'closed_at']
    fieldsets = [
        ('Murojaat', {'fields': ['order', 'description', 'master_note', 'created_at']}),
        ('Qaror', {
            'fields': ['status', 'resolution', 'compensation', 'paid_info', 'closed_at'],
            'description': "Rad etish — sababini yozing. Kompensatsiya — faqat platforma orqali to'langan "
                           "buyurtmaga; pulni mijozga qo'lda o'tkazasiz, bu yerda qayd qilinadi.",
        }),
    ]

    def has_add_permission(self, request):
        return False

    def get_queryset(self, request):
        return super().get_queryset(request).select_related('order', 'order__master')

    @display(description='Usta')
    def master(self, obj):
        return obj.order.master or '—'

    @display(description='Holat', ordering='status', label={
        'Ustaga yuborildi': 'info', 'Usta tuzatdi': 'warning', "Hal bo'ldi": 'success',
        'Administratorda': 'danger', 'Rad etildi': 'default', "Kompensatsiya to'landi": 'success'})
    def status_badge(self, obj):
        return obj.get_status_display()

    @display(description="Platforma orqali to'langan")
    def paid_info(self, obj):
        paid = warranty.paid_online(obj.order)
        limit = warranty.max_compensation(obj.order)
        return f"{paid:,.0f} so'm · kompensatsiya chegarasi: {limit:,.0f} so'm".replace(',', ' ')

    def save_model(self, request, obj, form, change):
        if 'status' not in form.changed_data:
            # Faqat izoh tahrirlangan
            obj.save(update_fields=['resolution', 'updated_at'])
            return
        final = (WarrantyClaim.STATUS_REJECTED, WarrantyClaim.STATUS_COMPENSATED, WarrantyClaim.STATUS_RESOLVED)
        if obj.status not in final:
            messages.error(request, "Administrator faqat yopuvchi qaror qabul qiladi: rad etish, kompensatsiya "
                                    "yoki «Hal bo'ldi». O'zgarish saqlanmadi.")
            return
        try:
            warranty.admin_decide(obj, obj.status, obj.resolution, obj.compensation)
        except warranty.WarrantyError as error:
            messages.error(request, f"Saqlanmadi: {error}")


@admin.register(Testimonial)
class TestimonialAdmin(ModelAdmin):
    list_display = ['client_name', 'star_rating', 'is_published', 'created_at']
    list_filter = ['is_published', 'rating', 'created_at']
    search_fields = ['client_name', 'text']
    list_editable = ['is_published']

    @display(description='Reyting', ordering='rating')
    def star_rating(self, obj):
        return '★' * obj.rating + '☆' * (5 - obj.rating)


@admin.register(Brand)
class BrandAdmin(ModelAdmin):
    list_display = ['name', 'logo_preview', 'is_active', 'order']
    list_filter = ['is_active']
    search_fields = ['name']
    list_editable = ['is_active', 'order']

    @display(description='Logo')
    def logo_preview(self, obj):
        if obj.logo:
            return format_html('<img src="{}" style="height:32px;width:auto;object-fit:contain">', obj.logo.url)
        return '—'


# Foydalanuvchilar va guruhlar ham yangi dizaynda ko'rinishi uchun qayta ro'yxatdan o'tkazamiz
admin.site.unregister(User)
admin.site.unregister(Group)


@admin.register(User)
class UserAdmin(BaseUserAdmin, ModelAdmin):
    form = UserChangeForm
    add_form = UserCreationForm
    change_password_form = AdminPasswordChangeForm


@admin.register(Group)
class GroupAdmin(BaseGroupAdmin, ModelAdmin):
    pass


@admin.register(MarketingConsent)
class MarketingConsentAdmin(ModelAdmin):
    list_display = ['phone', 'language', 'source', 'consented_at', 'unsubscribed_at']
    list_filter = ['language', 'source', ('unsubscribed_at', admin.EmptyFieldListFilter)]
    search_fields = ['phone']
    readonly_fields = ['phone', 'token', 'source', 'consented_at', 'unsubscribed_at']

    def has_add_permission(self, request):
        return False   # rozilikni faqat mijozning o'zi beradi


@admin.register(Campaign)
class CampaignAdmin(ModelAdmin):
    """Aksiya va yangiliklar. «Rejalashtirish» dan keyin cron partiyalab yuboradi."""

    list_display = ['title', 'audience', 'status', 'scheduled_at', 'sent', 'failed', 'skipped']
    list_filter = ['status', 'audience']
    readonly_fields = ['status', 'sent', 'failed', 'skipped', 'finished_at', 'audience_preview', 'preview']
    autocomplete_fields = []
    actions = ['schedule', 'cancel']
    fieldsets = [
        (None, {'fields': ['title', 'text_uz', 'text_ru', 'link', 'promo']}),
        ('Kimga', {'fields': ['audience', 'category', 'inactive_days', 'audience_preview'],
                   'description': "Mijozlarga faqat rozilik berganlarga yuboriladi; har xabarda obunani bekor "
                                  "qilish havolasi bo'ladi."}),
        ('Kanallar', {'fields': [('use_push', 'use_telegram', 'use_sms')],
                      'description': "Har bir qabul qiluvchiga bitta xabar — eng arzon mavjud kanal orqali "
                                     "(bildirishnoma → Telegram → SMS). SMS reklama matni Eskiz'da alohida "
                                     "tasdiqlangan bo'lishi kerak."}),
        ('Yuborish', {'fields': ['scheduled_at', 'status', ('sent', 'failed', 'skipped'), 'finished_at', 'preview']}),
    ]

    @display(description='Qabul qiluvchilar soni')
    def audience_preview(self, obj):
        return marketing.audience_size(obj) if obj.pk else '— (saqlagandan keyin)'

    @display(description="Xabar ko'rinishi")
    def preview(self, obj):
        if not obj.pk:
            return '—'
        return format_html('<pre style="white-space:pre-wrap">{}</pre>',
                           marketing.compose(obj, 'uz', 'https://…/obuna/bekor/…'))

    @action(permissions=['change'], description='Rejalashtirish (yuborishni boshlash)', icon='send')
    def schedule(self, request, queryset):
        from django.utils import timezone
        count = 0
        for campaign in queryset.filter(status=Campaign.STATUS_DRAFT):
            campaign.status = Campaign.STATUS_SCHEDULED
            campaign.scheduled_at = campaign.scheduled_at or timezone.now()
            campaign.save(update_fields=['status', 'scheduled_at'])
            count += 1
        messages.success(request, f"{count} ta xabarnoma navbatga qo'yildi. Cron (process_orders) "
                                  "har soatda partiyalab yuboradi, faqat ruxsat etilgan soatlarda.")

    @action(permissions=['change'], description='Bekor qilish', icon='cancel')
    def cancel(self, request, queryset):
        updated = queryset.exclude(status=Campaign.STATUS_DONE).update(status=Campaign.STATUS_CANCELLED)
        messages.info(request, f'{updated} ta xabarnoma bekor qilindi.')


@admin.register(Experiment)
class ExperimentAdmin(ModelAdmin):
    """A/B testlar. Natija: ariza yuborganlar ulushi, nazorat variantiga nisbatan."""

    list_display = ['name', 'key', 'variants', 'is_active', 'winner', 'started_at']
    list_editable = ['is_active']
    readonly_fields = ['started_at', 'results_table']
    fields = ['name', 'key', 'description', 'variants', 'is_active', 'winner', 'started_at', 'results_table']

    def save_model(self, request, obj, form, change):
        from django.core.cache import cache
        from django.utils import timezone
        if obj.is_active and not obj.started_at:
            obj.started_at = timezone.now()
        super().save_model(request, obj, form, change)
        cache.delete(f'experiment:{obj.key}')

    @display(description='Natijalar')
    def results_table(self, obj):
        if not obj.pk:
            return '—'
        rows = experiments.results(obj)
        html = ['<table style="border-collapse:collapse;width:100%"><tr style="text-align:left">'
                '<th>Variant</th><th>Tashrifchilar</th><th>Forma</th><th>Ariza</th><th>Ariza %</th>'
                '<th>Farq</th><th>p</th></tr>']
        for r in rows:
            sig = ''
            if 'p_value' in r:
                sig = ('✅ ahamiyatli' if r['significant'] else 'hali aniq emas') if r['p_value'] is not None else '—'
            html.append(format_html(
                '<tr style="border-top:1px solid rgba(127,127,127,.2)"><td><strong>{}</strong></td><td>{}</td>'
                '<td>{}</td><td>{}</td><td>{}</td><td>{}</td><td>{} {}</td></tr>',
                r['variant'], r['visitors'], r['starts'], r['requests'],
                '—' if r['request_rate'] is None else f"{r['request_rate']}%",
                f"{r['lift']:+}%" if r.get('lift') is not None else '—', r.get('p_value', ''), sig))
        html.append('</table><p style="font-size:12px;opacity:.7">Har variantda kamida 100 tashrifchi va p &lt; 0.05 '
                    "bo'lsa — farq tasodif emas. G'olibni «G'olib» maydoniga yozing.</p>")
        from django.utils.safestring import mark_safe
        return mark_safe(''.join(str(h) for h in html))   # qatorlar format_html bilan qochirilgan


@admin.register(NpsResponse)
class NpsResponseAdmin(ModelAdmin):
    list_display = ['order', 'score_badge', 'comment_short', 'followed_up', 'created_at']
    list_filter = ['followed_up', 'score', 'created_at']
    list_editable = ['followed_up']
    search_fields = ['order__id', 'order__phone', 'comment']
    readonly_fields = ['order', 'score', 'comment', 'created_at']

    def has_add_permission(self, request):
        return False

    @display(description='Baho', ordering='score', label={'Tavsiya qiladi': 'success', 'Neytral': 'warning',
                                                           'Norozi': 'danger'})
    def score_badge(self, obj):
        return {'promoter': 'Tavsiya qiladi', 'passive': 'Neytral', 'detractor': 'Norozi'}[obj.group]

    @display(description='Izoh')
    def comment_short(self, obj):
        return (obj.comment[:80] + '…') if len(obj.comment) > 80 else obj.comment or '—'
