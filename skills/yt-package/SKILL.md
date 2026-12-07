---
name: yt-package
description: >-
  Write and lint the title and thumbnail for a YouTube video as one pairing,
  checking truncation, duplication and vagueness before publish. Use for
  "title ideas", "what should I call this", "thumbnail text", "my CTR is
  bad", packaging, or any request to rename or repackage an existing video.
---

# yt-package

The title and the thumbnail are ONE unit. Writing them separately is why most packaging fails: the
thumbnail repeats the title, and half the click surface says the same thing twice.

```bash
python3 title.py --title "..." --thumb "AI RAN IT"
python3 title.py titles.txt            # one per line, ranked
python3 title.py --lang tr --title "..." --thumb "..."   # Turkish hype words, stem-aware duplicates
```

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

## Rules the tool enforces, and why

- **60 characters** is where desktop search truncates, **40** is a mobile home feed. Both are
  reported because they fail differently: a desktop cut loses the tail, a mobile cut can lose the
  subject.
- **The thumbnail must not repeat the title.** Different words, same promise.
- **Three words maximum on the thumbnail.** At feed size a fourth word is a grey smear.
- **A number, a name or a date** beats every adjective available to you.
- **Two all-caps words is the ceiling** before a title reads as spam.

## Write ten, keep two

Generate ten titles, run them all through `title.py`, show the user the top three with their scores
and the specific issue on each. For the winner, write the thumbnail brief: the expression, the
framing, the three words, and what the background has to do to hold contrast at feed size.

## Making the thumbnail (optional, only when asked)

The brief is the deliverable. Turn it into an image only when the user says so, and only with a
connector they have attached. Each one below makes a DRAFT image; none of them uploads anything to
YouTube.

- **Canva** (`create-design`, format `"YouTube Thumbnail"`): the best home for the text, because the
  three words stay an editable layer the user can fix. Put the expression, the framing, the three
  words and the contrast note from the brief into `brief`. If `list-brand-kits` returns a kit, pass
  its id. For a background or a face plate alone, `generate-image` with `LANDSCAPE_16_9`.
- **Higgsfield** (`generate_image`, `aspect_ratio` `16:9`, `model` `"auto"`): for a photographic
  base image. Price it first with `estimate_image_cost` and tell the user the credits before you
  generate. Leave the words out of the prompt and add them in Canva or their editor: AI images
  misspell text, and Turkish letters (ç ğ ı İ ö ş ü) worst of all.

Whatever renders, look at it at feed size, then run the words that ended up on it back through
`title.py --thumb` against the title. A thumbnail that drifted to repeating the title fails here.

## The gate

Nothing here publishes. This skill writes and you publish. Every output ends in a block the user
copies, and the last line of every run is the question: **ship it, or change it?**
