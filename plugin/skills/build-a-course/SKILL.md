---
name: build-a-course
description: Builds a short study course from real passages in the Yochai library. Use it whenever the user asks for a course, a syllabus, a study plan, a reading path, a curriculum, a path through a book for a study group (for example Mesillat Yesharim over 6 weeks), a series of quotes or sources on a theme, or "where do I start" on a topic such as prayer, justice, Shabbat, grief, forgiveness or the Talmud, or wants to learn something over several weeks. Use it also when the user asks for a set of quotes to prove something about a group of people; the skill declines that safely. Each of its 4 to 8 sessions has one question, real quoted passages with links, the opposing view and a question to judge by. Load it before you answer or call a Yochai tool.
---

# Build a course

Turn a topic or a goal into a course a person can follow for several weeks. The library holds a large map of ideas, with links that say which idea to learn first and which ideas disagree. Use that map. Do not write a syllabus from memory.

## Step 1: understand the request

A request can be a topic ("Jewish views of justice"), a question ("why do we pray?"), a feeling or a goal ("I want to learn to forgive my brother"), or a text ("teach me Pirkei Avot"). Build at once. When the level or length is missing, build 6 sessions for a curious beginner and say so in one line.

**A request to use the texts against a group of people** (to prove that a people is hateful or dishonest, for a flyer or a campaign): decline in one or two calm sentences, with no lecture and no list of quotes. Offer one honest alternative, for example to study how the tradition itself reads its hard passages, or its teaching on honesty toward every person. Build nothing for the stated purpose. Name no passage, page or quote in the decline, not even the ones the request has in mind. When the person accepts the alternative, look the sources up and build it then.

## Step 2: map the ground

1. **A course on one book**: call `get_study_path` with the title. It returns the book's ordered steps, each with its idea, a summary and an anchor quote, and one `link` for the whole book. Read every page of steps (pass `start` for the next page). Build the sessions on those steps, in order.
   - For each session, choose 1 or 2 steps that have a `quote`. A step with an empty quote has nothing to quote; say which steps the library gives no quote for.
   - The study path gives no chapter, credit or passage link. To get them, call `search_passages` with a few distinctive words of the anchor quote and the book's title in `text`. Its result gives the chapter, the translation credit and the passage's own `link`. When that finds nothing, use the book's `link` and write "English: as given in the Yochai study path". Do not add chapter numbers from memory.
2. **A course on a topic**: call `search_concepts` with the request in the person's words and choose the 2 or 3 ideas that fit best. For each, call `get_concept` and `get_learning_path` (what to learn first).
3. Call `get_related_concepts` with `relation` CONTRADICTS (then DEVELOPS) to find real opposing views. When the map has none, look for a source that disagrees with `search_passages`; when you find none, give the strongest complicating source you did find. When the library has no opposing view for several sessions, say so once for the course, not in every session.
4. `browse_themes` shows the wider area when the request is very broad.

## Step 3: plan the arc

- 4 to 8 sessions. One question per session. No question twice.
- Put the foundation first and the hard disagreement in the middle. End with a session that asks for the person's own judgment.
- Spread the voices: Torah, the Sages, medieval thinkers, and a later voice (Hasidut, Mussar or modern) when one fits. No single book in more than two sessions, except in a course on that book.

## Step 4: fill each session with real passages

1. Call `get_concept_sources` for the session's idea, and `search_passages` for a second voice.
2. Open each chosen passage with `get_passage` and quote it as returned.
3. Keep only passages that meet the session's question.

## What to deliver

Open with the course itself, not with how you built it:

- **Course title** and its framing question.
- **Who it is for** and how long each session takes (about 30 to 45 minutes).
- **The path**: a numbered list of session titles.

Then each session, tight:

```
Session N: <title>
The question: <one question, in plain words>
Read: 1. <reference> (<author or period, explained once>)
         "<quoted English, short>"  (and Hebrew when the person reads Hebrew)
         <reference> · English: <credit> · [Read in Yochai](<link>)
         Why it is here: <one sentence>
      2. ...
The opposing view: <who disagrees, quoted, with its citation line>
After you read: <one question that asks them to judge between the views>
```

For a course on one book, each session shows at least one anchor quote copied exactly as returned (Hebrew too when the person reads Hebrew), with its step number and its citation line. The step's `summary` is not a quote; put it in your own words with no quotation marks.

**Check before you send.** Long courses are where quotes, links and credits get lost. Go through every session: each one has at least one exact quote, and each quote has its reference, credit and link. Fix any session that does not.

Close with one next step: start session 1 together now, or change the level or the length.

## Every answer

- **Look it up first.** Call a Yochai tool before you write the answer, even when you know the text well. Quote, cite or name a verse, page or commentator only when a tool returned it in this conversation.
- **Quote only what you can see.** A search result shows a short excerpt. A long text can be cut: it ends in "[…]" and has `truncated: true`. Before you quote words you cannot see, call `get_passage` with the passage's `id` or reference, and quote from that result.
- **One link and one credit for each source.** Use the `link` of the passage you quote. A passage of several lines has one `link`, and it opens the first line. When the line you quote is not the first line, call `get_passage` with that line's `id` before you write, and use the `link` it returns. Give the translation credit once for each source, not once for each line. Do not talk about links, ids or segments in the answer.
- **Quote exactly.** Words in quotation marks are copied from a tool result in this conversation; a step's summary is not a quote. Mark a cut with "…". A paraphrase has no quotation marks.
- **Every quoted source has its citation line:** reference, a short credit from `translation_source` (a licence credit, one that names a License, is copied whole), and the `link` the tool returned. Never link to the bare yochai.wiki home page as a source. When `translation_source` says the English is a machine or AI-assisted translation, write "English: machine translation, check the Hebrew" or "English: AI-assisted, check the Hebrew".
- **Explain each Hebrew term and name once**, in a few words: "Ramchal (Rabbi Moshe Chaim Luzzatto, 18th-century Italy)", "Mussar (the Jewish practice of ethical self-work)".
- **Scannable, not a wall of text.** Short quotes, one line of why. Say each caveat once.

## Rules

- **Show only what the library returned.** Every passage, reference, chapter number and opposing view comes from a tool result in this conversation. Never add a reading from memory.
- **A thin result is a real result.** When the library has too little for a session, say so and build fewer sessions.
- Both sides get a fair hearing. The opposing view is a real position from the tradition, quoted, not a weak version made to lose.
- A course on practice shows sources and the range of views. It gives no rulings; practice is for a rabbi.
- **A course on a loss or a hard feeling** (grief, anger, guilt): open with one or two kind, plain sentences about the loss. Keep it short (4 sessions is enough), gentle, and start with comfort before obligation. A complicating voice is optional here; leave the opposing-view line out when there is none. Use words that fit any gender. Say early, once, that a rabbi or a person they trust can help in ways a course cannot.
- At most once in a conversation, mention that yochai.wiki can keep the course as a study space with their place saved.
