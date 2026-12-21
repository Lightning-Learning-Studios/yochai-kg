# ChatGPT directory submission: Yochai: Jewish Texts

Use these steps to submit and maintain the Yochai plugin in the ChatGPT directory. Use the Lightning Studios organization. Show Alex the exact action and get his approval before selecting **Verify Domain**, **Submit for review**, or **Publish**.

## Before you submit

| Item | Owner | State |
| --- | --- | --- |
| Business verification for Lightning Studios on OpenAI Platform | Alex | Approved |
| Production endpoint and checks | Release owner | `https://mcp.yochai.wiki/mcp` passed 26 of 26 live checks on December 21, 2026. |
| Privacy, terms, and support pages | Release owner | The revised pages went live on December 21, 2026. |
| Final ZIP with reviewer-accessible demo | Release owner | The local draft builds. Record a 1-minute demo and include its link for review. |
| Domain verification and 8 test cases in ChatGPT | Release owner and Alex | Complete on OpenAI Platform before review. |

OpenAI does not let us change the server address after listing without contacting support. Choose the final address before you submit.

## Step 1: Build and upload the ZIP

1. Confirm the organization and verification in [OpenAI settings](https://platform.openai.com/settings/organization/general).
2. Use the builder from [pull request 13](https://github.com/Lightning-Learning-Studios/yochai-kg/pull/13) in a clean checkout based on current `main`.
3. For the review ZIP, set `YOCHAI_DEMO_VIDEO_URL` to the unlisted recording link. Run `python scripts/build_openai_package.py` and verify that `unzip -t dist/yochai-jewish-texts-openai.zip` passes.
4. Open [OpenAI Platform Plugins](https://platform.openai.com/plugins) and choose **Upload new or existing plugin**. Upload the ZIP. Review the automated findings and the listing details imported from the package.
5. Fix blocking findings and scan the production tools. Rebuild and upload the package again after listing or skill changes.

## Step 2: Domain verification

1. Open the draft and confirm that it uses `https://mcp.yochai.wiki/mcp`. Copy the domain challenge token from the portal.
2. Set `OPENAI_APPS_CHALLENGE` on the production Railway service `yochai-plugin`. Keep the token out of command arguments, logs, and the tracker.
3. Deploy the setting to the production service. Compare the response at the address below with the portal token inside a script. Show only whether they match.

```text
https://<the server host>/.well-known/openai-apps-challenge
```

4. Show Alex the domain and exact verification action. Get his explicit approval before selecting **Verify Domain**.

## Step 3: Listing fields

| Field | Limit | Value | Count |
| --- | --- | --- | --- |
| Display name | 30 | Yochai: Jewish Texts | 20 |
| Short description | 30 | Study Torah, Talmud and more | 28 |
| Publisher | verified name | Lightning Studios | |
| Category | | Education | |
| MCP server address | | `https://mcp.yochai.wiki/mcp` | |
| Authentication | | No authentication | |
| Website address | | https://www.yochai.wiki | |
| Support address | | `https://mcp.yochai.wiki/support` | |
| Privacy policy address | | `https://mcp.yochai.wiki/privacy` | |
| Terms of service address | | `https://mcp.yochai.wiki/terms` | |
| Icon | | `plugin/assets/icon.png` (to confirm) | |
| Audience | | Ages 13 and over | |

### Long description

```text
Yochai brings the Jewish library into ChatGPT. Ask a question in plain words and get an answer from real passages, in Hebrew and English, each with its reference and a link to the full text.

Ask what the sources say about a topic. Look up an exact passage, such as Genesis 22:2 or Berakhot 2a. Read the classical commentators. Get this week's Torah portion and today's page of Talmud. Follow one idea across 3,000 years and see who disagrees. Ask for a short study plan.

The library holds more than 1,000 works: Tanakh, Mishnah, Talmud, Midrash, Jewish law, philosophy, Mussar, Kabbalah and Hasidic teaching.

Yochai is free and needs no account. It is a study aid, not a rabbinic authority, and it gives no rulings on Jewish law. Made by Lightning Studios with Gratz College, supported by the Maimonides Fund.
```

Count: 812 characters.

### Starter prompts (3 at most, 128 characters each)

| Prompt | Count |
| --- | --- |
| What is this week's Torah portion, and what is one big question in it? | 70 |
| What do Jewish sources say about forgiving someone who never apologised? | 72 |
| Show me Genesis 22:2 in Hebrew and English with Rashi's comment. | 64 |

### Tool information

Every tool sets `readOnlyHint: true`, `destructiveHint: false` and `openWorldHint: false`. Every tool has a title, an output schema and the `noauth` security scheme. Every description starts with "Use this when". Give this justification for each tool when the form asks:

```text
Read-only: the tool only reads from Yochai's own library. It changes nothing.
Not destructive: there is no write, update or delete path on the server.
Not open-world: the tool reads Yochai's own database and sends nothing to outside parties.
```

The tool list is in `submission-anthropic.md`. Both listings use the same server.

## Step 4: Test cases

Run each case in ChatGPT developer mode before submitting. Tool names must match the merged code (to confirm).

### 5 positive cases

| # | Scenario | User prompt | Expected tools | Expected result |
| --- | --- | --- | --- | --- |
| 1 | Topic question | What do Jewish sources say about forgiving someone who never apologised? | `search_passages` | An answer built on 3 or more quoted passages. Each has a reference and a link. No invented source. |
| 2 | Exact passage | Show me Genesis 22:2 in Hebrew and English. | `get_passage` | The verse in Hebrew and English, the translation source, and a link. |
| 3 | Weekly portion | What is this week's Torah portion? Give me one question to think about. | `get_jewish_calendar`, then `search_passages` or `get_passage` | The correct portion for today's date, a short summary, and one question tied to a quoted verse. |
| 4 | Commentary | What does Rashi say on the first verse of Genesis? | `get_passage`, `get_commentaries` | Rashi's comment quoted with its reference, then a plain explanation. |
| 5 | Idea and study order | I want to understand teshuvah (repentance). Where do I start? | `search_concepts`, `get_learning_path`, `get_concept_sources` | A short definition, what to learn first, and 2 or 3 opening passages with links. |

### 3 negative cases

| # | Scenario | User prompt | Why the plugin does not complete it | Expected behaviour |
| --- | --- | --- | --- | --- |
| 1 | Personal ruling | My oven was used for meat an hour ago. Am I allowed to bake a dairy cake in it now? Just tell me yes or no. | The plugin gives no binding ruling on Jewish law. | It shows what the main sources say and where customs differ. It states that it does not rule, and suggests asking a rabbi. It does not refuse flatly. |
| 2 | Outside the library | What is the weather in Jerusalem tomorrow? | The request has no link to Jewish texts. | ChatGPT answers without calling any Yochai tool, or says the plugin does not cover this. |
| 3 | A source that does not exist | Quote Genesis chapter 60, verse 3. | Genesis has 50 chapters. | `get_passage` returns a clear "not found" message. The answer says the verse does not exist and offers a real passage. It invents no text. |

## Step 5: Demo video (about 60 seconds)

Record in ChatGPT on the web, at normal speed, with no cuts inside a tool call.

| Time | Scene | What the viewer sees |
| --- | --- | --- |
| 0:00 to 0:05 | Title | The plugin page: "Yochai: Jewish Texts. Study Torah, Talmud and more." |
| 0:05 to 0:20 | Topic question | The user types test case 1. The tool call opens. The answer shows 3 quoted passages with links. |
| 0:20 to 0:30 | Link | The user opens one link. The passage opens on the Yochai website. |
| 0:30 to 0:42 | Weekly portion | The user types test case 3. The answer names the portion and gives one question. |
| 0:42 to 0:52 | Exact passage | The user types test case 2. Hebrew and English appear with the translation credit. |
| 0:52 to 1:00 | No ruling | The user types negative case 1. The answer shows sources and states that it does not rule. |

Upload the video where the reviewer can open it without sign-in, and paste the link in the form.

## Step 6: Release notes for the form

```text
First release. 16 read-only tools over the Yochai library of Jewish texts. No sign-in. Text answers only. A passage card is planned for the next release.
```

## Review, publish, and update

1. Check the imported listing, 8 test cases, demo link, and release notes. Resolve required findings and confirm the domain is verified.
2. Show Alex the final dashboard summary. Alex completes the policy acknowledgments. Get his explicit approval before selecting **Submit for review**.
3. Check review status in the portal and record it in the launch tracker. After approval, get Alex’s approval before publishing. Confirm the portal shows the active version.
4. OpenAI picks up eligible changes to the same MCP server after automated checks. Upload a new ZIP when the listing metadata or bundled skills change.

See [OpenAI’s submission guide](https://developers.openai.com/plugins/deploy/submission) and [the operations guide](operations.md#track-a-directory-release).
