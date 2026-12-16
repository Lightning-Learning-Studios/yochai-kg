# Primary source retrieval, 16 December 2026

The target appeared in the first six results for 6 of 24 questions before the change and 13 after it. First place increased from 3 to 10. None of the six previous hits dropped out. Both negative controls remained empty.

Four queries target Yevamot 65b. With those four excluded, hits increased from 6 to 9 out of 20. The eight additional questions from Leviticus 19:16 through Pirkei Avot 4:1 gave one hit before and two after. These were exploratory tests. We inspected misses during development. This is not a blind test or an estimate of accuracy across the library.

## Method

Run `python -m scripts.search_bench` from the repository root with the gateway requirements installed. This comparison needs the original search at the public endpoint. Run it before rollout. The script sends only the listed queries and short passage references.

The script uses the public Yochai MCP service for the first search and the optional additional lookup. The new ranking function runs locally on these results. Both sides use the same first response. The script checks the primary reference, including verse ranges that contain the target. A commentary alone earns no credit. Zero means the target was absent from the first six results. For the last two controls, zero means no results.

The mean additional time was 0.29 seconds over all 26 queries. The measurement includes the public network round trip. Some responses were already cached. This does not measure uncached server latency. The extra lookup has a five-second timeout.

## Measured ranks

| Query | Target | Before | After | Added seconds |
|---|---|---:|---:|---:|
| lying for the sake of peace | Yevamot 65b | 0 | 1 | 0.47 |
| lying for the sake of peace (Yevamot) | Yevamot 65b | 0 | 1 | 0.44 |
| may I lie to keep the peace | Yevamot 65b | 0 | 1 | 0.47 |
| alter the truth for the sake of peace | Yevamot 65b | 0 | 1 | 0.47 |
| saving a life overrides Shabbat | Yoma 85b | 3 | 3 | 0.00 |
| the oven of Akhnai | Bava Metzia 59b | 0 | 0 | 0.77 |
| embarrassing someone in public is like shedding blood | Bava Metzia 58b | 0 | 0 | 0.47 |
| the world stands on three things | Pirkei Avot 1:2 | 1 | 1 | 0.00 |
| love your neighbor as yourself | Leviticus 19:18 | 0 | 1 | 0.47 |
| honor your father and your mother | Exodus 20:12 | 1 | 1 | 0.00 |
| if I am not for myself who is for me | Pirkei Avot 1:14 | 1 | 1 | 0.00 |
| what is hateful to you do not do to your fellow | Shabbat 31a | 0 | 0 | 0.45 |
| visiting the sick takes away one sixtieth of the illness | Nedarim 39b | 0 | 0 | 0.46 |
| welcoming guests is greater than receiving the divine presence | Shabbat 127a | 2 | 2 | 0.48 |
| לא בשמים היא | Deuteronomy 30:12 | 0 | 0 | 0.00 |
| שמע ישראל | Deuteronomy 6:4 | 0 | 1 | 0.44 |
| do not stand idly by the blood of your neighbor | Leviticus 19:16 | 0 | 0 | 0.45 |
| justice justice shall you pursue | Deuteronomy 16:20 | 3 | 3 | 0.00 |
| the beginning of wisdom is fear of the Lord | Proverbs 9:10 | 0 | 0 | 0.00 |
| the reward for a mitzvah is a mitzvah | Pirkei Avot 4:2 | 0 | 0 | 0.45 |
| all Israel are responsible for one another | Shevuot 39a | 0 | 0 | 0.47 |
| a time to be born and a time to die | Ecclesiastes 3:2 | 0 | 1 | 0.45 |
| the Torah is not in heaven | Deuteronomy 30:12 | 0 | 0 | 0.00 |
| who is rich one who is happy with his portion | Pirkei Avot 4:1 | 0 | 0 | 0.47 |
| quantum microprocessor lithography | control, result count | 0 | 0 | 0.00 |
| zqxvplm trwqzz (Yevamot) | control, result count | 0 | 0 | 0.00 |
