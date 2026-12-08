# azcaptcha-cli

**CLI без зависимостей и скилл для агентов к API [AZcaptcha](https://azcaptcha.com).**
Использует только стандартную библиотеку Python — ставить ничего, кроме самого Python, не нужно.

📖 **English version: [README.en.md](README.en.md)**

> 🔑 **Получить API-ключ: <https://azcaptcha.com/register>**
> 📚 Официальная документация API: <https://azcaptcha.com/docs>

Главная задача — **hCaptcha**. Плюс Cloudflare Turnstile, reCAPTCHA v2/v3 (включая
Enterprise), картинки и сетки, FriendlyCaptcha, MTCaptcha, ALTCHA, powCAPTCHA,
Cloudflare Challenge (`cf_clearance`) и Amazon WAF.

---

## Почему AZcaptcha

hCaptcha публично продают всего пара сервисов. У Anti-Captcha, CapMonster Cloud, CapSolver,
SolveCaptcha, NopeCHA, NextCaptcha и DeathByCaptcha её нет ни в прайсе, ни в документации —
это проверяется за минуту по их страницам «supported captcha types». AZcaptcha её
поддерживает: `HCaptchaTaskProxyless`, `HCaptchaTask` (через свой прокси), `isEnterprise`
и `enterprisePayload.rqdata`.

Цена на момент публикации: **$1.50 за 1000 hCaptcha**, Enterprise — $1.80, только
pay-as-you-go (подписки hCaptcha не покрывают).

Ограничение: распознавания **картинок** hCaptcha (сеток «выберите велосипеды») у AZcaptcha
нет — только токены. Для картинок нужен провайдер с `HCaptchaClassification`.

## Что это

`azcaptcha-cli` — один файл Python (`scripts/azcaptcha.py`), который умеет всё, что умеет
API AZcaptcha: создавать задачи, опрашивать результаты, смотреть баланс и очередь,
жаловаться на плохие решения. В этом же репозитории лежит **скилл для ИИ-агентов**
(`SKILL.md` + `agents/openai.yaml` + `references/`), чтобы агент сам вызывал CLI.

## Установка

Нужен Python 3.8+.

```bash
# Рекомендуется: изолированная установка с консольной командой
pipx install git+https://github.com/dvygolov/azcaptcha-cli

# или через pip
pip install git+https://github.com/dvygolov/azcaptcha-cli

# либо просто склонировать и запускать файл — установка не нужна
git clone https://github.com/dvygolov/azcaptcha-cli
python azcaptcha-cli/scripts/azcaptcha.py --help
```

После `pipx`/`pip` команда называется просто `azcaptcha`.

## Настройка

Зарегистрируйтесь и возьмите ключ в дашборде: **<https://azcaptcha.com/register>**.

```bash
azcaptcha config init          # создаёт файл настроек
# затем впишите ключ, или просто экспортируйте переменную:
export AZCAPTCHA_API_KEY=ваш_ключ      # Windows: setx AZCAPTCHA_API_KEY ...
```

Настройки читаются по порядку: `--api-key` → `AZCAPTCHA_API_KEY` → файл настроек
(`scripts/.env` в клоне репозитория, иначе каталог конфигурации пользователя) → `./.env`.

```bash
azcaptcha config show      # путь и маскированный ключ
azcaptcha config path
```

## Быстрый старт

```bash
# аккаунт
azcaptcha balance
azcaptcha queues
azcaptcha queue --id 18            # 18 = HCaptchaTaskProxyless

# hCaptcha — главное
azcaptcha hcaptcha --website-url https://target.tld/login \
                   --website-key 10000000-ffff-ffff-ffff-000000000001 \
                   --user-agent "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:159.0) Gecko/20100101 Firefox/159.0" \
                   --wait

# hCaptcha Enterprise через свой прокси (токен минтится с твоего IP)
azcaptcha hcaptcha --website-url https://target.tld --website-key UUID \
                   --enterprise --rqdata 'eyJ0eXAi...' \
                   --proxy socks5://user:pass@1.2.3.4:1080 --wait

# только токен, для скриптов
azcaptcha hcaptcha --website-url https://t.tld --website-key UUID --wait \
  --jq solution.gRecaptchaResponse

# картинка и сетка
azcaptcha image --file captcha.png --wait
azcaptcha grid --file grid.png --textinstructions "select all images with buses" --wait

# другие виджеты
azcaptcha turnstile --website-url https://t.tld --website-key 0x4AAAA... --wait
azcaptcha recaptcha-v3 --website-url https://t.tld --website-key KEY --min-score 0.7 --wait
azcaptcha cloudflare --website-url https://t.tld --wait        # cf_clearance, без sitekey

# по task id
azcaptcha result 123456
azcaptcha wait 123456 --wait-timeout 600
```

## Как найти sitekey и rqdata

- **hCaptcha sitekey** — атрибут `data-sitekey` у `.h-captcha`/`#h-captcha` или первый
  аргумент `hcaptcha.render(el, {sitekey})`. Формат — UUID (`10000000-ffff-...`).
- **userAgent** — обязателен на практике: без него hCaptcha-задачи возвращают `ERROR_CAPTCHA_UNSOLVABLE`. Указывай UA той сессии, в которую подставишь токен.
- **rqdata** (Enterprise) — в вызове `hcaptcha.render({rqdata})` или в конфиге виджета;
  обычно это JWT. Без него Enterprise-задачи часто отваливаются по score.
- **website-url** — полный URL страницы с виджетом, без якоря.

## Карта команд

- Аккаунт: `balance`, `queues`, `queue --id N`.
- hCaptcha: `hcaptcha [--enterprise --rqdata --user-agent] [--proxy ...]`.
- Cloudflare: `turnstile`, `cloudflare`.
- Google: `recaptcha-v2 [--invisible]`, `recaptcha-v2-enterprise`, `recaptcha-v3`,
  `recaptcha-v3-enterprise`.
- Прочее: `friendly`, `mtcaptcha`, `altcha`, `pow`, `aws-waf`.
- Картинки: `image`, `grid`.
- Универсально: `create --type T --param k=v` / `--task-json` / `--task-file`;
  `api METHOD --param k=v` — любой метод JSON API; `classic --param k=v` — прямой вызов `in.php`.
- Результаты: `result ID`, `wait ID`, `report-bad ID` (жалоба с рефандом).
- Офлайн-справочники: `task-types [--search ...]`, `errors [--search ...]`, `queues`.
- Служебное: `config init|show|path`, `version`.

У каждой команды есть `--help`. JSON идёт в stdout, локальные ошибки — в stderr.
Глобальные флаги (`--api-key`, `--base-url`, `--env-file`, `--timeout`, `--compact`,
`--jq`, `--verbose`) работают и до, и после подкоманды.

## Коды выхода

| Код | Значение |
|---|---|
| 0 | успех |
| 1 | прочая ошибка API |
| 2 | локальная ошибка / неверный вызов |
| 3 | ключ / IP / авторизация |
| 4 | нулевой баланс |
| 5 | задача пропала или токен истёк |
| 6 | неверные параметры / неподдерживаемый тип / прокси отверг |
| 7 | нет свободных воркеров или таймаут ожидания |
| 8 | сеть / транспорт |
| 9 | капча не решена |

## Деньги

- `ERROR_CAPTCHA_UNSOLVABLE` (12) **не списывается**, как и `14`, `20`, `99`.
- `ERROR_NO_SLOT_AVAILABLE` (2) — очередь перегружена: подожди, не долби в цикле.
- hCaptcha: $1.50 / 1000, Enterprise $1.80 / 1000 (pay-as-you-go).

## Тесты

Полностью офлайновые: поднимают локальную заглушку API, ключ не нужен.

```bash
python -m unittest discover -s tests -v
```

## Скилл для агентов

`SKILL.md` — точка входа, `agents/openai.yaml` — метаданные, `references/` — справочники
по типам задач, методам и ошибкам. Скопируйте каталог в свои skills, и агент будет звать
`azcaptcha` сам.

## Лицензия

MIT.
