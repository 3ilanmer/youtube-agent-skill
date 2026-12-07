---
name: yt-plan
description: >-
  Plan a week or a month of YouTube uploads - what to post, when, and in
  what order, sized to the creator's actual capacity. Use for "plan my
  week", "content calendar", "what should I post", "I have no idea what to
  make next".
---

# yt-plan

A plan that does not fit the week is a list of regrets. Ask two questions before writing anything:
**how many hours do you actually have**, and **what is already half-made**.

## Before you write

1. Read `~/.claude/youtube/voice.md` if it exists. That is the user's voice profile: how they talk
   on camera, the words they never use, who they are talking to, what they will not claim. If it
   does not exist, ask for **three of their own videos**, read or transcribe them, infer the voice,
   and write the file. A script in the wrong voice is worse than no script, because they have to
   read it out loud.
2. Never invent a number, a result or a source. If a figure would strengthen it and you do not have
   one, ask for it or write the line without it.
3. Write in the channel's language. `voice.md` names it (`tr`, `en` or `tr+en`); if it does not,
   use the language the user writes to you in. Pass the same value to every tool as `--lang`
   (`auto` detects it from the text). Turkish is first-class here, not a translation: Turkish
   hooks, Turkish filler words and Turkish title rules, with "sen"/"siz" kept as `voice.md` says.

## The shape of a week

- **One anchor.** The video the week is for. It gets the most time and it goes out on the day the
  channel's own analytics say is best - ask for that, do not assume Tuesday.
- **One cheap one.** Built from something that exists: a clip, a reaction, a follow-up to the
  comment that got the most replies last week.
- **Shorts from the anchor.** Three, cut from the long video, not written separately. `/yt-shorts`
  finds them.

Three uploads on a seven-day week, not seven. A plan that posts daily is not a plan anyone
recognises, and the empty days are what make the filled ones survive a bad week.

## What to hand back

A table: day, format, working title, the one sentence it promises, and what already exists for it.
Then the honest line at the bottom - how many hours this costs, and what to drop first if the week
goes wrong.

## Metricool (optional): best times and draft posts

If the **Metricool** connector is attached:

1. `getBrandSettings` gives the brand's `blogId` and timezone.
2. `getBestTimeToPostByNetwork` with `socialNetwork: "youtube"` over the coming week answers "which
   day and hour is best" from the channel's own data. Use it for the anchor's slot instead of
   asking, and say the times in the brand's timezone.
3. Only after the user approves the table, and only if they ask for it in Metricool, create one
   post per row with `createScheduledPost` as a **draft**: in `info` set `"draft": true`,
   `"autoPublish": false`, and in `youtubeData` set `"privacy": "private"`, the working title as
   `title`, `"type": "video"` or `"short"`. Ask whether it is made for kids rather than guessing.
   A YouTube post needs a video file; when a row has none yet, Metricool may refuse the draft -
   leave that row in the table and say so instead of attaching anything else.

Never call `createScheduledPost` without `"draft": true`, never `createScheduledPostForReview`,
and never `updateScheduledPost` to take a draft live. Going live is the user's click in Metricool.

## The gate

Nothing here publishes. This skill writes and you publish. Every output ends in a block the user
copies, and the last line of every run is the question: **ship it, or change it?**
