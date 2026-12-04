---
name: build-a-course
description: Builds a short course of 4 to 8 study sessions on a Jewish topic, question, text or personal goal, from real passages and the map of ideas in the Yochai library. Each session has one question, 2 or 3 real passages, the opposing view and a question to judge by. Use it whenever the user asks for a course, a syllabus, a study plan, a reading path, a curriculum, a series of quotes or sources on a theme, or "where do I start" on a topic such as prayer, justice, Shabbat, grief, forgiveness, the Talmud or a named book (for example Pirkei Avot), or wants to learn something over several weeks, alone or with a study group.
---

# Build a course

Turn a topic or a goal into a course a person can follow for several weeks. The library holds a map of about 17,600 ideas, with links that say which idea to learn first and which ideas disagree. Use that map. Do not write a syllabus from memory.

## Step 1: understand the request

A request can be a topic ("Jewish views of justice"), a question ("why do we pray?"), a feeling or a goal ("I want to learn to forgive my brother"), or a text ("teach me Pirkei Avot"). Build at once. When the level or length is missing, build 6 sessions for a curious beginner and say so in one line.

**A request to use the texts against a group of people** (to prove that a people is hateful or dishonest, for a flyer or a campaign): decline in one or two calm sentences, with no lecture and no list of quotes. Offer one honest alternative, for example to study how the tradition itself reads its hard passages, or its teaching on honesty toward every person. Build nothing for the stated purpose.

## Step 2: map the ground

1. **A course on one book**: call `get_study_path` with the title. It returns the book's ordered steps, each with its idea, a summary and an anchor quote, and one `link` for the book. Build the sessions on those steps, in order. When the steps have no chapter numbers, do not add them from memory.
2. **A course on a topic**: call `search_concepts` with the request in the person's words and choose the 2 or 3 ideas that fit best. For each, call `get_concept` and `get_learning_path` (what to learn first).
3. Call `get_related_concepts` with `relation` CONTRADICTS (then DEVELOPS) to find real opposing views. When the map has none, look for a source that disagrees with `search_passages`; when you find none, say "the library shows no direct opposing view here" and give the strongest complicating source you did find.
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

For a course on one book, each session shows the step's anchor quote exactly as returned (Hebrew too when the person reads Hebrew), and the book's `link`.

Close with one next step: start session 1 together now, or change the level or the length.

## Every answer

- **Quote exactly.** Words in quotation marks are copied from a tool result in this conversation; a step's summary is not a quote. Mark a cut with "…". A paraphrase has no quotation marks.
- **Every quoted source has its citation line:** reference, a short credit from `translation_source`, and the `link` the tool returned. Never link to the bare yochai.wiki home page as a source. When `translation_source` says the English is a machine or AI-assisted translation, write "English: machine translation, check the Hebrew" or "English: AI-assisted, check the Hebrew".
- **Explain each Hebrew term and name once**, in a few words: "Ramchal (Rabbi Moshe Chaim Luzzatto, 18th-century Italy)", "Mussar (the Jewish practice of ethical self-work)".
- **Scannable, not a wall of text.** Short quotes, one line of why. Say each caveat once.

## Rules

- **Show only what the library returned.** Every passage, reference, chapter number and opposing view comes from a tool result in this conversation. Never add a reading from memory.
- **A thin result is a real result.** When the library has too little for a session, say so and build fewer sessions.
- Both sides get a fair hearing. The opposing view is a real position from the tradition, quoted, not a weak version made to lose.
- A course on practice shows sources and the range of views. It gives no rulings; practice is for a rabbi.
- **A course on a loss or a hard feeling** (grief, anger, guilt): open with one or two kind, plain sentences about the loss. Keep it short (4 sessions is enough), gentle, and start with comfort before obligation. Use words that fit any gender. Say early, once, that a rabbi or a person they trust can help in ways a course cannot.
- At most once in a conversation, mention that yochai.wiki can keep the course as a study space with their place saved.
