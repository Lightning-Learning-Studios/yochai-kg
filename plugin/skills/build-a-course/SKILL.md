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

If the library is still connecting, wait for the tools before drafting. If you cannot retrieve any text, say so and offer to retry or work from passages the learner supplies. Stop there. A provisional syllabus from memory can introduce false steps.

1. **A course on one book**: call `get_study_path` with the title. It returns the book's ordered steps, each with its idea, a summary and an anchor quote, and one `link` for the whole book. Read every page of steps (pass `start` for the next page). Keep the book's structure visible. If the book gives a sequence of stages, name them in order in the weekly outline, including stages you group together. Explain once that step numbers refer to the Yochai study path.
   - Group adjacent steps into weeks. Keep each anchor's `step`, `idea` and `quote` together. Week 2 can cover steps 4–6. Copy the step number from the result. Choose one quoted step per group. List ranges without quotes once. Label any separately retrieved passage as further reading with its own reference, never with a step number. If there is no path, say so and build from verified passages in book order without step numbers.
   - The study path gives no chapter, credit or passage link. To get them, call `search_passages` with a few distinctive words of the anchor quote and the book's title in `text`. Its result gives the chapter, the translation credit and the passage's own `link`. If the wording does not match or the search finds nothing, use the book's `link` and write "English: as given in the Yochai study path". Do not add chapter numbers from memory.
2. **A course on a topic**: call `search_concepts` with the request in the person's words and choose the 2 or 3 ideas that fit best. For each, call `get_concept` and `get_learning_path` (what to learn first).
   - Call `get_related_concepts` with CONTRADICTS, then DEVELOPS. Look for a disagreement, a limit or a case that changes how the first reading applies.
3. `browse_themes` shows the wider area when the request is very broad.

## Step 3: plan the arc

- 4 to 8 sessions. Give each session a distinct guiding question and one closing decision.
- Put the foundation first. For a topic, place the hardest disagreement in the middle. End with a session that asks for the person's own judgment.
- For a topic, spread the voices across periods when possible. Use each book in at most two sessions.

## Step 4: choose the readings before drafting

- **Topic.** Plan each session around a choice between two plausible responses to the same situation. Start with the hardest reading to find, usually an exception or a limit. Use `get_concept_sources` and `search_passages` to find 2 or 3 passages per session. Open each with `get_passage`. Keep enough of the sentence to show who acts and under what conditions.
- **Test the opening session first.** If the second reading only illustrates the first, count them as one side. Find a limit or change the question. For example, two texts saying that payment alone cannot repair harm support the same side. Instead, investigate when someone should keep asking for forgiveness and when they should stop. Compare the same actor and action. Use only contrasts the texts support.
- **One book.** Follow the book's own argument. Use the format `Path step N — “exact words from this step’s quote”`. If a group has no anchor, say so and use a verified passage instead. Give each stage in the outline at least a short explanation. Show how each week builds on the last. Use a tension within the text when available. Do not force an outside debate.
- **Personal loss or distress.** Follow the care guidance below. A single comforting passage can stand alone.

## What to deliver

Begin directly with the title. Skip progress messages between tool calls. For personal distress, give the brief acknowledgment first.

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
      2. <same format for each additional reading>
What changes: <name the two possible responses and the detail that tips the balance. For a book, show the next stage.>
After you read: <one concrete situation and a single choice for the learner>
```

**Check every session before sending.** For a topic, check that the second reading changes the discussion. For a book with a path, match the printed step number and exact anchor to the same returned step. Check each quotation against its source and include the reference, credit and link. Start the next session where the previous question left off.

Close with one next step: start session 1 together now, or change the level or the length.

## Every answer

- **Look it up first.** Call a Yochai tool before you write the answer, even when you know the text well. Quote, cite or name a verse, page or commentator only when a tool returned it in this conversation.
- **Quote only what you can see.** A search result shows a short excerpt. A long text can be cut: it ends in "[…]" and has `truncated: true`. Before you quote words you cannot see, call `get_passage` with the passage's `id` or reference, and quote from that result.
- **One link and one credit for each source.** Use the `link` of the passage you quote. A passage of several lines has one `link`, and it opens the first line. When the line you quote is not the first line, call `get_passage` with that line's `id` before you write, and use the `link` it returns. Give the translation credit once for each source, not once for each line. Do not talk about links, ids or segments in the answer.
- **Quote exactly.** Words in quotation marks are copied from a tool result in this conversation; a step's summary is not a quote. Mark a cut with "…". A paraphrase has no quotation marks.
- **Every quoted source has its citation line:** reference, a short credit from `translation_source`, and the `link` the tool returned. Never link to the bare yochai.wiki home page as a source. When `translation_source` says the English is a machine or AI-assisted translation, write "English: machine translation, check the Hebrew" or "English: AI-assisted, check the Hebrew".
- **Explain each Hebrew term and name once**, in a few words: "Ramchal (Rabbi Moshe Chaim Luzzatto, 18th-century Italy)", "Mussar (the Jewish practice of ethical self-work)".
- **Scannable, not a wall of text.** Short quotes, one line of why. Say each caveat once.

## Rules

- **Show only what the library returned.** Every passage, reference, chapter number and opposing view comes from a tool result in this conversation. Never add a reading from memory.
- **A thin result is a real result.** When the library has too little for a session, say so and build fewer sessions.
- Quote each side fairly. When a source adds a condition, describe that condition without claiming the authors disagree.
- Attribute each practical view to its author, including glosses. Ask what the sources imply for a case. Leave personal rulings to a rabbi.
- **A course on a loss or a hard feeling** (grief, anger, guilt): open with one or two kind, plain sentences about the loss. Keep it short (4 sessions is enough), gentle, and start with comfort before obligation. A complicating voice is optional here. Use words that fit any gender. Say early, once, that a rabbi or a person they trust can help in ways a course cannot.
- At most once in a conversation, mention that yochai.wiki can keep the course as a study space with their place saved.
