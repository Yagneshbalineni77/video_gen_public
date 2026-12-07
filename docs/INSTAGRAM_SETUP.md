# Instagram auto-posting — one-time setup (≈ 30–45 min)

Our uploader (`python -m social.instagram`) posts Reels through Meta's **official Instagram API with Instagram Login**.
You need: an Instagram **professional** account, a Facebook login, a free **Meta developer** account, and one Meta **app**.
No Facebook Page, no Business Manager, no App Review (the app stays in Development mode and posts to your own account).

## 1. Make the Instagram account professional (2 min, in the Instagram app)
Profile → ☰ → **Settings and activity → Account type and tools → Switch to professional account** → pick
**Creator** (or Business) → any category (e.g. "Education" / "Digital creator") → Done.

## 2. Meta developer account (5 min)
1. Go to **https://developers.facebook.com** and log in with a Facebook account.
2. Click **Get started** → accept the terms → verify your phone/email → role: "Developer".

## 3. Create the app (10 min)
1. **My Apps → Create app**.
2. Use case: **"Manage messaging & content on Instagram"** → Next.
3. Business portfolio: choose **"I don't want to connect a business portfolio yet"** → Next.
4. App name: e.g. `Dextora Publisher` → Create app.

## 4. Connect your Instagram account and get the token (10 min)
1. In the app dashboard: **Use cases → Customize ("Manage messaging & content on Instagram") → API setup with Instagram login**.
2. **Add required permissions**: make sure `instagram_business_basic` and **`instagram_business_content_publish`** are added.
3. Section **"Generate access tokens" → Add account** → log in to the Instagram account from step 1 → allow.
   (If asked: App roles → Roles → **Add People → Instagram Tester** → add the account, then accept the invite in
   Instagram: Settings → Website permissions / Apps and websites → Tester invites.)
4. Click **Generate token** next to the account → copy the token. Also copy the **Instagram user ID** shown next to it
   (a long number).

## 5. Put them in `.env` (never commit, never paste in chat)
```
IG_ACCESS_TOKEN=paste-the-token-here
IG_USER_ID=paste-the-numeric-id-here
IG_API_HOST=graph.instagram.com
IG_SLOTS=10:00,18:00
```

## 6. Test
```
venv\Scripts\python -m social.instagram check                     # shows the account + today's posting quota
venv\Scripts\python -m social.instagram post some_video.mp4 --caption "test"          # dry run
venv\Scripts\python -m social.instagram post some_video.mp4 --caption "test" --live   # really posts
```

## Daily use
```
python -m social.instagram queue add ep05.mp4 --caption-file ep05.caption.txt   # takes the next free slot
python -m social.instagram queue list
python -m social.instagram queue run --live                                     # keeps running, posts when due
```
Windows Task Scheduler alternative: run `python -m social.instagram queue run --live --once` every 15 minutes.

## Notes
- The token lasts **60 days**: run `python -m social.instagram refresh` once a month and put the new token in `.env`.
- Instagram allows **100 API posts per 24 h** per account; `check` shows the usage.
- Reels: 3 s – 15 min, 9:16; the uploader converts anything off-spec (bitrate, codec, fps, size) automatically.
- If the app's token page asks for a Facebook Page, you are in the wrong flow: use **"API setup with Instagram login"**,
  not "with Facebook login".
