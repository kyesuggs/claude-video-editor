# Posting (only after their yes, one video at a time)

Scheduling goes through Zernio (zernio.com, has a free plan), the same way for every platform. Posting by hand in the app always works too.

## One-time
They make a Zernio account and connect their social accounts there themselves. Then, with their yes, add the connector to Claude Code: `claude mcp add --transport http zernio https://mcp.zernio.com/mcp`, restart Claude Code, type `/mcp` and sign in. Never connect accounts, change Zernio settings or buy anything for them. If something needs a paid plan, say so.

## Each video
1. The checks passed (exit 0) and they have watched the file with sound on.
2. Write one caption: first line is the hook, 1-3 short lines, their ending line from `brain/profile.md`, at most 3 hashtags. Claim nothing the video does not say.
3. Write a one-line forecast in `brain/scoreboard.csv` (views you expect and why).
4. Ask for their yes in one message: the file, the exact caption, the cover, and the exact day and time with their time zone for each platform. "Schedule this? 1. Yes (Recommended) 2. Change something". A yes covers only that video, caption and time. If anything changes, ask again.
5. Check today's date and time first: a time in the past posts right away, so never send one.
6. Upload through Zernio (an upload link they open, or the connector's upload tool) and schedule it.
7. Prove it: read the scheduled post back from Zernio and show them platform, time and the start of the caption. If you cannot read it back, say "not confirmed".
8. Add the scoreboard row. Next session, get the live link; fill day-1 and day-7 numbers when they exist. If Zernio gives no numbers, ask them to read them from the app.

## When it fails
If the Zernio connector is missing, sign-in fails, or a schedule is rejected: say so plainly with the error, retry once at most, then stop. Log it in `brain/scoreboard.csv` (`status` = `not scheduled`, the reason in `notes`) and hand them the file to post by hand: the full path of `out/edit.mp4`, the cover, the caption as plain text to paste, and the time to post. Never say it is scheduled unless you read it back.
