# API methods

Base URL: `https://azcaptcha.com`. Two compatible surfaces: JSON API V2 and the classic
form API V1. Same account, same key, same tasks.

## Authentication

- JSON V2: `"clientKey": "<key>"` in the body.
- V1: `key=<key>` form field (or `?key=` query param).

## JSON API V2

### `POST /createTask`

```json
{ "clientKey": "KEY", "task": { "type": "HCaptchaTaskProxyless", "websiteURL": "https://x.tld", "websiteKey": "UUID" } }
```

Optional: `callbackUrl` — AZcaptcha POSTs the finished task there instead of you polling
(the domain must be verified in the dashboard first).

Response: `{"errorId":0,"taskId":123456}`.

### `POST /getTaskResult`

```json
{ "clientKey": "KEY", "taskId": 123456 }
```

`processing` while the task runs, `ready` with `solution` and `cost` when done.
Poll every 3–5 s; don't hammer it.

### `POST /getBalance`

`{"errorId":0,"balance":4.2}` — dollars.

### `POST /getQueueStats`

```json
{ "clientKey": "KEY", "queueId": 18 }
```

Live response (2026-12-08) is per-type, not a single queue:

```json
{"errorId":0,"imageQueue":0,"base64Queue":0,"recaptchaQueue":0,"hcaptchaQueue":0,
 "turnstileQueue":0,"filecryptQueue":0,"imageThreads":0,"recaptchaThreads":7,
 "hcaptchaThreads":0,"turnstileThreads":0,"filecryptThreads":0}
```

`*Queue` is load, `*Threads` is idle capacity. Do not read `hcaptchaThreads: 0` as "no capacity":
hCaptcha tasks still solve while that counter sits at zero — it is not a live worker count. Legacy queue ids still work: 1 image,
2 reCAPTCHA v2 with proxy, 6 reCAPTCHA v2 proxyless, 12 reCAPTCHA v3 proxyless,
18 hCaptcha proxyless, 21 Turnstile proxyless, 22 FunCaptcha proxyless.

### `GET /api/v1/public/modules`

Public list of image-recognition modules (no key). `azcaptcha image --module azcaptcha_v2`.

## Classic API V1 (`/in.php`)

```text
POST /in.php   key=KEY&method=hcaptcha&googlekey=SITEKEY&pageurl=https://x.tld&json=1
POST /in.php   key=KEY&action=getbalance&json=1
POST /res.php  key=KEY&action=get&id=123456&json=1      # POLL
POST /res.php  key=KEY&action=reportbad&id=123456&json=1
```

Разбор по живому ключу (2026-12-08):

- `action=get` и `action=reportbad` — это `res.php`, а не `in.php`. Если отправить их в
  `in.php`, сервер считает это новой задачей и отвечает `ERROR_IMAGE_NOT_FOUND`.
- Для hCaptcha их собственный демо-фронт шлёт `header_acao=1` и при создании задачи, и при
  опросе. Без него задача создаётся (`OK|<id>`), но легко уходит в `ERROR_CAPTCHA_UNSOLVABLE`.
- Без `userAgent` в V2 (`HCaptchaTaskProxyless`) hCaptcha-задачи стабильно не решаются.
  С UA целевого браузера токен приходит за 35–40 с и списывает $0.0015.

`method` aliases: `base64`, `post`, `grid` (`click=recap2` for cell indices, `click=recap`
for pixel coordinates), `userrecaptcha` (`version=v3`), `hcaptcha` (`enterprise=1`),
`funcaptcha`, `turnstile`, `friendlycaptcha`, `mtcaptcha`, `altcha`, `powcaptcha`,
`filecrypt`, `cf_clearance`/`cloudflare`, `aws_waf`/`amazon_waf`.

Other actions: `check_recaptcha_thead`, `check_images_thead`.

Plain-text answers: `OK|<token>`, `CAPCHA_NOT_READY`.

CLI: `azcaptcha classic --param key=...` for raw V1 calls, `azcaptcha report-bad TASK_ID`
for refunds.

## CLI mapping

| CLI | HTTP |
|---|---|
| `azcaptcha balance` | `POST /getBalance` |
| `azcaptcha queue --id 18` | `POST /getQueueStats` |
| `azcaptcha hcaptcha ...` / `turnstile` / `recaptcha-*` / `image` / `grid` / others | `POST /createTask` |
| `azcaptcha result ID` | `POST /getTaskResult` (once) |
| `azcaptcha wait ID` | `POST /getTaskResult` (poll) |
| `azcaptcha api getQueueStats --param queueId=18` | any JSON method |
| `azcaptcha classic --param ...` | `POST /in.php`, а для `action=get`/`reportbad` — `POST /res.php` |
| `azcaptcha report-bad ID` | `POST /res.php action=reportbad` |
