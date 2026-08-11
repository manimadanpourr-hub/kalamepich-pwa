# نصب کلم‌پیچ روی سرور بسیار ضعیف

این نسخه برای Debian/antiX مینیمال، رم ۵۱۲ مگابایت و یک پردازندهٔ قدیمی طراحی شده است.
Docker، PostgreSQL و Node.js لازم نیستند.

## نصب

```bash
git clone https://github.com/manimadanpourr-hub/kalamepich-pwa.git
cd kalamepich-pwa
sudo sh selfhost/install.sh
```

پس از نصب، این آدرس باید پاسخ JSON بدهد:

```bash
curl http://127.0.0.1:8080/api/online
```

## مشاهدهٔ وضعیت

```bash
sv status /etc/service/kalm-pich /etc/service/kalm-pich-web
tail -n 100 /var/log/kalm-pich/current
free -h
```

## انتشار آپدیت بازی

```bash
cd ~/kalamepich-pwa
git pull --ff-only
sudo sh selfhost/install.sh
```

اسکریپت، راز و دیتابیس موجود را حفظ می‌کند.

## اینترنت موبایل و CGNAT

در Cloudflare یک Tunnel بسازید و Public Hostname آن را به این سرویس متصل کنید:

```text
http://localhost:8080
```

پورت ۳۰۰۰ را روی مودم یا فایروال باز نکنید. API فقط روی
`127.0.0.1:3000` گوش می‌دهد و Caddy درخواست‌ها را به آن می‌رساند.

## دیتابیس و پشتیبان

```text
/var/lib/kalm-pich/game.db
/var/backups/kalm-pich/
```

هر روز یک پشتیبان سازگار با SQLite ساخته می‌شود و نسخه‌های بیشتر از ۱۴ روز
به‌صورت خودکار پاک می‌شوند. برای اطمینان، بکاپ را گاهی به دستگاه دیگری منتقل کنید.

اجرای دستی بکاپ:

```bash
sudo systemctl start kalm-pich-backup.service
sudo systemctl status kalm-pich-backup.service --no-pager
```

## حالت IP عمومی

اگر به‌جای Tunnel، IP عمومی و دامنه دارید، در فایل
`selfhost/Caddyfile.public-ip` نام `game.example.com` را عوض کنید و آن را روی
`/etc/caddy/Caddyfile` قرار دهید. سپس:

```bash
sudo caddy validate --config /etc/caddy/Caddyfile
sudo systemctl reload caddy
```
