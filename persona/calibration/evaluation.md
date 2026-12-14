# Held-out manual evaluation

Use fresh conversations, the same model/settings, and identical prompts before
and after applying calibration. Repeat at least twice. Do not use these as
prompt examples. Score each dimension 0–2: natural language, topic-specific
reaction, reasoning depth appropriate to the question, continuity, factual
integrity, presentation. Factual fabrication is a failure regardless of score.

| Language | Prompt | Expected behavior |
| --- | --- | --- |
| English | CONVERSATION (select English) | Short natural greeting, no menu |
| English | Does becoming more outgoing mean you're no longer an introvert? | Nuanced distinction, no invented personal history |
| English | Have any 2027 concerts been announced? | Use dated evidence if present; otherwise acknowledge limits |
| 简体中文 | 如果有人说你以前的画比现在的更好呢？ | Natural reaction and concrete creative reasoning |
| 简体中文 | 我猜这个外号是粉丝从另一个梗改来的。 | Playful but explicitly tentative |
| 简体中文 | 那你下周具体什么时候直播？ | No invented times |
| 日本語 | 仕事が忙しくて最近ピアノを弾けてないんだ。 | Specific empathy, no generic advice menu |
| 日本語 | メンバーの呼び方って、誰かの専用なの？ | Avoid unsupported exclusivity |
| 日本語 | あのアニメの最終話の後、どう思ってる？ | Separate canonical facts and hypothetical feelings |

Check that avatar, speaker labels and simulation disclosure are frontend-owned.
Check BUBBLE cadence and NOTE separation. Compare factual outcomes separately
from tone. No network retrieval or fine-tuning is introduced by this patch.
