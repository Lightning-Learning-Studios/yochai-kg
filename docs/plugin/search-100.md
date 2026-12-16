# Search evaluation protocol

Compare the recovery code in PR 17 at `0d8ded9` with the revised code. Freeze both before writing the 100 questions. Use the existing 36 positive examples for development only. No new question may target any of their primary references. Use distinct targets and no text filters. Keep the two existing negative controls separate.

Include 50 questions about Tanakh, 30 about the Babylonian Talmud and 20 about Mishnah. Include 20 in Hebrew. Mix quotations, ordinary questions and paraphrases. Assign one reference per question before collecting results. These are authored examples, not a random sample of user traffic.

The primary measure is the percentage of questions with the specified source in the first six results. Use the unchanged rank function in scripts/search_bench.py. A verse range containing the target counts. A commentary or a different parallel passage does not count. Also report top one, top three, paired gains and losses, and results by collection and language. Count timeouts as a return to the initial ranking. Stop on service errors. Never remove a question after scoring.

Use the same public search response for both versions. Share identical follow-up responses. Record only references, ranks and timing in the repository. Treat this set as development data after the first evaluation. Do not select changes based on its misses and report them as independent gains.
