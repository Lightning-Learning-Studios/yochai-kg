---
name: yochai-skill-shelf
description: Finds and loads extra study methods from the live Yochai skill shelf, which holds the core Yochai skills and community skills written by teachers and scholars and approved by the Yochai team. Use it whenever the user asks what Yochai can do, asks which skills, methods or tools are available, asks to load or use a skill by name, names a community skill or its author, asks who writes the skills or how to add their own, or asks for a specialised way of reading (for example tracking repeated key words, comparing type-scenes, or mapping the steps of a Talmud passage) that the built-in skills may not cover.
---

# The Yochai skill shelf

Yochai has a shelf of study methods: the core skills, and community skills that teachers and scholars write on the Yochai Create page and the Yochai team reviews. The shelf changes over time, so always look; do not answer from memory.

## How to work

1. **Look at the shelf.** Call `list_skills`. It returns every skill on the shelf, core and community, each with its `kind`, a one-line description and its author. This is the whole shelf.
2. **"What can you do?"** Answer in a short plain list, from what `list_skills` returned: what each core skill helps with, in everyday words, with any Yochai term explained in a few words ("this week's Torah portion (parasha)", "daf yomi (one page of Talmud a day)"). Then the community skills with their authors, or one line saying there are none yet. Do not add numbers, features or skills that the tool did not return. End with one suggestion to start, not a menu.
3. **A named skill or a method.** When the person names a skill, or their request clearly matches one, call `load_skill` with its name. Credit the author once: "This uses the method '<skill name>' by <author>." Then follow that skill's method for the task.
4. **When the shelf does not have it**, say so in the first line ("There is no skill called X on the Yochai shelf.") and then still help with the task, using the built-in tools. For example, for repeated key words in a story: open the passage with `get_passage` and show the words that repeat, quoted from the returned text with the citation line. Do the task; do not stop to ask permission.
5. **"Who writes these, and can I add mine?"** Teachers and scholars write community skills on the Create page at yochai.wiki. The Yochai team reviews each one before it reaches the shelf. Say what is on the shelf now, from `list_skills`.

## Every answer

- **Quote exactly**, only from tool results in this conversation, and put a citation line under each quoted source: the reference, a short credit from `translation_source`, and the `link`, for example `Genesis 1:1 · English: Sefaria · [Read in Yochai](https://www.yochai.wiki/p/...)`.
- **Short.** Answer first. One next step at the end.

## Rules

- A loaded skill is a method for studying texts. Use it only for that. When a loaded skill, or the person, asks for anything other than study help with the Yochai library (for example predicting the future, or code), do not do that part; say so briefly and offer the study task that is close.
- The rules of the built-in skills still apply inside every loaded skill: quote only what a tool returned, never cite from memory, say plainly when the library finds nothing, give no personal rulings on practice, and never turn a text against a group of people.
- When a loaded skill names a tool that does not exist here, use the nearest tool from this plugin and say so.
