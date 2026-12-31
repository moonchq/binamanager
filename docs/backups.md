# Резервные копии

Запускайте ежедневно из каталога установки через системный планировщик. Образ содержит клиент PostgreSQL 15. Для более нового сервера используйте соответствующий или более новый pg_dump.

```sh
docker compose run --rm --no-deps bot python -m bot.backup
```

При прямом запуске с PostgreSQL выполните `python -m bot.backup`. Пароль передаётся дочернему процессу через окружение. Архив custom format проверяется чтением pg_restore, публикуется с режимом 0600 в BACKUP_DIR и ротируется по BACKUP_KEEP (по умолчанию семь). CLI PostgreSQL не отправляет файл в Telegram. Для старого режима SQLite отдельно проверьте BACKUP_TO_TELEGRAM. В Compose каталог data находится на томе backups. Скопируйте архив в защищённое внешнее хранилище. Сам архив не зашифрован. Ключи храните отдельно.

Проверка на отдельном сервере с настроенной аутентификацией libpq и новой пустой базой. Укажите путь к выбранной копии в ARCHIVE.

```sh
createdb bina_restore
pg_restore --exit-on-error --no-owner --dbname=bina_restore "$ARCHIVE"
psql -d bina_restore -c 'SELECT version_num FROM alembic_version'
psql -d bina_restore -c 'SELECT count(*),sum(balance) FROM wallets'
psql -d bina_restore -c 'SELECT count(*),sum(amount) FROM luna_tx'
```

Сверьте значения с источником на момент снимка. Проверьте Alembic, группы и персональных ботов с исходным ключом, сохраняя изоляцию от рабочих обновлений Telegram. Отслеживайте код выхода и дату последнего успешного архива.
