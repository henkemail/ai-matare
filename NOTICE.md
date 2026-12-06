Quota figures are fetched with the same calls as
[kDolphin/grok-usage](https://github.com/kDolphin/grok-usage)
at commit `4230e46cce7e56197da61c193c96fc7224cdf435`
(the `main` tree when this meter was written).

That app is MIT-licensed. We did not copy the Swift source as-is.
We reimplemented the same reading of the local login and the same
quota calls in Python. No other quota APIs are used.
