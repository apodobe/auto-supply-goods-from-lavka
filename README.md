# Lavka autopilot

Автозаказ расходников из **Яндекс Лавки** по whitelist: карточки → корзина → guards → оплата → Telegram.

> Неофициальный клиент web-API ([`yandex-lavka-mcp`](https://pypi.org/project/yandex-lavka-mcp/)). Может нарушать ToS Яндекса. По умолчанию `dry_run: true` — деньги не списываются.

## Возможности

- Whitelist с фиксированными `product_id` + `slug` (без fuzzy на подтверждённых позициях)
- `enabled: false` — временно исключить позицию (остатки дома)
- Чередование `alternate_group` (макароны, nemoloko и т.д.)
- Guards: `max_order_total`, `max_unit_price`, только whitelist в корзине
- Проверка адреса доставки перед оплатой
- Праздничные паузы (`holidays.yaml`) + `reconcile` после праздника
- Dry-run / live, Telegram-алерты, systemd timer

## Быстрый старт

```bash
git clone <your-repo-url> lavka-autopilot && cd lavka-autopilot
python3 -m venv .venv && source .venv/bin/activate
pip install -e .
cp config.example.yaml config.yaml
cp whitelist.example.yaml whitelist.yaml   # заполните product_id и slug
cp .env.example .env                       # опционально: Telegram
```

### 1. Куки сессии

Chrome → `lavka.yandex.ru` → DevTools → Network → Cookie header:

```bash
python scripts/import_cookies.py --header 'Session_id=...; yandexuid=...; L=...'
```

Файл сессии: `~/.config/yandex-lavka-mcp/config.json` (chmod 600).

### 2. Адрес

```bash
python -m src.cli use-address --label "Дом"
python -m src.cli status
```

Заполните `address` в `config.yaml` (рекомендуется `address_id` + street/house/flat).

### 3. Dry-run

```bash
python -m src.cli once --dry-run
```

### 4. Live

1. `dry_run: false` в `config.yaml` (или флаг `--live`)
2. Проверьте адрес и сумму в отчёте
3. Не открывайте приложение Лавки параллельно

```bash
python -m src.cli once --live
```

## Whitelist

См. [`whitelist.example.yaml`](whitelist.example.yaml). Поля:

| Поле | Назначение |
|------|------------|
| `product_id`, `slug` | Фиксированная карточка Лавки |
| `qty` | Количество за доставку |
| `max_unit_price` | Лимит цены за единицу |
| `enabled` | `false` — пропустить позицию |
| `alternate_group` | Чередование (см. `rotation.yaml`) |

## Деплой на VPS

```bash
./deploy/deploy.sh user@your-vps
```

На сервере (не в git): cookies, `.env`, `config.yaml`. См. [`SECURITY.md`](SECURITY.md).

Таймер: `lavka-autopilot.timer` (воскресенье 11:00 MSK) — включайте вручную после проверки dry-run.

## Команды

| Команда | Описание |
|---------|----------|
| `python -m src.cli status` | сессия, адрес, заказы |
| `python -m src.cli smoke [query]` | поиск |
| `python -m src.cli use-address --label …` | закрепить адрес |
| `python -m src.cli once [--dry-run\|--live]` | полный пайплайн |
| `python -m src.cli reconcile --season <id>` | снять праздничную паузу |

## Тесты

```bash
pytest
```

## Лицензия

MIT — см. [LICENSE](LICENSE).

## Риски

- Нет публичного buyer-API; сессия = ваш аккаунт
- API может сломаться; куки протухают
- Защита: dry-run по умолчанию, whitelist, лимиты суммы и цены
