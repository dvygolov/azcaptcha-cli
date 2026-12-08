# hCaptcha через AZcaptcha

Скилл для агентов: решать hCaptcha (и заодно Turnstile / reCAPTCHA / картинки) через API
AZcaptcha с помощью CLI `azcaptcha`. Только стандартная библиотека Python, ставить нечего.

## Зачем отдельный провайдер под hCaptcha

Большинство популярных сервисов hCaptcha не продают: в публичных прайсах и доках её нет у
Anti-Captcha, CapMonster Cloud, CapSolver, SolveCaptcha, NopeCHA, NextCaptcha,
DeathByCaptcha. AZcaptcha её поддерживает: `HCaptchaTaskProxyless`, `HCaptchaTask`
(через свой прокси), `isEnterprise` и `enterprisePayload.rqdata`.

Ограничение AZcaptcha: распознавания **картинок** hCaptcha (сеток «выберите велосипеды»)
нет — только токены. Для картинок hCaptcha нужен провайдер с `HCaptchaClassification`.

## Быстрый старт

```bash
export AZCAPTCHA_API_KEY=...          # или azcaptcha config init и вписать в .env

azcaptcha balance                     # проверка ключа, денег не стоит
azcaptcha hcaptcha --website-url https://target.tld/login \
                   --website-key 10000000-ffff-ffff-ffff-000000000001 --wait
```

Ответ — JSON с `solution.gRecaptchaResponse` (да, поле называется так же, как у reCAPTCHA).
Для скриптов:

```bash
azcaptcha hcaptcha --website-url https://t.tld --website-key KEY --wait \
  --jq solution.gRecaptchaResponse
```

## hCaptcha: что важно

- **Proxyless vs свой прокси.** Без `--proxy` уходит `HCaptchaTaskProxyless` и токен
  минтится с IP фермы. С `--proxy` уходит `HCaptchaTask`: токен генерируется с твоего IP,
  и это часто единственный способ, когда у сайта включён строгий score/гео-фильтр.
- **Enterprise.** `--enterprise` ставит `isEnterprise: true` (тарифицируется отдельно,
  дороже). Если виджет рендерится как `hcaptcha.render({rqdata})` — передай блоб через
  `--rqdata`; он уйдёт в `enterprisePayload.rqdata`.
- **`--user-agent` обязателен на практике.** Проверено на живом ключе: без правдоподобного UA
  hCaptcha-задачи возвращают `ERROR_CAPTCHA_UNSOLVABLE` подряд, с UA целевого браузера —
  решаются. Передавай UA той сессии, в которую будешь подставлять токен:
  `--user-agent "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:159.0) Gecko/20100101 Firefox/159.0"`.
- Стабильность: на скрытых (checkbox-invisible) виджетах часть попыток честно отваливается
  `ERROR_CAPTCHA_UNSOLVABLE` — движок так и отвечает, деньги за это не списываются. Закладывай
  ретраи (2–3 попытки), а не одну.
- Типовой результат: `{"errorId":0,"status":"ready","solution":{"gRecaptchaResponse":"P1_..."},"cost":"0.0015"}`.
  Реальное время решения на живом ключе — 35–40 с.
- Токен живёт минуты. Подставляй его сразу и не переиспользуй: сервер валидирует токен один раз.

## Как найти параметры на странице

- `website-key` = атрибут `data-sitekey` у `.h-captcha`/`#h-captcha`, либо первый аргумент
  `hcaptcha.render(el, {sitekey})`. Имеет вид UUID (`10000000-ffff-...`).
- `website-url` = полный URL страницы с виджетом, без якоря.
- `rqdata` ищи в вызове `hcaptcha.render` или в `window.hcaptcha` конфиге; часто это JWT.

## Работа с формами

- Подставляй токен в скрытое поле `h-captcha-response` (и, если есть, `g-recaptcha-response`),
  затем буди виджет: `hcaptcha.getResponse()` должен вернуть твой токен.
- Если форма сама делает `execute()`/`getResponse()` — вставляй токен **после** рендера
  виджета, иначе он перезапишется пустым значением.
- Invisible/Enterprise-виджеты часто требуют именно `HCaptchaTask` (с прокси), пока сессия
  браузера идёт через тот же IP.

## Другие типы

- `turnstile`, `recaptcha-v2`, `recaptcha-v2-enterprise`, `recaptcha-v3`,
  `recaptcha-v3-enterprise`, `friendly`, `mtcaptcha`, `altcha`, `pow`, `cloudflare`, `aws-waf`.
- `cloudflare` не требует sitekey: отдаёт `cf_clearance`-куки для страницы «Just a moment».
- Картинки: `image --file captcha.png`, сетки: `grid --file grid.png --textinstructions "buses"`.
- Всё остальное (FunCaptcha, GeeTest и т.д.) — через `create --type TYPE --param k=v`.
- Офлайн-справочники: `azcaptcha task-types`, `azcaptcha errors`, `azcaptcha queues`.

## Деньги и лимиты

- `ERROR_CAPTCHA_UNSOLVABLE` (12) **не списывается**; `ERROR_BAD_PARAMETERS` (14),
  `ERROR_TASK_NOT_SUPPORTED` (20), `ERROR_TIMEOUT` (99) — тоже.
- `ERROR_NO_SLOT_AVAILABLE` (2) — очередь перегружена: подожди и повтори, не долби в цикле.
- hCaptcha: $1.50 за 1000 (Enterprise $1.80), только pay-as-you-go — подписки её не покрывают.

## Правила и безопасность

- Не печатай, не логируй и не коммить ключ; для диагностики есть `azcaptcha config show`
  (ключ маскируется).
- Токены и куки — короткоживущие секреты: не отправляй их третьим сторонам.
- `report-bad` — жалоба на плохое решение с запросом рефанда; не злоупотребляй, иначе
  аккаунт могут ограничить.

## Ссылки

- [references/task-types.md](references/task-types.md) — типы задач, поля, поля решения.
- [references/api-methods.md](references/api-methods.md) — методы JSON API и классического `in.php`.
- [references/errors.md](references/errors.md) — коды ошибок и коды выхода CLI.
