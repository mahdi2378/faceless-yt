# Instagram automation — setup guide

Official Meta API পদ্ধতিতে: auto Reel upload, caption/hashtag থেকে post,
comments দেখে reply/hide, আর DM reply। Account safe থাকে, কোনো
password-sharing বা session-bot লাগে না।

## কী কী হবে / হবে না

| হবে (official API) | হবে না (ইচ্ছে করে বানাইনি) |
|---|---|
| Reel / photo / carousel auto-publish (দিনে ১০০টা পর্যন্ত) | Mass follow/unfollow, auto-like strangers |
| Meta app-এ নিজের account-এর জন্য Standard Access-এই চলবে | Scraped number/username-এ mass DM |
| Comments: list, reply, hide/unhide, moderated template reply | অন্যের post-এ automated spam comment |
| DM: যিনি তোমাকে message করেছেন, তাকে reply (২৪ ঘণ্টার window-এর ভেতরে, বা HUMAN_AGENT tag দিয়ে ৭ দিন) | cold DM / unsolicited promotion |
| Insights: reach, views, engagement দেখে best posting time ঠিক করা | Buy-followers / fake engagement panel |
| Trial Reels (non-followers-দের আগে দেখানো), comment prompts, polls | — |

কারণ: দ্বিতীয় কলামের কাজগুলো Meta-র spam / inauthentic-engagement policy
ভাঙে — সাধারণত checkpoint → action block → স্থায়ী ban, আর fake engagement
algorithm reach কমিয়ে দেয়। বৈধ growth-এর টুলস ওপরের কলামেই আছে:
consistency + trial reels + SEO caption + insights।

## One-time setup (তুমি করবে, ~২০ মিনিট)

### 1. Instagram account → professional করো
Instagram app → Settings → Account type and tools → Switch to professional
account → **Creator** (facts/entertainment channel-এর জন্য Creator ঠিক আছে)।
Personal account-এ API publishing হয় না।

### 2. Meta developer app বানাও
1. https://developers.facebook.com/apps → Create App → purpose **Business**।
2. App dashboard → Add product → **Instagram API with Instagram Login**।
   (এই পদ্ধতিতে Facebook Page লাগে না।)
   *বিকল্প:* আগের Facebook Login পদ্ধতি চাইলে linked FB Page লাগবে
   এবং Page Publishing Authorization + 2FA সম্পন্ন করতে হবে — নতুন
   Instagram Login পদ্ধতিই সহজ, এটাই ধরে এগোচ্ছি।
3. Permissions যোগ করো:
   - `instagram_business_basic`
   - `instagram_business_content_publish`
   - (inbox-এর জন্য) `instagram_business_manage_comments`,
     `instagram_business_manage_messages`, `instagram_business_manage_insights`
4. App Roles → তোমার নিজের account-কে app-এর **developer/admin** রাখো।
   তাহলে নিজের account-এর জন্য Standard Access-ই যথেষ্ট — App Review
   লাগে না। (অন্য মানুষের account connect করতে গেলে Advanced Access /
   App Review লাগবে।)

### 3. Long-lived access token নাও
1. Graph API Explorer-এ (developers.facebook.com/tools/explorer) উপরের
   permission গুলো দিয়ে access token generate করো।
2. Short-lived token (~1 ঘণ্টা) exchange করে long-lived (~60 দিন) বানাও:
   ```
   GET https://graph.instagram.com/access_token
     ?grant_type=ig_exchange_token
     &client_secret=<APP_SECRET>
     &access_token=<SHORT_LIVED_TOKEN>
   ```
3. তোমার Instagram user ID খুঁজো: Explorer-এ `/me` call করলেই পাওয়া যাবে।
4. ফাইল বানাও (এই project folder-এ):
   ```bash
   cp instagram.example.json instagram.json   # তারপর igUserId + accessToken বসাও
   chmod 600 instagram.json
   ```
   `instagram.json` কখনো commit/share করো না। টোকেন শেষ হলে ধাপ ২ আবার।

### 4. Video publicly host করো (সবচেয়ে জরুরি ধাপ)
Meta API নিজে file upload নেয় না — তুমি একটা **public https URL** দেবে,
Meta সেখান থেকে curl করে নিয়ে আসবে। Container URL পাওয়ার পর ২৪ ঘণ্টা
বৈধ থাকে, processing-এর সময় URL live থাকতে হবে।
Options: নিজের কোনো static hosting / VPS / object storage-এ `reel.mp4` +
`cover.jpg` রাখো। (Anonymous temp file-host ব্যবহার করো না — delete হয়ে
যাওয়া আর privacy, দুটোই risk।)

