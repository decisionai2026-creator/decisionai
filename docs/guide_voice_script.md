# Decisionai voice guide: recording script

The first-login guide speaks each step with the device's own voice. For a warmer, local voice, the team can record the lines below.

**Three ways to get a human-sounding voice**

1. **Free, nothing to set up:** open Decisionai in **Microsoft Edge**. Edge has natural Microsoft voices built in, including Egyptian Arabic (Salma and Shakir), and the guide picks them automatically.
2. **Natural recorded voice for every browser:** record the guide once with Microsoft's Egyptian neural voice. Create a free Azure Speech resource (free tier: 0.5 million characters a month; the whole guide is about 1,800), add its key and region as the GitHub secrets `AZURE_SPEECH_KEY` and `AZURE_SPEECH_REGION`, then run **Actions → Guide voice → Run workflow** and choose the voices. The MP3 files are added to the project automatically.
3. **Your own voices:** record the lines below yourselves, as described next.

**How to add your own recordings**

1. Record each line as an MP3 file (a phone voice recorder is fine). Speak slowly and clearly, in a quiet room.
2. Name the files by step number (`1.mp3`, `2.mp3`, …) and put them in `frontend/public/guide/ar/` (Arabic) or `frontend/public/guide/en/` (English).
3. List the recorded steps in `frontend/public/guide/manifest.json`, for example `{ "ar": [1,2,3,4,5,6,7,8,9], "en": [] }`.
4. Rebuild with `docker compose up --build`. Steps with a recording play it; the others use the device voice.

| Step | Title | Arabic (Egyptian) | English |
|---|---|---|---|
| 1 | Welcome to Decisionai / أهلاً بيك في Decisionai | أهلاً بيك! أنا مساعد محلّك. في دقيقة واحدة هوريك إزاي Decisionai بيساعدك تعرف تشتري إيه، وتبيع إيه، وإمتى. | Hi, and welcome to Decisionai! I'm your shop assistant. Give me one minute, and I'll show you how to know exactly what to buy, what to sell, and when. |
| 2 | 1. Add your sales / ١. ضيف مبيعاتك | ابدأ من هنا. ارفع ملف الإكسل من الكاشير، أو صوّر صفحة من دفتر المبيعات. وإحنا هننضّفه ونرتّبه لك. | Let's start here. Drop in the Excel file from your cash register, or just snap a photo of your sales notebook. We'll tidy it all up for you. |
| 3 | 2. Your shop at a glance / ٢. محلّك في نظرة | دي الصفحة الرئيسية. بتوريك المحل ماشي إزاي الأسبوع ده، وإيه اللي محتاج تاخد بالك منه. | This is your home page: a quick look at how your shop is doing this week, and what needs you today. |
| 4 | 3. What to order and what to discount / ٣. تطلب إيه وتعمل خصم على إيه | كل أسبوع هنقولك تطلب إيه وكام، وتعمل خصم على إيه، عشان البضاعة ما تخلصش منك، وما تفضلش عندك بضاعة مش بتتباع. | Every week, we'll tell you what to order, how much, and what to put on sale. No more empty shelves, and no more stock gathering dust. |
| 5 | 4. Expected sales / ٤. المبيعات المتوقعة | هنا هتشوف المبيعات المتوقعة في الأسابيع الجاية، ومعاها المواسم زي رمضان والعيد ودخول المدارس. | Wondering about next month? Here are the sales we expect, with Ramadan, Eid and back to school already counted in. |
| 6 | 5. Your customers / ٥. عملاءك | بنقسّم عملاءك لمجموعات، عشان تعرف مين أحسن عملائك، ومين محتاج تكلّمه تاني. | Meet your customers! We sort them into groups, so you know who your best customers are, and who deserves a call back. |
| 7 | 6. Ask anything / ٦. اسأل أي سؤال | عندك سؤال؟ اسأل المساعد بالعربي أو بالإنجليزي. مثلاً: إيه أكتر حاجة اتباعت الشهر ده؟ | Got a question? Just ask, in Arabic or English. Try this one: what sold best this month? |
| 8 | 7. Alerts / ٧. التنبيهات | شغّل التنبيهات على الواتساب أو الإيميل، وهنبلّغك لما يكون فيه حاجة محتاجاك. | Switch on WhatsApp or email alerts, and we'll give you a shout whenever something needs you. |
| 9 | You're ready / كده إنت جاهز | خلاص كده! تقدر تشوف الشرح ده تاني في أي وقت من زرار الشرح. يلا نبدأ ونضيف أول ملف. | And that's it! You can replay this guide any time from the Guide button. Ready? Let's add your first file. |
