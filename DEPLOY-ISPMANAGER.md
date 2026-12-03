# Запуск на виртуальном хостинге Рег.ру

В ISPmanager выберите Python 3.12 и включите CGI для домена. Настройте HTTPS
до переключения сайта. Для приложения выделите отдельную БД MySQL 8 и пользователя
с правами только на неё. Оставьте MySQL доступным лишь внутри хостинга.

1. Соберите фронтенд командами `npm ci` и `npm run build`. Перенесите исходники
   проекта и `frontend/dist` в `~/shso/app` вне общедоступного каталога сайта.
2. Создайте `~/shso/.venv` командой
   `/opt/python/python-3.12/bin/python -m venv ~/shso/.venv`. Экспортируйте зависимости
   с `uv export --locked --no-dev --extra mysql --no-editable --format requirements-txt`,
   затем установите их в виртуальное окружение через `pip install --require-hashes -r requirements.txt`.
3. Создайте `~/shso/environment.json` с правами `0600`. Укажите строковые значения
   `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS`,
   `DJANGO_DB_ENGINE=mysql`, `MYSQL_DB`, `MYSQL_USER`, `MYSQL_PASSWORD` и, если нужно, `MYSQL_HOST`.
   Для подтверждения регистрации настройте SMTP через переменные почты из `.env.prod.example`.
4. Используя Python из `~/shso/.venv`, запустите из каталога приложения
   `manage.py migrate --noinput`, `manage.py createcachetable` и
   `manage.py collectstatic --noinput`. Для каждой команды укажите
   `--settings=config.settings.ispmanager`.
5. Настройте ежедневный запуск `manage.py purge_expired_passes --settings=config.settings.ispmanager`
   из планировщика ISPmanager. Укажите абсолютные пути к Python и `manage.py`.
6. Сохраните резервную копию текущего каталога сайта и перенесите в корень домена
   `scripts/passenger_wsgi.py`. Исходники, реквизиты и каталог с загруженными
   файлами оставьте вне корня домена. Passenger загружает Django, WhiteNoise
   обслуживает собранную статику. Создайте `.restart-app` в корне домена,
   чтобы перезапустить приложение.

Проверьте `/healthz`, страницу входа и загрузку статики через HTTPS. Если запуск
не удался, восстановите предыдущую точку входа и перезапустите Passenger.
