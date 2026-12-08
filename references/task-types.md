# Task types

Field names are exactly what goes into `task` in `POST /createTask`. Every `*Task` type
(with proxy) takes `proxyType`, `proxyAddress`, `proxyPort` and optionally `proxyLogin`,
`proxyPassword`; the `*Proxyless` twin takes none.

## hCaptcha (headline)

| Type | Fields | Solution |
|---|---|---|
| `HCaptchaTaskProxyless` | `websiteURL`, `websiteKey`, optional `isEnterprise`, `enterprisePayload.rqdata`, `userAgent` | `solution.gRecaptchaResponse` |
| `HCaptchaTask` | same + proxy fields | `solution.gRecaptchaResponse` |

```bash
azcaptcha hcaptcha --website-url https://x.tld --website-key UUID --wait
azcaptcha hcaptcha --website-url https://x.tld --website-key UUID --enterprise \
  --rqdata 'eyJ0eXAi...' --proxy socks5://user:pass@1.2.3.4:1080 --wait
```

## reCAPTCHA

| Type | Fields |
|---|---|
| `NoCaptchaTaskProxyless` / `RecaptchaV2Task` | `websiteURL`, `websiteKey`, optional `isInvisible` |
| `RecaptchaV2EnterpriseTaskProxyless` / `RecaptchaV2EnterpriseTask` | `websiteURL`, `websiteKey`, `enterprisePayload.s` / `.rqdata` |
| `RecaptchaV3TaskProxyless` / `RecaptchaV3Task` | `websiteURL`, `websiteKey`, `minScore` (0.1–0.9), `pageAction` |
| `RecaptchaV3EnterpriseTaskProxyless` / `RecaptchaV3EnterpriseTask` | same + `enterprisePayload` |

CLI: `recaptcha-v2 [--invisible]`, `recaptcha-v2-enterprise [--s --rqdata]`,
`recaptcha-v3 [--min-score --page-action]`, `recaptcha-v3-enterprise`.

## Cloudflare

| Type | Fields | Solution |
|---|---|---|
| `TurnstileTaskProxyless` / `TurnstileTask` | `websiteURL`, `websiteKey`, optional `action`, `cData` | token |
| `CloudflareChallengeTaskProxyless` / `CloudflareChallengeTask` | `websiteURL` only (no sitekey) | `cf_clearance` cookies + `userAgent` |

CLI: `turnstile --website-url --website-key [--action --cdata] [--proxy]`,
`cloudflare --website-url [--proxy]`.

## Images and grids

| Type | Fields | Solution |
|---|---|---|
| `ImageToTextTask` | `body` (base64, no `data:` prefix), optional `module`, `textinstructions`, `imginstructions`, `phrase`, `case`, `numeric`, `math`, `comment` | `text` |
| `RecaptchaV2GridTask` | `body`, `textinstructions`, optional `rows`, `columns` | cell indices / coordinates |

CLI: `image --file captcha.png [--module azcaptcha_v2 --textinstructions ...]`,
`grid --file grid.png --textinstructions "buses" [--rows 3 --columns 3]`.

## Other widgets

| Type | Fields |
|---|---|
| `FriendlyCaptchaTaskProxyless` | `websiteURL`, `websiteKey`, optional `version` |
| `MtCaptchaTaskProxyless` | `websiteURL`, `websiteKey` |
| `AltchaTask` | `websiteURL`, `challengeURL` + proxy |
| `AltchaTaskProxyless` | `websiteURL`, `challengeJSON` |
| `PowCaptchaTask` | `websiteURL`, optional `websiteKey` (app id), `backend_url`, `context` |
| `FilecryptPowTask` | `websiteURL` + proxy (required) |
| `AwsWafTaskProxyless` / `AwsWafTask` | `websiteURL` (+ proxy) |
| `FunCaptchaTaskProxyless` / `FunCaptchaTask` | `websiteURL`, public key, optional `data` — use `create` |

Anything without a dedicated command goes through:

```bash
azcaptcha create --type FunCaptchaTaskProxyless \
  --param websiteURL=https://x.tld --param websiteKey=PUBLIC_KEY --wait
```

Offline index: `azcaptcha task-types [--search hcaptcha]`.
