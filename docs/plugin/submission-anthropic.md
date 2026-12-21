# Claude directory submission: Yochai: Jewish Texts

Use this guide to prepare the Yochai plugin bundle and standalone connector for the Claude Directory. Use the Lightning Studios workspace and a paid Claude plan. The first workspace to submit this repository folder owns the bundle listing.

## Before you submit

| Item | State |
| --- | --- |
| The public repository holds the plugin on its default branch | Confirmed on December 20, 2026 |
| The production server answers at its final address | 26 of 26 live checks passed on December 20, 2026. |
| The pages `/privacy`, `/terms` and `/support` are reviewed and live | The revised pages went live on December 21, 2026. See [pull request 25](https://github.com/Lightning-Learning-Studios/yochai-kg/pull/25). |
| The directory listing contact | hello@yochai.wiki |
| The icon file is final | To confirm |
| Each community author has agreed in writing | Not needed for this submission. A named author's skills stay off the shelf until that author agrees. |

## Plugin bundle submission

1. Open https://claude.ai/directory/manage in the workspace that should own the listing.
2. Select **Submit new**, then **Plugin bundle**. Enter the repository and folder from the bundle table below.
3. Select **Validate**. Confirm that the scan finds 9 skills and 1 server. Review the findings.
4. Review the listing from the plugin manifest and README. Complete **Data handling** with the approved policy.
5. Alex reviews the directory terms and the final summary. Wait for his explicit approval before selecting **Submit**.
6. Record the review status in Asana. Ask Alex before selecting **Publish**.

One **Plugin bundle** submission includes the MCP server declared in `plugin/.mcp.json`. Claude's validation screen shows the server as part of the bundle. The approved launch scope also includes a standalone connector listing with its own dashboard.

## Standalone connector submission

1. In the same workspace, select **Submit new**, then **MCP connector**.
2. Choose **Add custom connector** and enter the server address below. Alex acknowledges the custom connector notice. Use **No sign-in** and leave request headers empty.
3. Confirm that **Tools** imports 16 read-only tools. Check the descriptions before continuing. Each description should explain its own inputs and results.
4. Fill **Listing** and **Test & launch** with the details below. Set the capability to **Read only**. Check the optional self-test box only after running every tool in Claude or MCP Inspector.
5. In **Data handling**, select **We own the API**, **No** for personal health data, and **No** for sponsored content. Yochai owns the library and uses the infrastructure providers in the [plugin privacy policy](https://mcp.yochai.wiki/privacy).
6. Enter **Lightning Studios** and `https://lightningstudios.ai` under **Company information**. Use Alex Jakubowski and `hello@yochai.wiki` as the primary contact.
7. Alex reviews and completes the required acknowledgments. Show him the final summary and get his explicit approval before selecting **Submit**.

The connector uses the default slug `yochai-jewish-texts`. Save the bundle draft through **Save and exit** when available. Reopen the draft from **Submissions** and confirm that the data handling and contact fields still have the intended values. Keep the connector wizard open until the portal confirms a saved draft or shows its submission status. [Anthropic's connector guide](https://claude.com/docs/connectors/building/submission).

After a tool update, open the installed Yochai connector from **Your plugins**. In its menu next to **Share**, select **Refresh tools list**. If the submission form still shows the old descriptions, open a fresh connector draft, choose the refreshed Yochai connection, and confirm the tool list before restoring the listing fields.

## Server details

Use these details for the standalone connector listing and to check the server in the bundle.

| Field | Limit | Value | Count |
| --- | --- | --- | --- |
| Name | 100 | Yochai: Jewish Texts | 20 |
| One-line description | 200 | Search and read the Jewish library: Torah, Talmud, Midrash, law, philosophy and mysticism, in Hebrew and English, with commentaries and this week's portion. | 156 |
| Server address | https only | `https://mcp.yochai.wiki/mcp` | |
| Transport | | Streamable HTTP | |
| Authentication | | None (`none`). The server is open and has rate limits. | |
| Test account | | None needed. The server has no sign-in. | |
| Publisher | | Lightning Studios | |
| Category | | Education (or the nearest choice on the form) | |
| Documentation address | | https://github.com/Lightning-Learning-Studios/yochai-kg/blob/main/plugin/README.md | |
| Privacy policy address | | `https://mcp.yochai.wiki/privacy` | |
| Terms address | | `https://mcp.yochai.wiki/terms` | |
| Support contact | | hello@yochai.wiki | |
| Icon | | [Yochai icon](https://mcp.yochai.wiki/icon.png) | |

### Long description (limit 2,000 characters)

```text
Yochai brings the Jewish library into your conversation with Claude. Ask a question in plain words and Claude answers from real passages, in Hebrew and English, each with its reference and a link to the full text.

What you can do:
- Ask what the sources say about any topic, story or idea.
- Look up an exact passage, such as Genesis 22:2 or Berakhot 2a.
- Read the classical commentators on a verse.
- Get this week's Torah portion and today's page of Talmud.
- Follow an idea across 3,000 years, and see who agrees and who disagrees.
- Get a short study plan that puts the sources in a sensible order.

The library holds more than 1,000 works: Tanakh, Mishnah, Talmud, Midrash, codes of Jewish law, philosophy, Mussar, Kabbalah and Hasidic teaching. A map of about 17,600 concepts connects them, so Claude can tell you what to read first and which texts answer each other.

Yochai is free and needs no account. It is a study aid and gives no rulings on Jewish law.

Yochai is made by Lightning Studios with Gratz College and is supported by the Maimonides Fund.
```

Count: 1,094 characters.

### Example prompts for the listing

1. Find sources on a topic. What do Jewish sources say about forgiving someone who never apologised?
2. Read a passage with commentary. Show me Genesis 22:2 in Hebrew and English with Rashi’s comment.
3. Study the weekly Torah portion. What is this week’s Torah portion? Give me one question to think about.

### Tools

Every tool only reads. Every tool carries a title, `readOnlyHint: true` and `destructiveHint: false`. No tool runs a free-form query. This table must match the final server before submission (to confirm against the merged code).

| Tool | Title | What it does | Reads only |
| --- | --- | --- | --- |
| `search_passages` | Search Jewish texts | Searches by meaning across more than 1,000 texts and returns real passages in Hebrew and English with their reference, translation source and a link. | Yes |
| `get_passage` | Read a passage | Returns the exact text in Hebrew and English with a link. Accepts a single verse, a range such as 'Genesis 22:1-19', a whole chapter, or a Talmud page. When you cite the passage, use the link in the result and name its translation. Do not write a link from memory. | Yes |
| `get_commentaries` | Read commentaries on a passage | Returns the commentators' own words and the list of every commentator available on that passage. | Yes |
| `get_cross_references` | Find linked passages | Returns the linked passages with a short excerpt and a count of links by kind. | Yes |
| `get_talmud_discussion` | Map a Talmud discussion | Covers the Babylonian Talmud. | Yes |
| `search_concepts` | Search ideas in Jewish thought | Returns matching concepts with a one-line definition and an id for the other concept tools. | Yes |
| `get_concept` | Explain a concept | Returns the definition, the question the concept answers, its key insight, its historical span and the closest related concepts. | Yes |
| `get_related_concepts` | Find related concepts | Returns concepts linked to the given one, each with the kind of link. Pass relation CONTRADICTS for opposing views. | Yes |
| `get_learning_path` | Plan what to learn first | Returns the concepts to learn first and the concepts this one leads to. | Yes |
| `get_concept_sources` | Read the sources behind a concept | Returns the passages that ground it, in Hebrew and English, drawn from different texts where possible. | Yes |
| `browse_themes` | Browse the map of Jewish thought | Returns the 11 great themes of the tradition, then the groups inside a theme, then the concepts inside a group. | Yes |
| `list_texts` | List the texts in the library | Returns titles with author, era and category, and the count of texts in every category. | Yes |
| `get_study_path` | Get a guided path through a text | Returns the ordered steps of that text's study path: the idea of each step, a summary and its anchor quote. | Yes |
| `get_jewish_calendar` | Check the Jewish calendar | Returns all four for the given date, with references that get_passage accepts and a link to the start of the portion and of the page. | Yes |
| `list_skills` | List Yochai study skills | Returns the study skills on the shelf: the core Yochai skills and the community skills approved through Yochai Create, each with its author. | Yes |
| `load_skill` | Open a Yochai study skill | Returns the full text of that skill: a study method, with its author and licence. | Yes |

### Notes for the reviewer

```text
- No sign-in. The server is open, read-only and rate limited per network address.
- Every tool is read-only. There is no write tool and no general query tool.
- Tool descriptions describe the tool. They contain no instructions to Claude.
- Errors are plain sentences that say what to change, for example "No passage found for 'Genesis 99:1'. Genesis has 50 chapters."
- list_skills and load_skill return study guides from our public repository. A team member reviews and merges each one by pull request. The server does not fetch skill text from any other place.
- Texts are shown under Yochai's display licences, with the source of each translation credited in the result.
```

## Plugin bundle

A plugin bundle is the folder of skills that tells Claude how to use the tools well.

| Field | Limit | Value | Count |
| --- | --- | --- | --- |
| Plugin name | lowercase, hyphens, permanent | `yochai-jewish-texts` | 19 |
| Display name | 100 | Yochai: Jewish Texts | 20 |
| One-line description | 200 | Study Torah, Talmud and more. Find real passages in Hebrew and English, follow the weekly portion, prepare a class, or learn with a study partner. Free, no sign-in. | 164 |
| Repository | public GitHub | https://github.com/Lightning-Learning-Studios/yochai-kg | |
| Path in the repository | | `plugin/` | |
| Licence | | Apache-2.0 | |
| MCP server address | from `plugin/.mcp.json` | `https://mcp.yochai.wiki/mcp` | |
| Privacy, terms, support, icon | | See Server details | |

Suggested copy for the README. Pair the server description above with this paragraph.

```text
The plugin adds 9 skills: find a source, this week's portion and today's page, explain a passage, prepare to teach, practical law with sources, holiday preparation, study partner mode with six reading lenses, build a course, and a shelf of community skills that grows as the Yochai community adds to it.
```

Count with this paragraph: 1,399 characters.

### Checks the bundle passes

| Requirement | How we meet it |
| --- | --- |
| Public GitHub repository | The `yochai-kg` repository is public |
| README of 40 words or more | `plugin/README.md` |
| Licence file | Apache-2.0 |
| Server address uses https | Yes |
| No credentials in the bundle | The server needs none |
| Each file under 256 KiB | Checked by the automated tests |
| `claude plugin validate --strict` | Passes in the automated tests |

## Track the listing

Claude scans new commits on the tracked branch. Keep auto-publish off for this launch so Alex can approve each publication. After approval, open the listing and confirm its published state. Pair the connector with the bundle from the same workspace if the portal offers it.

Check [Claude Submissions](https://claude.ai/directory/manage) daily during review. Record each status change and link in the launch tracker. After release, use the bundle’s **Usage** tab for installs and the connector’s dashboard for server and tool health. See [the operations guide](operations.md#track-a-directory-release).
