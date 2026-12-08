# azcaptcha-cli

**A dependency-free CLI and agent skill for the [AZcaptcha](https://azcaptcha.com) API.**
Standard library only — nothing to install beyond Python itself.

📖 **Русская версия: [README.md](README.md)**

> 🔑 **Get an API key: <https://azcaptcha.com/register>**
> 📚 Official API docs: <https://azcaptcha.com/docs>

The headline task is **hCaptcha**. Also Cloudflare Turnstile, reCAPTCHA v2/v3 (Enterprise
included), images and grids, FriendlyCaptcha, MTCaptcha, ALTCHA, powCAPTCHA, Cloudflare
Challenge (`cf_clearance`) and Amazon WAF.

---

## Why AZcaptcha

Only a couple of vendors still sell hCaptcha publicly. Anti-Captcha, CapMonster Cloud,
CapSolver, SolveCaptcha, NopeCHA, NextCaptcha and DeathByCaptcha list no hCaptcha task in
their pricing or docs — a one-minute check on their "supported captchas" pages. AZcaptcha
supports it: `HCaptchaTaskProxyless`, `HCaptchaTask` (your own proxy), `isEnterprise` and
`enterprisePayload.rqdata`.

Price at the time of writing: **$1.50 per 1000 hCaptcha**, Enterprise $1.80,
pay-as-you-go only (subscriptions do not cover hCaptcha).

Limitation: AZcaptcha does **not** do hCaptcha **image** grids — tokens only. For image
challenges you need a vendor with `HCaptchaClassification`.

## What it is

`azcaptcha-cli` is one Python file (`scripts/azcaptcha.py`) that covers the whole AZcaptcha
API: create tasks, poll results, read balance and queue load, report bad solutions. The same
repository carries a **skill for AI agents** (`SKILL.md` + `agents/openai.yaml` +
`references/`) so an agent can drive the CLI on its own.

## Install

Python 3.8+.

```bash
pipx install git+https://github.com/dvygolov/azcaptcha-cli   # recommended
pip install git+https://github.com/dvygolov/azcaptcha-cli    # or plain pip
git clone https://github.com/dvygolov/azcaptcha-cli          # or no install at all
python azcaptcha-cli/scripts/azcaptcha.py --help
```

After `pipx`/`pip` the command is simply `azcaptcha`.

## Configure

Register and grab a key in the dashboard: **<https://azcaptcha.com/register>**.

```bash
azcaptcha config init
export AZCAPTCHA_API_KEY=your_key        # Windows: setx AZCAPTCHA_API_KEY ...
```

Resolution order: `--api-key` → `AZCAPTCHA_API_KEY` → settings file (`scripts/.env` in a
checkout, otherwise the user config dir) → `./.env`.

```bash
azcaptcha config show      # path and a masked key
azcaptcha config path
```

## Quick start

```bash
azcaptcha balance
azcaptcha queue --id 18            # 18 = HCaptchaTaskProxyless

# hCaptcha
azcaptcha hcaptcha --website-url https://target.tld/login \
                   --website-key 10000000-ffff-ffff-ffff-000000000001 --wait

# hCaptcha Enterprise through your own proxy (the token is minted from your IP)
azcaptcha hcaptcha --website-url https://target.tld --website-key UUID \
                   --enterprise --rqdata 'eyJ0eXAi...' \
                   --proxy socks5://user:pass@1.2.3.4:1080 --wait

# token only, for scripts
azcaptcha hcaptcha --website-url https://t.tld --website-key UUID --wait \
  --jq solution.gRecaptchaResponse

# images and grids
azcaptcha image --file captcha.png --wait
azcaptcha grid --file grid.png --textinstructions "select all images with buses" --wait

# other widgets
azcaptcha turnstile --website-url https://t.tld --website-key 0x4AAAA... --wait
azcaptcha cloudflare --website-url https://t.tld --wait        # cf_clearance, no sitekey

# by task id
azcaptcha result 123456
azcaptcha wait 123456 --wait-timeout 600
```

## Finding sitekey and rqdata

- **hCaptcha sitekey** — the `data-sitekey` attribute of `.h-captcha`/`#h-captcha`, or the
  first argument of `hcaptcha.render(el, {sitekey})`; a UUID like `10000000-ffff-...`.
- **rqdata** (Enterprise) — from `hcaptcha.render({rqdata})` or the widget config; usually
  a JWT. Enterprise tasks often fail the score without it.
- **website-url** — the full page URL, no anchor.

## Command map

- Account: `balance`, `queues`, `queue --id N`.
- hCaptcha: `hcaptcha [--enterprise --rqdata --user-agent] [--proxy ...]`. Pass a realistic
  `--user-agent` — without it hCaptcha tasks come back `ERROR_CAPTCHA_UNSOLVABLE`.
- Cloudflare: `turnstile`, `cloudflare`.
- Google: `recaptcha-v2 [--invisible]`, `recaptcha-v2-enterprise`, `recaptcha-v3`,
  `recaptcha-v3-enterprise`.
- Other: `friendly`, `mtcaptcha`, `altcha`, `pow`, `aws-waf`.
- Images: `image`, `grid`.
- Generic: `create --type T --param k=v` / `--task-json` / `--task-file`;
  `api METHOD --param k=v` for any JSON method; `classic --param k=v` for raw `in.php`.
- Results: `result ID`, `wait ID`, `report-bad ID`.
- Offline reference: `task-types [--search ...]`, `errors [--search ...]`, `queues`.
- Misc: `config init|show|path`, `version`.

Every command has `--help`. JSON goes to stdout, local errors to stderr. Global flags
(`--api-key`, `--base-url`, `--env-file`, `--timeout`, `--compact`, `--jq`, `--verbose`)
work both before and after the subcommand.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | success |
| 1 | generic API error |
| 2 | local usage / configuration error |
| 3 | key / IP / authorization |
| 4 | zero balance |
| 5 | task gone or token expired |
| 6 | bad parameters / unsupported type / proxy rejected |
| 7 | no workers or wait timeout |
| 8 | network / transport |
| 9 | unsolvable |

## Money

- `ERROR_CAPTCHA_UNSOLVABLE` (12) is **not charged**, same for `14`, `20`, `99`.
- `ERROR_NO_SLOT_AVAILABLE` (2) — overloaded queue: back off, don't loop.
- hCaptcha: $1.50 / 1000, Enterprise $1.80 / 1000 (pay-as-you-go).

## Tests

Fully offline: they spin up a local stub of the API, no key required.

```bash
python -m unittest discover -s tests -v
```

## Agent skill

`SKILL.md` is the entry point, `agents/openai.yaml` carries metadata, `references/` holds
task types, methods and error tables. Drop the folder into your skills directory and the
agent will call `azcaptcha` itself.

## License

MIT.
