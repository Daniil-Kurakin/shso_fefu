# shso_fefu — сайт Штаба студенческих отрядов ДВФУ

Python 3.12 · Django 5.2 LTS · PostgreSQL 16 и Redis для локальной разработки · MySQL для ISPmanager · Django-Q2 · TypeScript/Tailwind.
Документы проекта: ТЗ v1.0 и план работ (в корне не хранятся, лежат у заказчика).

## Что нужно на Windows

1. **WSL2** (откройте PowerShell от администратора: `wsl --install`, затем перезагрузка).
2. **Docker Desktop** (включите «Use the WSL 2 based engine»).
3. **Git for Windows** и **VS Code** (расширения предложит поставить сам VS Code из `.vscode/extensions.json`).

Python и Node на Windows ставить не нужно: всё работает в контейнерах.

> Совет: клонируйте репозиторий в файловую систему WSL (например `\\wsl$\Ubuntu\home\<вы>\shso_fefu`) — контейнеры работают заметно быстрее, чем на диске `C:`. На `C:` тоже заработает.

## Первый запуск

```powershell
git clone https://github.com/Daniil-Kurakin/shso_fefu.git
cd shso_fefu
copy .env.example .env
docker compose up --build
```

Миграции применяются при запуске. Сайт: http://localhost:8000 (перенаправит на `/ru/`), проверка живости: http://localhost:8000/healthz.

Чтобы наполнить чистую локальную базу опубликованным публичным содержимым, выполните после запуска:

```powershell
docker compose exec web python manage.py loaddata apps/core/fixtures/published_content.json
```

В снимок входят 19 отрядов, направления, открытые вакансии, события, опубликованные статьи, FAQ и глоссарий. Профили, состав отрядов, личные контакты, заявки и загруженные пользователями файлы не включены.

Создать владельца (суперпользователя):

```powershell
docker compose exec web python manage.py createsuperuser
```

Админ-панель: http://localhost:8000/ru/admin/

## Ежедневные команды

| Что | Команда |
| --- | --- |
| Запустить | `docker compose up` |
| Остановить | `docker compose down` (данные БД сохраняются; `down -v` удалит и их) |
| Тесты | `docker compose run --rm web pytest` |
| Линтер | `docker compose run --rm web ruff check .` |
| Автоформат | `docker compose run --rm web ruff format .` |
| Новая миграция | `docker compose run --rm web python manage.py makemigrations` |
| Строки для перевода | `docker compose run --rm web python manage.py makemessages -l en` |
| Оболочка Django | `docker compose exec web python manage.py shell` |

`pre-commit` (проверки при каждом коммите) удобнее поставить один раз локально: `pip install pre-commit` и `pre-commit install`. Это необязательно, CI проверяет то же самое.

## Структура

```
config/            настройки (base / dev / test / prod), urls, wsgi/asgi
apps/core          главная, расписания и общие компоненты
apps/accounts      пользователи, профили и системные роли
apps/squads        отряды, членство и переходы
apps/news          публикации и новостные карточки
apps/vacancies     вакансии и отклики
apps/events        календарь и карточки событий
apps/requests      заявки на помещения и пропуска
apps/content       статьи, FAQ, глоссарий и страницы сайта
templates/         общие шаблоны
static/            статика проекта
```

## Правила работы

- Ветка `main` защищена, работа идёт в ветках `feature/…`, `fix/…`, слияние через Pull Request после зелёного CI и ревью.
- Коммиты в стиле Conventional Commits: `feat: …`, `fix: …`, `docs: …`, `chore: …`, `test: …`.
- Любое изменение моделей сопровождается миграцией. Права доступа и процессы согласования не сливаются без автотестов.
- Реальные персональные данные в разработке не используются.
- Секреты только в `.env` (он в `.gitignore`) или переменных окружения сервера.

Локальная разработка использует PostgreSQL и Redis из Docker Compose. На ISPmanager приложение запускается через Passenger с MySQL; настройка описана в `DEPLOY-ISPMANAGER.md`. Не переносите в GitHub базу, `.env`, резервные копии или каталог `media/`.

Рекомендуемые настройки GitHub: Settings → Branches → защитить `main` (требовать PR и прохождение проверок `lint` и `test`).
## Сборка интерфейса

Docker собирает интерфейс автоматически. При запуске Django напрямую установите
Node.js 22.12+ и выполните `npm ci` и `npm run build` из корня проекта.
Повторите сборку после изменений в HTML, CSS или скриптах. Django раздаёт
результат через staticfiles, а `collectstatic` включает его в боевую статику.

HTML находится в шаблонах Django, стили в `static/css/` и `frontend/tailwind.css`,
скрипты в `frontend/` и `static/js/`. TypeScript проверяется перед сборкой,
Vite собирает скрипты, а Tailwind CLI генерирует CSS из классов в исходниках.

После сборки проверки форм можно запустить через Playwright. При первом запуске
установите Chromium командой `npx playwright install chromium`, затем выполните
`npm run test:frontend`.
