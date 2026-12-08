# Launch the CLI from the checkout without installing anything.
param([Parameter(ValueFromRemainingArguments = $true)]$Args)
python (Join-Path $PSScriptRoot 'azcaptcha.py') @Args
