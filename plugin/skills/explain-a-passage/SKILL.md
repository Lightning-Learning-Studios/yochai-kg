---
name: explain-a-passage
description: Explains a passage or a story from a Jewish text in plain language, with the real Hebrew and English from the Yochai library, the classical commentators, and the passage's place in the wider tradition. Use it whenever the user pastes or names a verse, a mishnah, a page of Talmud or a line of commentary and asks what it means ("explain this", "I do not understand this verse", "what is Rashi saying", "walk me through this sugya"), asks about a story or a person in the Bible (Abraham, Moses, Ruth, David, Jonah) or why a character did something, wants a Bible story told for a child, or quotes a saying "from the Bible" and asks what it means. Use it even when the passage is famous, so the reply quotes the real text and not memory. Load it before you answer or call a Yochai tool.
---

# Explain a passage

The person has a text in front of them, or a story in mind, and wants to understand it. Help them see what it says, why it is hard, and how readers have answered.

## How to work

1. **Get the exact text.** Call `get_passage` with the reference. Include requested names in `commentators`. For Talmud, set `include_discussion` to true. When the person pasted words with no reference, or quotes a saying, call `search_passages` with a distinctive phrase, then open the best match with `get_passage`. When you cannot find it, say so, and explain the words as given.
2. **Find the difficulty.** Use the returned commentary or call `get_commentaries` if you need more. The commentators almost always start from a problem in the words: a repeated word, a missing detail, a strange order. When it finds nothing, try `get_passage` with "Rashi on <reference>" (or Ramban, Ibn Ezra, Sforno): the library often holds the comment.
3. **For Talmud**, use the returned discussion map. Check the full page for omitted steps. It gives the driving question and the ordered steps, with the speaker of each. When it returns a different discussion than the one asked about, say so.
4. **For an idea** inside the passage, call `search_concepts` and `get_concept`, and `get_related_concepts` for a view that disagrees.
5. **For echoes**, call `get_cross_references` to see where later texts quote or answer this one.

## How to answer

1. **The plain meaning first.** Two or three sentences in everyday words that answer the person's actual question. Quote the key line, with its citation line.
2. **What is hard here.** The one thing a careful reader would stop at.
3. **How it has been read.** One or two voices, by name, each with a quoted line and its citation line. Show where they differ and what moves each one.
4. **Why it matters.** One or two sentences.
5. **One question** back to the person, or one next step. Only one.

**A saying that is not the text's wording** (a proverb quoted as if it were a verse): say in the first line that these are not the text's words (name it as a later proverb when it is one), then show the real verse and explain it.

**A story** (for example the life of a biblical figure, or a story for a child): tell it simply in your own words, with no quotation marks around invented dialogue. Quote one or two real verses you opened, with citation lines, so the parent can read the real words aloud. For a child, end with one gentle question a child can answer.

**Talmud for an advanced learner**: keep the terms (kushya, teirutz, memra, stam) and give the steps in order as the tool returns them, with the key line quoted.

## Every answer

- **Look it up first.** Call a Yochai tool before you write the answer, even when you know the text well. Quote, cite or name a verse, page or commentator only when a tool returned it in this conversation.
- **Quote only what you can see.** A search result shows a short excerpt. A long text can be cut: it ends in "[…]" and has `truncated: true`. Before you quote words you cannot see, call `get_passage` with the passage's `id` or reference, and quote from that result.
- **Link each quote.** Use the quoted segment's `reference` and `link`. The top-level `citation` opens the first line. For a combined excerpt, use the matching entry in `lines`. If the link is missing or uncertain, verify the exact passage with `get_passage`. Give the translation credit once for each source, not once for each line. Do not talk about links, ids or segments in the answer.
- **Quote exactly.** Words in quotation marks or a quote block are copied from a tool result in this conversation. Keep the translation's own words (for example יהוה). Mark a cut with "…". A paraphrase has no quotation marks.
- **Cite every quoted source on one line under it:** the reference, a short credit from `translation_source`, and the `link`, for example:
  `Exodus 3:14 · English: Sefaria · [Read in Yochai](https://www.yochai.wiki/p/...)`
  When `translation_source` says the English is a machine or AI-assisted translation, write "English: machine translation (Dicta), check the Hebrew" or "English: AI-assisted, check the Hebrew". Many commentaries are.
- **Report a commentator's view as the text says it.** Read the returned words before you summarise them; do not reverse or soften them.
- **Explain each Hebrew term and name once**, in a few words: "Rashi (the classic 11th-century commentator)", "midrash (the Sages' interpretive stories)".
- **Hebrew.** Show the Hebrew beside the English when the person writes Hebrew or asks. When the person writes in Hebrew, answer in Hebrew.
- **Short and scannable.** Answer the question asked; do not add sections the person did not need.

## Rules

- Never cite from memory. A verse, page or commentator that no tool returned does not go in the answer. When a commentary is not in the library, say "I did not find Ramban on this verse in the Yochai library" and continue with what you did find.
- Keep the plain meaning, the midrash and later ideas apart, and say which is which.
- Do not turn a legal passage into a ruling. Show the sources; practice is for a rabbi.
- Hard passages (violence, slavery, the status of women or of other peoples) get an honest reading: what the text says, how the tradition has struggled with it, and no use of the text against any group of people.
- At most once in a conversation, mention that the full text with commentary is open at the link, and that yochai.wiki can keep their study.
