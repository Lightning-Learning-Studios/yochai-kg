# Primary source retrieval, 16 December 2026

This page records the earlier comparison through commit `0d8ded9`. See the [100-question evaluation](search-100.md) for the next revision.

The revised search found 22 of 24 target sources in the first six results on the original questions. It found 7 of 12 on a separate set. The previous version of PR 17 found 13 and 5, respectively. All previous hits stayed in the first six. Both negative controls remained empty.

| Set | Public service | PR 17 at `8ee816f` | Revised PR |
|---|---:|---:|---:|
| Original questions | 6/24 | 13/24 | 22/24 |
| Original questions excluding four Yevamot variants | 6/20 | 9/20 | 18/20 |
| Additional questions | 5/12 | 5/12 | 7/12 |

On the original set, first place increased from 10 to 17 compared with the previous PR. All 22 hits were in the first three results. The two remaining misses were “all Israel are responsible for one another” and “the Torah is not in heaven.”

## Limits

We inspected the original misses during development. We chose the additional questions before testing the revised code on them. We then fixed a ranking regression on one Hebrew question in that set. Both samples are small. Neither score estimates accuracy across the library.

The test checks the specified primary reference, including verse ranges that contain it. A commentary alone earns no credit. Some questions have several valid sources. For example, “an eye for an eye” returned Leviticus 24:20. The test still counts this as a miss for Exodus 21:24. This test does not measure the relevance of every other result.

## Method

To reproduce this historical run, check out `0d8ded9` and run these commands from the repository root with the gateway requirements installed. The public endpoint must still serve the original search.

```sh
python -m scripts.search_bench
python -m scripts.search_bench --additional
```

The script calls the public Yochai MCP service with the listed queries and short references. It runs the new recovery function locally. We also replayed the same first responses through the recovery function from commit `8ee816f` to compare both versions of the PR.

Recovery makes at most one extra lookup with a five-second timeout. The original set and its two controls averaged 0.37 seconds of extra time. This includes the public network round trip. Some responses were cached.

Zero means the target was absent from the first six results. For the controls, zero means no results.

## Original questions

| Query | Target | Public | Previous PR | Revised PR | Added seconds |
|---|---|---:|---:|---:|---:|
| lying for the sake of peace | Yevamot 65b | 0 | 1 | 1 | 0.48 |
| lying for the sake of peace (Yevamot) | Yevamot 65b | 0 | 1 | 1 | 0.44 |
| may I lie to keep the peace | Yevamot 65b | 0 | 1 | 1 | 0.49 |
| alter the truth for the sake of peace | Yevamot 65b | 0 | 1 | 1 | 0.50 |
| saving a life overrides Shabbat | Yoma 85b | 3 | 3 | 3 | 0.00 |
| the oven of Akhnai | Bava Metzia 59b | 0 | 0 | 1 | 0.46 |
| embarrassing someone in public is like shedding blood | Bava Metzia 58b | 0 | 0 | 1 | 0.65 |
| the world stands on three things | Pirkei Avot 1:2 | 1 | 1 | 1 | 0.46 |
| love your neighbor as yourself | Leviticus 19:18 | 0 | 1 | 1 | 0.45 |
| honor your father and your mother | Exodus 20:12 | 1 | 1 | 1 | 0.47 |
| if I am not for myself who is for me | Pirkei Avot 1:14 | 1 | 1 | 1 | 0.00 |
| what is hateful to you do not do to your fellow | Shabbat 31a | 0 | 0 | 1 | 0.47 |
| visiting the sick takes away one sixtieth of the illness | Nedarim 39b | 0 | 0 | 1 | 0.50 |
| welcoming guests is greater than receiving the divine presence | Shabbat 127a | 2 | 2 | 2 | 0.49 |
| לא בשמים היא | Deuteronomy 30:12 | 0 | 0 | 2 | 0.45 |
| שמע ישראל | Deuteronomy 6:4 | 0 | 1 | 1 | 0.45 |
| do not stand idly by the blood of your neighbor | Leviticus 19:16 | 0 | 0 | 1 | 0.45 |
| justice justice shall you pursue | Deuteronomy 16:20 | 3 | 3 | 3 | 0.00 |
| the beginning of wisdom is fear of the Lord | Proverbs 9:10 | 0 | 0 | 2 | 0.45 |
| the reward for a mitzvah is a mitzvah | Pirkei Avot 4:2 | 0 | 0 | 1 | 0.71 |
| all Israel are responsible for one another | Shevuot 39a | 0 | 0 | 0 | 0.47 |
| a time to be born and a time to die | Ecclesiastes 3:2 | 0 | 1 | 1 | 0.46 |
| the Torah is not in heaven | Deuteronomy 30:12 | 0 | 0 | 0 | 0.00 |
| who is rich one who is happy with his portion | Pirkei Avot 4:1 | 0 | 0 | 1 | 0.46 |
| quantum microprocessor lithography | control, result count | 0 | 0 | 0 | 0.00 |
| zqxvplm trwqzz (Yevamot) | control, result count | 0 | 0 | 0 | 0.00 |

## Additional questions

| Query | Target | Public | Previous PR | Revised PR | Added seconds |
|---|---|---:|---:|---:|---:|
| Am I my brother's keeper | Genesis 4:9 | 0 | 0 | 0 | 0.50 |
| an eye for an eye a tooth for a tooth | Exodus 21:24 | 0 | 0 | 0 | 0.45 |
| you shall be holy for I am holy | Leviticus 19:2 | 0 | 0 | 0 | 0.47 |
| choose life so that you and your children may live | Deuteronomy 30:19 | 0 | 0 | 1 | 0.45 |
| a soft answer turns away wrath | Proverbs 15:1 | 0 | 0 | 0 | 0.44 |
| who is wise one who learns from everyone | Pirkei Avot 4:1 | 0 | 0 | 1 | 0.44 |
| the day is short and the work is great | Pirkei Avot 2:15 | 1 | 1 | 1 | 0.43 |
| everything is in the hands of heaven except fear of heaven | Berakhot 33b | 2 | 2 | 2 | 0.00 |
| these and those are the words of the living God | Eruvin 13b | 1 | 1 | 1 | 0.00 |
| ואהבת לרעך כמוך | Leviticus 19:18 | 2 | 2 | 2 | 0.43 |
| צדק צדק תרדף | Deuteronomy 16:20 | 5 | 1 | 1 | 0.43 |
| אין חדש תחת השמש | Ecclesiastes 1:9 | 0 | 0 | 0 | 0.00 |
