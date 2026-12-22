# .env dan BITTA qiymatni o'qish (backup.sh va restore_check.sh ulaydi).
# «source .env» ishlatilmaydi: qo'shtirnoqsiz bo'sh joyli qiymat (SITE_ADDRESS=Toshkent shahar) uni
# to'xtatadi va .env ichidagi matn buyruq sifatida bajarilib ketishi mumkin.
env_get() {   # env_get KALIT FAYL
    [ -f "$2" ] || return 0
    sed -n "s/^[[:space:]]*$1[[:space:]]*=[[:space:]]*//p" "$2" | head -n 1 | tr -d '\r' \
        | sed -e 's/[[:space:]]*$//' -e 's/^"\(.*\)"$/\1/' -e "s/^'\(.*\)'\$/\1/"
}
