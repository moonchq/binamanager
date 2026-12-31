#!/usr/bin/env bash
# Установка и обновление бота на VPS (Ubuntu 24.04 / Debian 13).
#
# Первый запуск — спросит токен и ваш Telegram ID, поставит бота как службу
# systemd (автозапуск после перезагрузки, перезапуск при падении).
# Повторный запуск — обновит код из GitHub и перезапустит бота; .env и база
# data/bot.db не трогаются. Ставит и ежедневную резервную копию базы (таймер systemd).
#
#   curl -fsSL https://raw.githubusercontent.com/moonchq/binamanager/main/deploy/install.sh | sudo bash
set -euo pipefail

REPO="https://github.com/moonchq/binamanager.git"
DIR="/opt/bina"
USER_NAME="bina"
SERVICE="bina"

[ "$(id -u)" -eq 0 ] || { echo "Запустите от root: sudo bash install.sh"; exit 1; }

echo "==> Пакеты"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq git python3 python3-venv ffmpeg postgresql-client >/dev/null

python3 -c 'import sys; sys.exit(sys.version_info < (3, 12))' || {
  echo "Нужен Python 3.12+, а здесь $(python3 -V). Переустановите сервер на Ubuntu 24.04."; exit 1; }

id "$USER_NAME" >/dev/null 2>&1 || useradd --system --home "$DIR" --shell /usr/sbin/nologin "$USER_NAME"

echo "==> Код"
if [ -d "$DIR/.git" ]; then
  git -c safe.directory="$DIR" -C "$DIR" pull --ff-only -q
else
  git clone -q "$REPO" "$DIR"
fi
mkdir -p "$DIR/data"

echo "==> Зависимости"
[ -x "$DIR/.venv/bin/python" ] || python3 -m venv "$DIR/.venv"
"$DIR/.venv/bin/pip" install -q --upgrade pip
"$DIR/.venv/bin/pip" install -q -r "$DIR/requirements.txt"

if [ ! -f "$DIR/.env" ]; then
  echo "==> Настройка"
  (umask 077
  "$DIR/.venv/bin/python" - "$DIR" <<'PYTHON'
import getpass
import re
import sys
from pathlib import Path
from secrets import token_urlsafe

root = Path(sys.argv[1])
token = getpass.getpass("Токен бота от @BotFather: ").strip()
if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+",token):
    raise SystemExit("Проверьте формат токена")
with open("/dev/tty") as terminal:
    print("Telegram ID разработчика: ", end="", flush=True)
    owner = terminal.readline().strip()
if not owner.isdecimal() or int(owner) < 1:
    raise SystemExit("Проверьте Telegram ID")
settings = (root / ".env.example").read_text()
for key, value in {"BOT_TOKEN":token, "DEV_ID":owner, "OWNER_IDS":owner,
                   "BOT_TOKEN_CIPHER_KEY":token_urlsafe(48)}.items():
    settings = re.sub(f"^{key}=$", f"{key}={value}", settings, flags=re.MULTILINE)
with (root/".env").open("x") as env:
    env.write(settings)
PYTHON
  )
  echo "Сохраните отдельную защищённую копию BOT_TOKEN_CIPHER_KEY из .env."
fi
chmod 600 "$DIR/.env"
chown -R "$USER_NAME:$USER_NAME" "$DIR"

echo "==> Служба"
cat >/etc/systemd/system/$SERVICE.service <<EOF
[Unit]
Description=Bina Telegram bot
After=network-online.target
Wants=network-online.target

[Service]
User=$USER_NAME
WorkingDirectory=$DIR
ExecStart=$DIR/.venv/bin/python -m bot
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF

echo "==> Резервная копия раз в сутки"
cat >/etc/systemd/system/$SERVICE-backup.service <<EOF
[Unit]
Description=Bina: резервная копия базы

[Service]
Type=oneshot
User=$USER_NAME
WorkingDirectory=$DIR
ExecStart=$DIR/.venv/bin/python -m bot.backup
EOF
cat >/etc/systemd/system/$SERVICE-backup.timer <<EOF
[Unit]
Description=Bina: резервная копия базы раз в сутки

[Timer]
OnCalendar=*-*-* 04:00:00
RandomizedDelaySec=20min
Persistent=true

[Install]
WantedBy=timers.target
EOF

systemctl daemon-reload
systemctl enable -q "$SERVICE"
systemctl enable -q --now "$SERVICE-backup.timer"
systemctl restart "$SERVICE"
sleep 4

if systemctl is-active -q "$SERVICE"; then
  echo
  echo "Готово: бот работает. Логи: journalctl -u $SERVICE -f"
  echo "Резервная копия — каждый день около 04:00 в BACKUP_DIR (по умолчанию $DIR/data/backups)."
  echo "Сделать копию сейчас: systemctl start $SERVICE-backup"
else
  echo
  echo "Бот не запустился. Последние строки лога:"
  journalctl -u "$SERVICE" -n 30 --no-pager
  exit 1
fi
