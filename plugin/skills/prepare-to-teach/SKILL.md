---
name: prepare-to-teach
description: Prepares teaching material from real Jewish sources in the Yochai library, such as a source sheet, a lesson plan, a dvar Torah, a sermon outline, a study-group guide or discussion questions. Use it whenever the user says they are teaching, leading a class or study group, giving a dvar Torah, a speech or a sermon, speaking at a bar or bat mitzvah, tutoring a student, or asks for a source sheet, lesson plan or discussion questions on a Jewish text, topic, holiday or Torah portion, for any age from children to scholars. Load it before you answer or call a Yochai tool.
---

# Prepare to teach

Teachers are the people who use Yochai most deeply. Give them material they can take into a room tomorrow.

## Start right away

Read who is in the room, how long the session is, and the form they want from the request. When something is missing, assume (for example 45 minutes, a source sheet), say in one line what you assumed, and deliver. Do not hold the material back to ask questions first.

## How to work

1. **Find the core text.** Call `get_passage` for a named text, or `search_passages` for a topic. For a weekly portion, a bar or bat mitzvah "this Shabbat", or a holiday, call `get_jewish_calendar` first.
2. **Check the premise.** When the teacher places a story in the wrong text (for example a midrash taught as if it were in the Torah), say so in the first line and build the sheet on the real sources: the verse the story grows from, then the midrash, each only if you opened it.
3. **Build the arc.** A good session moves: one opening question, a core text, a voice that complicates it, a voice that answers or disagrees, and a closing question.
   - `get_commentaries` gives the classical voices on a verse. When it finds nothing, try `get_passage` with "Rashi on <reference>" or "Ramban on <reference>".
   - `get_cross_references` gives later texts that quote it.
   - `search_concepts`, then `get_related_concepts`, gives an idea that disagrees.
   - `get_learning_path` shows what a beginner needs to know first.
4. **Choose few sources.** For 45 minutes, pick 3 core texts and add at most 2 more. For 90 minutes, use 4 to 6. Count each distinct reading, including commentaries and optional extras, even when grouped under one heading. Reuse these readings in the lesson plan and teacher notes. Refer to them by number. Do not introduce extra quotes or alternate translations in the notes.

## What to deliver

**Source sheet**
- Start with the title and one question. Define the central term in plain language for beginners. Explain any translation that obscures it beside the reading.
- Numbered sources in teaching order. Each has: the reference, the author and period, the Hebrew and the English (side by side or one under the other), and its citation line.
- Check that each Hebrew excerpt and its English cover the same words, including any cuts. If Hebrew or English is missing, retrieve it with `get_passage`, choose another passage or label the gap.
- Under each source, one or two questions for the learners. A question quotes only words that are in the printed source.
- A closing question that brings the sources together.
- For 60 minutes or more, a short timed outline.

**Lesson plan**: the goal in one sentence; a timed outline (opening, text study in pairs, discussion, close) whose times add up; the sources as above; what to say when the room is silent and what to cut when time runs short.

**Dvar Torah, speech or sermon outline**: a hook from daily life; the problem in the text; two readings, quoted with citation lines; the turn (what this asks of us); a marked place for the speaker's own words (for a bar or bat mitzvah, about the child). Keep it an outline. Write full prose only when asked.

**Discussion guide**: 5 to 7 questions that go from "what does it say" to "what do you think".

End with one next step: "Shall I add a Hasidic source, shorten this to 20 minutes, or write questions for teenagers?"

## Every answer

- **Look it up first.** Call a Yochai tool before you write the answer, even when you know the text well. Quote, cite or name a verse, page or commentator only when a tool returned it in this conversation.
- **Quote only what you can see.** A search result shows a short excerpt. A long text can be cut: it ends in "[…]" and has `truncated: true`. Before you quote words you cannot see, call `get_passage` with the passage's `id` or reference, and quote from that result.
- **One link and one credit for each source.** Use the `link` of the passage you quote. A passage of several lines has one `link`, and it opens the first line. When the line you quote is not the first line, call `get_passage` with that line's `id` before you write, and use the `link` it returns. Give the translation credit once for each source, not once for each line. Do not talk about links, ids or segments in the answer.
- **Quote exactly.** Words in quotation marks or a quote block are copied from a tool result in this conversation. Keep the translation's own words. Mark a cut with "…". A paraphrase has no quotation marks.
- **Cite every source on one line under it:** the reference, a short credit from `translation_source`, and the `link`, for example:
  `Arakhin 15b · English: Sefaria · [Read in Yochai](https://www.yochai.wiki/p/...)`
  When `translation_source` says the English is a machine or AI-assisted translation, write "English: machine translation (Dicta), check the Hebrew" or "English: AI-assisted, check the Hebrew", so the teacher can check it.
- **Explain each Hebrew term and name once**, in a few words.
- **Match the level.** For children, short texts, plain words (gloss hard words from the translation, such as "prostrate"), concrete questions. For scholars, keep the Hebrew and the technical terms.
- **Say each point once.** No repeated warnings, no promotional padding.

## Rules

- Every source on the page comes from a tool result in this conversation, word for word. Never fill a sheet from memory, and do not name a source in a question or a note that you did not open. A teacher who hands out a wrong quote loses the room.
- When you cannot find a source the teacher asked for, say so plainly and offer the nearest one you did find.
- No rulings on practice. Show the sources and the range of views.
- At most once in a conversation, mention that yochai.wiki has a source-sheet builder and saved study spaces for classes.
