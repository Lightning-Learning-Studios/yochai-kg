# Privacy Policy for Yochai: Jewish Texts

Last updated: December 20, 2026

Lightning Studios operates Yochai: Jewish Texts. This policy covers the plugin, its standalone connector, and the pages at `mcp.yochai.wiki`. It applies when you use Yochai through an assistant such as Claude or ChatGPT. Yochai does not require a separate account.

## What we receive and why

- Your assistant sends the tool inputs it needs to answer your request. These may include search text or a passage reference. We use those inputs to find and return Jewish texts. Please leave personal details and confidential information out of requests.
- We receive the connecting network address and technical information about the request. The address may belong to your assistant provider. We use it to protect the service and apply request limits. We use the assistant name or browser identification to group usage by client.
- We use technical logs and totals for tool calls, errors, and connections to operate and improve the service. We do not sell personal data or use plugin requests for advertising.
- If you email us, we receive your address and the information you include. We use it to reply and handle your request.

## What we keep

| Data | Retention |
| --- | --- |
| Tool inputs and results | The server reuses some recent results from memory for up to 15 minutes. Cached results can contain search text. The server removes expired entries when it looks them up again, replaces them, or restarts. It also keeps a limited set of search vectors in memory until restart. We do not maintain a conversation history. |
| Request-limit data | The application uses the connecting IP address or a code derived from it to count requests in a rolling 24-hour window. This state stays in memory and clears on restart. The separate code used to count distinct callers changes daily. |
| Technical logs | Railway retains hosting and application logs for 30 days on our current plan. Routine tool logs include the tool name, client category, success or error, and response time. [Railway log retention](https://docs.railway.com/observability/logs#log-retention). |
| Usage totals | The service keeps aggregated daily totals for reporting. The exported totals contain no tool inputs, results, network addresses, or individual identifiers. |
| Support messages | We keep messages as needed to resolve the request, comply with legal obligations, and keep a record of the response. |

## Who processes the data

- [Railway](https://railway.com/legal/privacy) hosts the server and processes the requests it receives.
- [DeepInfra](https://deepinfra.com/privacy) receives search text when we use its embedding service to find related passages or concepts. We send the search text without the caller’s network address or assistant name. DeepInfra describes what it keeps in its privacy policy.
- [Supabase](https://supabase.com/privacy) hosts the daily usage totals when the reporting connection is enabled. The service sends only the totals described above.
- Your assistant provider handles your conversation under its own privacy policy. [Anthropic privacy policy](https://www.anthropic.com/legal/privacy) and [OpenAI privacy policy](https://openai.com/policies/privacy-policy/).

When you open a result link, the Yochai website can use tags in the link to tell which assistant sent the visit. The [Yochai website privacy policy](https://www.yochai.wiki/privacy-policy) explains how the website handles those visits.

## Your choices and contact

You can disconnect the plugin in your assistant’s settings to stop future requests from that assistant. To ask about your data or request access, a correction, or deletion where applicable, email [hello@yochai.wiki](mailto:hello@yochai.wiki). Please describe the request without sending sensitive information.

Yochai is for people aged 13 and over, subject to the minimum age and other rules of their assistant provider. If you believe a child under 13 sent personal information to us, please contact us.
