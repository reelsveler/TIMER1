---
name: yt-human
description: >-
  The humanizer. Takes the AI tells out of a YouTube script, description,
  title or reply: em dashes, stock AI words, filler and the hidden
  characters AI text carries, then scores it. Works in English and Korean.
  Use for "humanize this", "AI 말투 빼줘", "사람처럼 고쳐줘", "AI 티 나?",
  "this sounds like AI", "make it sound like me", and before any draft from
  another yt- skill goes out.
---

# Humanize

```bash
python3 ~/.claude/skills/yt-human/humanizer.py clean draft.txt -o clean.txt
python3 ~/.claude/skills/yt-human/humanizer.py score draft.txt clean.txt
```

(Plugin or project install: `find ~/.claude . -path '*yt-human/humanizer.py' 2>/dev/null | head -1`.)

Then read it once more as the user would say it out loud, against
`~/.claude/youtube/voice.md`, and fix what still sounds written. The word
lists are in `words.json`: edit them.

## Korean

Korean text is spotted by itself (`--lang ko` or `--lang en` decides by
hand). The script only fixes what rarely changes the meaning: hidden
characters, em dashes, a few phrases, filler at the start of a sentence.
It reports the rest with line numbers, and that part is your job:

1. Run `clean`, then rewrite every line under "직접 고칠 곳" and the stock
   words it names. Keep the user's facts; never add numbers or stories.
   Where a fact is missing, leave `[내 숫자]` for the user.
2. Keep one speech level (해요 or 합니다) as in `voice.md`, and vary the
   endings inside it. Don't turn a 합니다 channel into 해요 just to raise
   the score.
3. Run `score` on both files and show the user the before and after.

The Korean lists are in `words_ko.json`: edit them.
