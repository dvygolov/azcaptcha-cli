# Error codes

`errorId` comes back in the JSON body. AZcaptcha answers auth/parameter problems with an
HTTP 4xx status **and** a JSON body, so the CLI maps the body, not the status.

| errorId | errorCode | Meaning | Charged | CLI exit |
|---|---|---|---|---|
| 0 | OK | Success | — | 0 |
| 1 | ERROR_KEY_DOES_NOT_EXIST | Invalid API key | no | 3 |
| 2 | ERROR_NO_SLOT_AVAILABLE | No workers available, retry shortly | no | 7 |
| 10 | ERROR_ZERO_BALANCE | Balance is zero | no | 4 |
| 12 | ERROR_CAPTCHA_UNSOLVABLE | Solver could not solve it | **no** | 9 |
| 14 | ERROR_BAD_PARAMETERS | Missing/invalid parameters | no | 6 |
| 16 | ERROR_IMAGE_TYPE_NOT_SUPPORTED | Unsupported image format | no | 6 |
| 17 | ERROR_TOO_BIG_CAPTCHA_FILESIZE | Image too large | no | 6 |
| 20 | ERROR_TASK_NOT_SUPPORTED | Task type not supported | no | 6 |
| 21 | ERROR_IP_NOT_ALLOWED | IP not whitelisted for the key | no | 3 |
| 22 | ERROR_PROXY_NOT_AUTHORIZED | Proxy rejected the connection | no | 6 |
| 31 | ERROR_RECAPTCHA_INVALID_SITEKEY | Invalid reCAPTCHA/hCaptcha sitekey | no | 6 |
| 33 | ERROR_TOKEN_EXPIRED | Token expired before use | no | 5 |
| 55 | ERROR_TASK_ABSENT | taskId not found / expired | no | 5 |
| 99 | ERROR_TIMEOUT | Task exceeded the maximum solve time | no | 7 |

## CLI exit codes

| Code | Meaning |
|---|---|
| 0 | success |
| 1 | generic API error |
| 2 | local usage / configuration error |
| 3 | account / key / IP authorization error |
| 4 | zero balance |
| 5 | task id gone (or token expired) |
| 6 | bad parameters / unsupported type / proxy rejected |
| 7 | no workers or wait timeout |
| 8 | network / transport error |
| 9 | captcha unsolvable |

Offline lookup: `azcaptcha errors --search PROXY`.
