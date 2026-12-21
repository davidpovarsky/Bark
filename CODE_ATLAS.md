# Bark · הודעות והתראות

<!-- code-atlas-live-sync-20261221 -->
## קטלוג חי לענף הנוכחי (`upstream-sync/Bark-20261222`)

- **מאגר:** `davidpovarsky/Bark` · **ענף:** `upstream-sync/Bark-20261222` · **בסיס מסונכרן:** `e8c37d63cd29` · **תאריך סנכרון:** `2026-12-21`
- **סה״כ נתיבים במעקב (אחרי ניקיון):** `417` · **תיקיות קוד:** `21`
- **קבצי הקטלוג החי:** [תיקיות מימוש](.github/code-atlas/current/MODULES.md) · [עץ מלא](.github/code-atlas/current/TREE.txt) · [מפתח נתיבים](.github/code-atlas/current/paths.tsv) · [הצהרות קוד](.github/code-atlas/current/symbols.tsv)
- **כללי נקיות וראיות:** [`EVIDENCE_ARCHIVE.md`](EVIDENCE_ARCHIVE.md) · [`.github/workflows/evidence-hygiene-guard.yml`](.github/workflows/evidence-hygiene-guard.yml)

### עץ ברמה העליונה (upstream-sync/Bark-20261222)

```text
  .github/  (5)
  .gitignore
  AGENTS.md
  Bark/  (141)
  Bark.xcodeproj/  (8)
  Bark.xcworkspace/  (3)
  BarkTests/  (3)
  BarkWatch/  (32)
  CLAUDE.md
  CODE_ATLAS.md
  Common/  (36)
  Controller/  (23)
  EVIDENCE_ARCHIVE.md
  Gemfile
  LICENSE
  Model/  (6)
  NotificationContentExtension/  (5)
  NotificationServiceExtension/  (16)
  Podfile
  Podfile.lock
  README.ja.md
  README.md
  README.zh.md
  Sounds/  (32)
  UPSTREAM_FORK.md
  View/  (44)
  Widget/  (10)
  check_unused_translations.py
  docs/  (36)
  fastlane/  (3)
```

### התפלגות נתיבים (upstream-sync/Bark-20261222)

| סוג משוער | כמות | דוגמאות |
|---|---:|---|
| משאבים ונכסים | 185 | `.gitignore` · `Bark.xcodeproj/project.xcworkspace/contents.xcworkspacedata` |
| מסכים וממשק | 83 | `Bark/Assets.xcassets/copyTest.imageset/preview_copy@3x.png` · `Bark/Assets.xcassets/copyTest.imageset/preview_copy_dark@3x.png` |
| מימוש | 48 | `Bark/AppDelegate+Realm.swift` · `Bark/AppDelegate.swift` |
| תיעוד | 34 | `AGENTS.md` · `CLAUDE.md` |
| שירותים וליבה | 28 | `Bark/Intents/OptionsProvider.swift` · `BarkWatch/App/PhoneSyncManager.swift` |
| בנייה וכלים | 25 | `.github/FUNDING.yml` · `.github/workflows/deploy-docs.yaml` |
| מודלים וחוזים | 10 | `BarkWatch/Model/AppModel.swift` · `BarkWatch/Model/MessageList.swift` |
| בדיקות | 4 | `BarkTests/BarkTests.swift` · `BarkTests/Info.plist` |
<!-- /code-atlas-live-sync-20261221 -->

[תיקיות מימוש](.github/code-atlas/MODULES.md) · [עץ מלא](.github/code-atlas/TREE.txt) · [מפתח נתיבים](.github/code-atlas/paths.tsv) · [הצהרות נבחרות](.github/code-atlas/symbols.tsv)

**בחירת גרסה** · המדריך להלן מתייחס לענף ברירת המחדל `master`. לפני עריכה השוו את ענף העבודה ואת מזהה הגרסה. המפה מתעדת את מבנה הפרויקט ואינה מעניקה הרשאות כתיבה.

