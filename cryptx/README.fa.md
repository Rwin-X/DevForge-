# cryptx

ابزار رمزنگاری **کاملاً خط‌فرمانی** و سریع برای **فایل، پوشه، pipe و متن**.
دو الگوریتم معروف، حالت رمزعبور، حالت هیبریدی RSA و یک vault رمزشده برای ذخیره‌ی کلیدها؛ فقط با یک وابستگی ([`cryptography`](https://cryptography.io)).

[English README](README.md)

## قابلیت‌ها

- **دو الگوریتم**: AES-256-GCM (پیش‌فرض) و ChaCha20-Poly1305 (با `-c chacha`)
- **سه روش محافظت**: رمزعبور (scrypt)، کلید ۲۵۶ بیتی (ذخیره در vault یا فایل)، و RSA-OAEP هیبریدی (رمزنگاری با کلید عمومی)
- **استریمی**: قطعه‌های ۱ مگابایتی، مصرف حافظه ثابت، صدها مگابایت در ثانیه؛ مناسب فایل چندگیگابایتی
- **ضد دستکاری**: هر قطعه احراز هویت می‌شود؛ جابه‌جایی، برش، اضافه‌کردن و تغییر header شناسایی می‌شود
- **Vault رمزشده**: همه‌ی کلیدها (حتی نام‌ها) در یک فایل با master password
- **امن به‌صورت پیش‌فرض**: خروجی اتمیک (با رمز اشتباه فایل ناقص نمی‌ماند)، بازنویسی بدون `-f` ممکن نیست
- پوشه (خودکار tar.gz)، stdin/stdout، توکن متنی base64، و دستورهای `info`، `hash`، `genpass`

## نصب

```bash
pip install .
cryptx --help
```

پایتون ۳.۹ به بالا؛ لینوکس، مک و ویندوز.

### تک‌فایلی (بدون نصب)

فایل `cryptx_standalone.py` در ریشه‌ی پروژه کل ابزار در یک فایل است:

```bash
pip install cryptography
python cryptx_standalone.py --help
```

این فایل با `python packaging/make_single_file.py` از `src/cryptx/` ساخته می‌شود (اگر قدیمی باشد CI خطا می‌دهد). کد را در `src/` تغییر دهید و دوباره بسازید.

### فایل اجرایی مستقل (بدون نیاز به پایتون)

- **ویندوز**: روی `build_windows.bat` دوبار کلیک کنید (یک بار به Python 3.9+ نیاز دارد) و `dist\cryptx.exe` ساخته می‌شود.
- **همه‌ی سیستم‌عامل‌ها**: یک tag مثل `v1.0.0` بزنید؛ workflow با نام *Build binaries* فایل‌های لینوکس، مک و ویندوز را به Release اضافه می‌کند.

باینری‌ها امضای دیجیتال ندارند و بار اول SmartScreen یا Gatekeeper هشدار می‌دهد.

## شروع سریع

```bash
cryptx enc secret.pdf            # رمز می‌پرسد -> secret.pdf.cryx
cryptx dec secret.pdf.cryx

cryptx enc photos/               # پوشه -> photos.tar.gz.cryx
cryptx enc -c chacha big.iso     # ChaCha20-Poly1305
cryptx enc --rm notes.txt        # بعد از موفقیت فایل اصلی پاک می‌شود

cryptx enc -t "سلام"             # توکن base64 چاپ می‌کند
cryptx dec -t "TOKEN..."
```

### کلیدهای ذخیره‌شده

```bash
cryptx keys gen work                 # کلید ۲۵۶ بیتی (اولین بار vault ساخته می‌شود)
cryptx enc -k work report.docx
cryptx dec -k work report.docx.cryx

cryptx keys gen alice -t rsa         # جفت‌کلید RSA
cryptx keys export alice --public -o alice.pub.pem
cryptx enc -K alice.pub.pem contract.pdf     # هر کسی می‌تواند برای alice رمز کند
cryptx dec -k alice contract.pdf.cryx        # فقط alice می‌تواند باز کند

cryptx keys list | show | export | import | delete | passwd | path
```

مسیر vault: `~/.cryptx/vault.cryx` (با `CRYPTX_HOME` قابل تغییر).
**از آن بکاپ بگیرید و master password را فراموش نکنید؛ بازیابی ندارد.**

### ابزارهای دیگر

```bash
cryptx info file.cryx          # الگوریتم، حالت و پارامترها (بدون نیاز به کلید)
cryptx hash -a blake2b file
cryptx genpass -l 28 -n 3
```

## گزینه‌ها

| گزینه | معنی |
|---|---|
| `-p` | پرسیدن رمز (پیش‌فرض) |
| `-P FILE` | خواندن رمز از فایل |
| `-k NAME` | کلید ذخیره‌شده در vault |
| `-K FILE` | فایل کلید (۳۲ بایت raw/hex/base64) یا PEM |
| `-c aes\|chacha` | الگوریتم (فقط رمزنگاری) |
| `-a` | خروجی base64 |
| `-o FILE` | مسیر خروجی (`-` یعنی stdout) |
| `-f` | بازنویسی خروجی موجود |
| `--rm` | حذف فایل مبدأ (حذف معمولی، نه پاک‌سازی امن) |
| `-q` | بدون پیام |

متغیرهای محیطی برای اتوماسیون: `CRYPTX_PASSWORD`، `CRYPTX_MASTER_PASSWORD`، `CRYPTX_HOME`.

## نکات امنیتی

- رمزگشایی **به فایل** اتمیک است؛ اگر احراز هویت شکست بخورد چیزی باقی نمی‌ماند. در رمزگشایی **به stdout** هر قطعه فقط بعد از تایید خودش چاپ می‌شود، اما قطعه‌های قبلی ممکن است چاپ شده باشند.
- حالت `--armor` و `--text` داده را در حافظه نگه می‌دارد؛ برای فایل بزرگ از حالت باینری استفاده کنید.
- اندازه‌ی تقریبی فایل، الگوریتم و پارامترهای KDF مخفی نیستند.
- این ابزار ممیزی امنیتی مستقل نشده است؛ فقط از primitiveهای معتبر `cryptography` استفاده می‌کند، ولی برای داده‌های حیاتی حتماً بازبینی شود.

## توسعه

```bash
pip install -e ".[dev]"
pytest -q
```

## لایسنس

MIT