> Facebook Login mode-এ `upload_type=resumable` দিয়ে সরাসরি বড় file
> upload করা যায় (`rupload.facebook.com`)। সেটা যোগ করা যাবে যদি
> তুমি FB Page-linked পদ্ধতি বেছে নাও।

## Daily use

```bash
cd ~/projects/faceless-yt

# 1) একই episode থেকে vertical Reel + caption বানাও
python3 make_reel.py --meta episodes/space-facts-01/meta.json

# 2) reel.mp4 আর cover.jpg public URL-এ তোলো, তারপর publish
python3 instagram_upload.py --meta episodes/space-facts-01/ig-meta.json \
    --video-url https://example.com/reels/space-facts-01/reel.mp4 \
    --cover-url https://example.com/reels/space-facts-01/cover.jpg

# trial reel (non-followers আগে দেখবে) চাইলে: --trial যোগ করো
# আগে দেখতে চাইলে: --dry-run

# 3) comments দেখো / reply দাও / hide করো
python3 instagram_inbox.py list-comments --media-id <MEDIA_ID>
python3 instagram_inbox.py reply --comment-id <ID> --text "Thanks for watching!"
python3 instagram_inbox.py hide --comment-id <SPAM_ID>

# 4) DM: যিনি message করেছেন তার conversation দেখে reply
python3 instagram_inbox.py conversations
python3 instagram_inbox.py send-dm --recipient-id <ID> --text "Hi! ..."
# ২৪ ঘণ্টা পার হয়ে গেলে: --human-agent (৭ দিনের window)
```

Scheduled posting: `instagram_upload.py` চালানোটা cron/timer দিয়ে schedule
করলেই হয় (container publish-এর সময়ই তৈরি হয়, তাই আগের থেকে বানিয়ে
রাখা লাগে না)। Example (Termux cron):
```
30 18 * * * cd ~/projects/faceless-yt && python3 instagram_upload.py --meta episodes/<slug>/ig-meta.json --video-url <url>
```

## DM auto-reply (পরের ধাপ, webhook লাগবে)

সম্পূর্ণ automatic DM reply-এর জন্য Meta-কে একটা public HTTPS webhook
endpoint দিতে হয় যেখানে message event আসবে। Phone-এ সেটা host করা যায়
Cloudflare Tunnel দিয়ে (`cloudflared tunnel`), তারপর এই webhook থেকে
keyword match করে `send-dm`-এর মতোই reply পাঠানো যায়। এটা পরের ধাপে
যোগ হবে — তখন তোমার public tunnel URL আর কোন keyword-এ কোন reply
যাবে, সেটা ঠিক করে দিলেই হবে।

## সীমা (Meta-র নিয়ম, জানা জরুরি)

- API দিয়ে দিনে **100 posts** / account (carousel = ১টা post), rolling ২৪ ঘণ্টা
- দিনে 400 media containers; container **24 ঘণ্টায় expire**
- Reel: 3s–15min, ≤300MB, MP4/MOV (H.264/HEVC + AAC), 9:16 recommended
- Caption সর্বোচ্চ **2,200 characters**
- DM reply: standard window **24 ঘণ্টা**; তারপর শুধু HUMAN_AGENT tag দিয়ে, ৭ দিন পর্যন্ত
- Page Publishing Authorization (FB-পদ্ধতিতে) বা 2FA না থাকলে publish আটকাবে

## Troubleshooting

- **`(#100) ... permission`** → permission গুলো token-এ আছে কিনা দেখো;
  দরকারি permission ছাড়া token generate হলে আবার generate করো।
- **Container ERROR / video fetch failed** → video URL public https কিনা,
  শেষে `.mp4` আছে কিনা, আর `ffprobe` দিয়ে দেখো codec H.264/AAC কিনা।
  `make_reel.py` faststart moov atom দিয়ে দেয়, সেটাই ঠিক।
- **Publish blocked: PPA / 2FA** → Facebook Page settings-এ Page Publishing
  Authorization সম্পন্ন করো, দুই account-এই 2FA চালু করো।
- **Token expired (~60 দিন)** → ধাপ ৩ আবার করো (long-lived exchange)।