**davidpovarsky/Bark** · [עץ הגרסה](https://github.com/davidpovarsky/Bark/tree/1600b82e8121d1ae300e7ffb7e5362475d706786/) · 371 נתיבים

`master` · `1600b82e8121d1ae300e7ffb7e5362475d706786`

מקור ההשוואה — [Finb/Bark](https://github.com/Finb/Bark/tree/4fbac547ba1a537557955ee950d250c48154c34d) · 4fbac547ba1a537557955ee950d250c48154c34d

## משימה לדוגמה · הצגת הודעה שנשמרה בארכיון

| תפקיד | מקום בעץ | דוגמה או הצהרה | השוואת הדוגמה |
|---|---|---|---|
| עיבוד ארכיון | [`NotificationServiceExtension/Processor/ArchiveProcessor.swift`](https://github.com/davidpovarsky/Bark/blob/1600b82e8121d1ae300e7ffb7e5362475d706786/NotificationServiceExtension/Processor/ArchiveProcessor.swift) | ↩ [ArchiveProcessor](https://github.com/davidpovarsky/Bark/blob/1600b82e8121d1ae300e7ffb7e5362475d706786/NotificationServiceExtension/Processor/ArchiveProcessor.swift#L12) | זהה למקור |
| מודל | [`Model/Message.swift`](https://github.com/davidpovarsky/Bark/blob/1600b82e8121d1ae300e7ffb7e5362475d706786/Model/Message.swift) | ↩ [Message](https://github.com/davidpovarsky/Bark/blob/1600b82e8121d1ae300e7ffb7e5362475d706786/Model/Message.swift#L13) | זהה למקור |
| פריט | [`Model/MessageItemModel.swift`](https://github.com/davidpovarsky/Bark/blob/1600b82e8121d1ae300e7ffb7e5362475d706786/Model/MessageItemModel.swift) | ↩ [MessageItemModel](https://github.com/davidpovarsky/Bark/blob/1600b82e8121d1ae300e7ffb7e5362475d706786/Model/MessageItemModel.swift#L19) | זהה למקור |
| רשימה | [`View/MessageList`](https://github.com/davidpovarsky/Bark/tree/1600b82e8121d1ae300e7ffb7e5362475d706786/View/MessageList) | [`View/MessageList/MessageItemView.swift`](https://github.com/davidpovarsky/Bark/blob/1600b82e8121d1ae300e7ffb7e5362475d706786/View/MessageList/MessageItemView.swift) [MessageItemView](https://github.com/davidpovarsky/Bark/blob/1600b82e8121d1ae300e7ffb7e5362475d706786/View/MessageList/MessageItemView.swift#L15) | זהה למקור |
| בדיקות | [`BarkTests`](https://github.com/davidpovarsky/Bark/tree/1600b82e8121d1ae300e7ffb7e5362475d706786/BarkTests) | [`BarkTests/BarkTests.swift`](https://github.com/davidpovarsky/Bark/blob/1600b82e8121d1ae300e7ffb7e5362475d706786/BarkTests/BarkTests.swift) [BarkTests](https://github.com/davidpovarsky/Bark/blob/1600b82e8121d1ae300e7ffb7e5362475d706786/BarkTests/BarkTests.swift#L11) | זהה למקור |

בדקו הודעה ללא כותרת והצגה חוזרת מהרשימה. התאמת תצוגה שייכת ליישום, עיבוד לפני מסירה להרחבה.

## איפה משלבים שינוי

| תפקיד | מקום בעץ | דוגמה או הצהרה | השוואת הדוגמה |
|---|---|---|---|
| מחזור חיי יישום | [`Bark/AppDelegate.swift`](https://github.com/davidpovarsky/Bark/blob/1600b82e8121d1ae300e7ffb7e5362475d706786/Bark/AppDelegate.swift) | ↩ [AppDelegate](https://github.com/davidpovarsky/Bark/blob/1600b82e8121d1ae300e7ffb7e5362475d706786/Bark/AppDelegate.swift#L17) | נתיב משותף שהשתנה |
| בית | [`View/Home`](https://github.com/davidpovarsky/Bark/tree/1600b82e8121d1ae300e7ffb7e5362475d706786/View/Home) | [`View/Home/HomeFlatButton.swift`](https://github.com/davidpovarsky/Bark/blob/1600b82e8121d1ae300e7ffb7e5362475d706786/View/Home/HomeFlatButton.swift) [HomeFlatButton](https://github.com/davidpovarsky/Bark/blob/1600b82e8121d1ae300e7ffb7e5362475d706786/View/Home/HomeFlatButton.swift#L12) | זהה למקור |
| עיבוד התראות | [`NotificationServiceExtension/Processor`](https://github.com/davidpovarsky/Bark/tree/1600b82e8121d1ae300e7ffb7e5362475d706786/NotificationServiceExtension/Processor) | [`NotificationServiceExtension/Processor/CallProcessor.swift`](https://github.com/davidpovarsky/Bark/blob/1600b82e8121d1ae300e7ffb7e5362475d706786/NotificationServiceExtension/Processor/CallProcessor.swift) [CallProcessor](https://github.com/davidpovarsky/Bark/blob/1600b82e8121d1ae300e7ffb7e5362475d706786/NotificationServiceExtension/Processor/CallProcessor.swift#L13) | זהה למקור |
| ווידג׳טים | [`Widget`](https://github.com/davidpovarsky/Bark/tree/1600b82e8121d1ae300e7ffb7e5362475d706786/Widget) | [`Widget/Widget.swift`](https://github.com/davidpovarsky/Bark/blob/1600b82e8121d1ae300e7ffb7e5362475d706786/Widget/Widget.swift) [Provider](https://github.com/davidpovarsky/Bark/blob/1600b82e8121d1ae300e7ffb7e5362475d706786/Widget/Widget.swift#L13) | זהה למקור |
| פעולות | [`Bark/Intents`](https://github.com/davidpovarsky/Bark/tree/1600b82e8121d1ae300e7ffb7e5362475d706786/Bark/Intents) | [`Bark/Intents/PushResponse.swift`](https://github.com/davidpovarsky/Bark/blob/1600b82e8121d1ae300e7ffb7e5362475d706786/Bark/Intents/PushResponse.swift) [PushResponse](https://github.com/davidpovarsky/Bark/blob/1600b82e8121d1ae300e7ffb7e5362475d706786/Bark/Intents/PushResponse.swift#L9) | זהה למקור |

הטבלה מתארת סדר בדיקה מומלץ. הדוגמאות בתיקיות הן נקודות עיון. התאימו את השינוי למחלקה או לממשק הקיימים לאחר בדיקת הקריאות והבעלות.

## לפני כתיבה ובדיקות

1. בדקו את הענף ואת השינויים המקומיים. קראו את הוראות המאגר והוראות התיקיות החלות על הקובץ. [`AGENTS.md`](https://github.com/davidpovarsky/Bark/blob/1600b82e8121d1ae300e7ffb7e5362475d706786/AGENTS.md)
2. השוו את שורות היעד למקור ולהיסטוריה. שמרו את קוד המקור ואת החוזים הקיימים. הרחבה מקומית שייכת לשכבת הפורק. נתיב חדש או שונה אינו הוכחת בעלות.
3. ודאו שהקובץ נכלל ביעד, בחבילה או ברישום הנכון. [`Bark.xcodeproj/project.pbxproj`](https://github.com/davidpovarsky/Bark/blob/1600b82e8121d1ae300e7ffb7e5362475d706786/Bark.xcodeproj/project.pbxproj)
4. התחילו בבדיקה הקרובה לפעולה, שחזרו את המקרה המקורי והוסיפו מקרה גבול. [`BarkTests`](https://github.com/davidpovarsky/Bark/tree/1600b82e8121d1ae300e7ffb7e5362475d706786/BarkTests) · [`BarkTests/BarkTests.swift`](https://github.com/davidpovarsky/Bark/blob/1600b82e8121d1ae300e7ffb7e5362475d706786/BarkTests/BarkTests.swift) · [`BarkTests/MessageDeleteTimeRangeTest.swift`](https://github.com/davidpovarsky/Bark/blob/1600b82e8121d1ae300e7ffb7e5362475d706786/BarkTests/MessageDeleteTimeRangeTest.swift)
5. ודאו שההפרש כולל רק את השינוי שלכם. תעדו גרסה, קבצים ובדיקות בפועל.

```sh
git status --short --branch
git rev-parse HEAD
git log -5 --oneline -- "NotificationServiceExtension/Processor/ArchiveProcessor.swift"
git diff --check
```

## עץ ברמה העליונה

```text
  .github/  (4)
  AGENTS.md
  Bark/  (141)
  Bark.xcodeproj/  (5)
  Bark.xcworkspace/  (3)
  BarkTests/  (3)
  Common/  (32)
  Controller/  (23)
  Model/  (6)
  NotificationContentExtension/  (5)
  NotificationServiceExtension/  (15)
  Sounds/  (32)
  View/  (44)
  Widget/  (10)
  docs/  (35)
  fastlane/  (3)
```

## אינדקס לפי שמות ונתיבים

| סוג משוער | כמות | דוגמאות |
|---|---:|---|
| בנייה וכלים | 21 | [`Podfile.lock`](https://github.com/davidpovarsky/Bark/blob/1600b82e8121d1ae300e7ffb7e5362475d706786/Podfile.lock) · [`Bark/Info.plist`](https://github.com/davidpovarsky/Bark/blob/1600b82e8121d1ae300e7ffb7e5362475d706786/Bark/Info.plist) |
| בדיקות | 4 | [`BarkTests/BarkTests.swift`](https://github.com/davidpovarsky/Bark/blob/1600b82e8121d1ae300e7ffb7e5362475d706786/BarkTests/BarkTests.swift) · [`BarkTests/MessageDeleteTimeRangeTest.swift`](https://github.com/davidpovarsky/Bark/blob/1600b82e8121d1ae300e7ffb7e5362475d706786/BarkTests/MessageDeleteTimeRangeTest.swift) |
| מימוש נוסף | 42 | [`Bark/AppDelegate.swift`](https://github.com/davidpovarsky/Bark/blob/1600b82e8121d1ae300e7ffb7e5362475d706786/Bark/AppDelegate.swift) · [`NotificationServiceExtension/Processor/CallProcessor.swift`](https://github.com/davidpovarsky/Bark/blob/1600b82e8121d1ae300e7ffb7e5362475d706786/NotificationServiceExtension/Processor/CallProcessor.swift) |
| מצב ובקרים | 30 | [`Bark/Intents/OptionsProvider.swift`](https://github.com/davidpovarsky/Bark/blob/1600b82e8121d1ae300e7ffb7e5362475d706786/Bark/Intents/OptionsProvider.swift) · [`View/SoundCellViewModel.swift`](https://github.com/davidpovarsky/Bark/blob/1600b82e8121d1ae300e7ffb7e5362475d706786/View/SoundCellViewModel.swift) |
| ניווט ופעולות | 5 | [`Widget/WidgetConfigurationIntent.swift`](https://github.com/davidpovarsky/Bark/blob/1600b82e8121d1ae300e7ffb7e5362475d706786/Widget/WidgetConfigurationIntent.swift) · [`Bark/Intents/PushResponse.swift`](https://github.com/davidpovarsky/Bark/blob/1600b82e8121d1ae300e7ffb7e5362475d706786/Bark/Intents/PushResponse.swift) |
| שירותים וגישור | 3 | [`Common/Client.swift`](https://github.com/davidpovarsky/Bark/blob/1600b82e8121d1ae300e7ffb7e5362475d706786/Common/Client.swift) · [`NotificationServiceExtension/NotificationService.swift`](https://github.com/davidpovarsky/Bark/blob/1600b82e8121d1ae300e7ffb7e5362475d706786/NotificationServiceExtension/NotificationService.swift) |
| מודלים וחוזים | 8 | [`Model/Message.swift`](https://github.com/davidpovarsky/Bark/blob/1600b82e8121d1ae300e7ffb7e5362475d706786/Model/Message.swift) · [`Model/MessageItemModel.swift`](https://github.com/davidpovarsky/Bark/blob/1600b82e8121d1ae300e7ffb7e5362475d706786/Model/MessageItemModel.swift) |
| רכיבי ממשק | 28 | [`Widget/Widget.swift`](https://github.com/davidpovarsky/Bark/blob/1600b82e8121d1ae300e7ffb7e5362475d706786/Widget/Widget.swift) · [`Widget/SimpleEntry.swift`](https://github.com/davidpovarsky/Bark/blob/1600b82e8121d1ae300e7ffb7e5362475d706786/Widget/SimpleEntry.swift) |
| מסכים ותצוגה | 16 | [`View/MessageList/MessageItemView.swift`](https://github.com/davidpovarsky/Bark/blob/1600b82e8121d1ae300e7ffb7e5362475d706786/View/MessageList/MessageItemView.swift) · [`View/MessageList/CustomTapTextView.swift`](https://github.com/davidpovarsky/Bark/blob/1600b82e8121d1ae300e7ffb7e5362475d706786/View/MessageList/CustomTapTextView.swift) |

העץ משקף את גרסת המקור שלפני הוספת המדריך. הסיווג האוטומטי הוא כלי איתור. סימוני ההצהרות נלקחו מסריקה טקסטואלית של קובצי מפתח לפי מזהה Git. היקף הבדיקות במדריך הוא המלצה בלבד.
