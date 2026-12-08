# Error codes

## Read `errorCode`, not `errorId`

Verified against the live API (2026-12-08): AZcaptcha returns **`errorId: 1`** for several
unrelated failures — bad key, zero balance, and others — and puts the real reason into the
`errorCode` string. So:

- `errorCode` decides what happened and what the CLI exit code is.
- `errorId` is only a fallback for codes this CLI does not know.
- Both key failures and billing failures arrive with **HTTP 401 plus a JSON body**, so the
  CLI parses the body instead of treating 401 as a transport error.

Observed responses:

```json
{"errorId":1,"errorCode":"ERROR_KEY_DOES_NOT_EXIST"}   # HTTP 401, wrong/absent key
{"errorId":1,"errorCode":"ERROR_ZERO_BALANCE"}         # HTTP 401, account has no money
{"errorId":0,"balance":0}                              # getBalance works with the same key
```

## Codes

| errorCode | Meaning | Charged | CLI exit |
|---|---|---|---|
| OK | success | — | 0 |
| ERROR_KEY_DOES_NOT_EXIST | invalid API key | no | 3 |
| ERROR_IP_NOT_ALLOWED | IP not whitelisted for the key | no | 3 |
| ERROR_ZERO_BALANCE | balance is zero | no | 4 |
| ERROR_TASK_ABSENT | taskId not found / expired | no | 5 |
| ERROR_TOKEN_EXPIRED | token expired before use | no | 5 |
| ERROR_BAD_PARAMETERS | missing/invalid parameters | no | 6 |
| ERROR_IMAGE_TYPE_NOT_SUPPORTED | unsupported image format | no | 6 |
| ERROR_TOO_BIG_CAPTCHA_FILESIZE | image too large | no | 6 |
| ERROR_TASK_NOT_SUPPORTED | task type not supported | no | 6 |
| ERROR_PROXY_NOT_AUTHORIZED | proxy rejected the connection | no | 6 |
| ERROR_RECAPTCHA_INVALID_SITEKEY | invalid sitekey | no | 6 |
| ERROR_NO_SLOT_AVAILABLE | no workers available, retry shortly | no | 7 |
| ERROR_TIMEOUT | task exceeded the maximum solve time | no | 7 |
| ERROR_CAPTCHA_UNSOLVABLE | solver could not solve it | **no** | 9 |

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
