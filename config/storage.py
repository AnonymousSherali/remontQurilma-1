"""Statik fayllar: nomida xesh (app.3f2a1c.css) — deploy'dan keyin brauzer eski CSS/JS'ni ishlatmaydi,
fayllar esa 1 yil keshlanadi."""

from whitenoise.storage import CompressedManifestStaticFilesStorage


class StaticStorage(CompressedManifestStaticFilesStorage):
    manifest_strict = False   # ro'yxatda yo'q fayl sahifani 500 qilmasin

    def stored_name(self, name):
        try:
            return super().stored_name(name)
        except ValueError:    # collectstatic qilinmagan (testlar) — oddiy nom
            return name
