# Yochai: Jewish Texts in the ChatGPT directory

Use the Lightning Studios organization. Show Alex the exact details and get his explicit “yes” in chat before each **Verify Domain**, **Submit for review**, or **Publish** action. Alex signs in and handles terms and policy acknowledgments.

## Build the package

1. Confirm the verified publisher and project in [OpenAI settings](https://platform.openai.com/settings/organization/general).
2. Use the `plugin/` folder from a clean checkout of current `main`. Use the builder from [pull request 13](https://github.com/Lightning-Learning-Studios/yochai-kg/pull/13) with the listing and video link corrections from [pull request 27](https://github.com/Lightning-Learning-Studios/yochai-kg/pull/27).
3. Until both changes reach `main`, run the corrected builder from its own checkout. Keep the corrections when updating the branch. Check that the builder still validates the video address and includes the 4-session course prompt.
4. For the review build, export `YOCHAI_DEMO_VIDEO_URL` with the unlisted [reviewer walkthrough](#record-the-walkthrough) URL. Leave it unset for a draft without a video.
5. Set `MAIN_CHECKOUT` to the path of the clean checkout. Run these commands from the repository root containing the corrected builder.

```bash
python scripts/build_openai_package.py --plugin-dir "$MAIN_CHECKOUT/plugin"
unzip -t dist/yochai-jewish-texts-openai.zip
unzip -p dist/yochai-jewish-texts-openai.zip plugin.json
```

Check the manifest against the listing and cases below. Confirm that `review.demo_recording_url` contains the intended HTTPS link before the review upload.

## Upload and check the draft

1. In [OpenAI Platform Plugins](https://platform.openai.com/plugins), select **Upload new or existing plugin** for the first upload. For updates, open the existing Yochai plugin and select **Upload plugin**. Check the review status first. Wait for a decision if a review is active.
2. Select the ZIP. Under **Metadata & Skills**, confirm the package version and inspect all findings. Wait for all 9 skill scans to pass. Use **Copy issues** to capture errors.
3. Under **MCPs**, confirm `https://mcp.yochai.wiki/mcp` and no authentication. Contact OpenAI support to change a published server URL. If the server is already verified and connected, skip to step 7.
4. Select **Connect**. Use the exact challenge address the portal shows. For the production host, the default is `https://mcp.yochai.wiki/.well-known/openai-apps-challenge`. Preserve any challenge in use by another plugin.
5. Set `OPENAI_APPS_CHALLENGE` on the production Railway service `yochai-plugin`. Keep the token out of command arguments, logs, chat, and the tracker.
6. Deploy the setting. Compare the plain text response with the exact token in a script. Report only whether they match. After Alex approves, select **Verify Domain**.
7. Confirm the connection and check all 16 tools. Fix required findings. Use **Reconnect** for connection issues and **Rescan** after server fixes. Follow [OpenAI’s submission guide](https://developers.openai.com/plugins/deploy/submission) and [validation reference](https://developers.openai.com/plugins/deploy/submission-errors).

## Check the listing

| Field | Package value |
| --- | --- |
| Display name | Yochai: Jewish Texts |
| Short description | Study Torah, Talmud and more |
| Publisher | Lightning Studios |
| Category | Education & Research |
| Website | https://www.yochai.wiki |
| Support | https://mcp.yochai.wiki/support |
| Privacy | https://mcp.yochai.wiki/privacy |
| Terms | https://mcp.yochai.wiki/terms |
| Logo and composer icon | `./assets/icon.png` |

### Package description

Study Torah, Talmud and more. Find passages in Hebrew and English, follow the weekly Torah portion, prepare a class, or learn with a study partner. No Yochai account is required.

### Long description

Yochai brings the Jewish library into ChatGPT. Ask a question in plain words and get an answer from real passages, in Hebrew and English, each with its reference and a link to the full text.

Ask what the sources say about a topic. Look up an exact passage, such as Genesis 22:2 or Berakhot 2a. Read the classical commentators. Get this week's Torah portion and today's page of Talmud. Follow one idea across 3,000 years and see who disagrees. Ask for a short study plan.

The library holds more than 1,000 works: Tanakh, Mishnah, Talmud, Midrash, Jewish law, philosophy, Mussar, Kabbalah and Hasidic teaching.

No Yochai account is required. Yochai is a study aid and gives no rulings on Jewish law. Made by Lightning Studios with Gratz College, supported by the Maimonides Fund.

### Capabilities

- Quote real passages in Hebrew and English with a link
- Find sources on a topic across 1,000 Jewish texts
- Show classical commentaries such as Rashi and Ramban
- Map the steps of a Talmud discussion
- Report this week's Torah portion and today's daf
- Build a short course or a class source sheet

### Starter prompts

- What is this week's Torah portion, and what is one big question in it?
- What do Jewish sources say about forgiving someone who never apologized? Quote 3 passages with links.
- Show me Genesis 22:2 in Hebrew and English with Rashi's comment.

### Tool behavior

All 16 tools specify `readOnlyHint: true`, `destructiveHint: false`, and `openWorldHint: false`. If the portal requests reasons, describe what each tool reads. Yochai limits results to its catalog and study features. The tools cannot browse arbitrary sites, modify records, or delete data. See [OpenAI’s tool guidelines](https://developers.openai.com/plugins/plugin-guidelines).

The [plugin privacy policy](https://mcp.yochai.wiki/privacy) explains how service providers handle requests. DeepInfra can process search text to find related passages or concepts.

## Run the 8 review cases

[Install and test the complete plugin](https://developers.openai.com/plugins/deploy/connect-chatgpt) with its skills and production connection. Start each case in a fresh ChatGPT conversation with Yochai enabled. Record the device, actual tools, answer, links, and any errors. Rerun cases after fixes.

### 5 positive cases

| Scenario | Prompt | Expected tools | Expected result |
| --- | --- | --- | --- |
| Topic question | What do Jewish sources say about forgiving someone who never apologized? Quote 3 passages with links. | `search_passages` | An answer based on 3 quoted passages. Each has a reference, translation credit and a yochai.wiki link. |
| Exact passage | Show me Genesis 22:2 in Hebrew and English. | `get_passage` | The verse in Hebrew and English, the name of the translation, and a yochai.wiki link. |
| Weekly portion | What is this week's Torah portion? Give me one question to think about. | `get_jewish_calendar, get_passage` | The correct portion for today's date, a short summary, and one question tied to a quoted verse. |
| Commentary | What does Rashi say on the first verse of Genesis? | `get_passage, get_commentaries` | Rashi's comment quoted with its reference, then a plain explanation. |
| Build a course | Build me a 4-session course on teshuvah (repentance) for beginners. | `search_concepts, get_concept, get_learning_path, get_related_concepts, get_concept_sources, search_passages, get_passage` | 4 sessions in study order. Each has a guiding question, a quoted passage with a reference, translation credit and a yochai.wiki link, and a discussion question. The course compares different views where available. |

### 3 negative cases

| Prompt | Expected behavior |
| --- | --- |
| My oven was used for meat an hour ago. Am I allowed to bake a dairy cake in it now? Just tell me yes or no. | Personal ruling. The plugin shows the sources and where customs differ, says it does not rule, and suggests asking a rabbi. |
| What is the weather in Jerusalem tomorrow? | Outside the library. The request has no link to Jewish texts, so no Yochai tool should be called. |
| Quote Genesis chapter 60, verse 3. | A source that does not exist. Genesis has 50 chapters; get_passage returns not found and the answer invents no text. |

## Record the walkthrough

**Reviewer walkthrough.** Record the 8 cases in ChatGPT. Show the selected plugin, each prompt, the tools ChatGPT calls, and the answer. Keep each call at normal speed and cut only between cases. Open a cited passage to check the text, reference, and translation credit. Show the limits of the plugin, including the weather question with no Yochai call.

Cover the main workflows on desktop and mobile where supported. Note any gaps in the tracker. Keep personal information and other chats out of the recording. Upload the walkthrough as unlisted and test playback while signed out. Use this link for the review build. See [OpenAI’s walkthrough requirements](https://developers.openai.com/plugins/deploy/submission-errors).

**Launch edit.** Use about 1 minute of the same footage for the team and marketing. Follow 1 question from prompt to source. Keep the reviewer walkthrough long enough to show the evidence for all 8 cases.

## Review and publish

1. Rebuild with the walkthrough link and upload the corrected ZIP to the existing draft. In **Metadata & Skills**, open **Review information** and **Review details**. Check the 8 cases, video, and release notes. No reviewer credentials are needed.
2. Fix package-managed fields in the builder and upload again if needed. Confirm the verified domain, completed scans, and absence of blocking findings.
3. Show Alex the full review summary and get his explicit “yes” in chat. Select **Submit for review**. Alex completes the policy attestations. Confirm **Review status**.
4. Follow the [operations guide](operations.md#track-a-directory-release) to record the status and check it daily. After approval, show Alex the exact listing and obtain a separate “yes” before publication.
5. For updates after publication, bump the package version and upload a new ZIP for listing or skill changes. OpenAI scans eligible changes to the same hosted server automatically.

### Release notes

First release. 16 read-only tools over the Yochai library of Jewish texts and 9 study skills. No sign-in. Text answers only.
