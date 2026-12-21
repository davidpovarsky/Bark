# Bark · מפת קוד וקטלוג מאגר

<!-- code-atlas-live-sync-20261221 -->
## קטלוג חי לענף הנוכחי (`codex/shortcuts-hub-mcp-code-expiry-20261215`)

- **מאגר:** `davidpovarsky/Bark` · **ענף:** `codex/shortcuts-hub-mcp-code-expiry-20261215` · **בסיס מסונכרן:** `d80fd6dd22f5` · **תאריך סנכרון:** `2026-12-21`
- **סה״כ נתיבים במעקב (אחרי ניקיון):** `536` · **תיקיות קוד:** `46`
- **קבצי הקטלוג החי:** [תיקיות מימוש](.github/code-atlas/current/MODULES.md) · [עץ מלא](.github/code-atlas/current/TREE.txt) · [מפתח נתיבים](.github/code-atlas/current/paths.tsv) · [הצהרות קוד](.github/code-atlas/current/symbols.tsv)
- **כללי נקיות וראיות:** [`EVIDENCE_ARCHIVE.md`](EVIDENCE_ARCHIVE.md) · [`.github/workflows/evidence-hygiene-guard.yml`](.github/workflows/evidence-hygiene-guard.yml)

### עץ ברמה העליונה (codex/shortcuts-hub-mcp-code-expiry-20261215)

```text
  .github/  (7)
  .gitignore
  AGENTS.md
  Bark/  (141)
  Bark.xcodeproj/  (5)
  Bark.xcworkspace/  (3)
  BarkTests/  (3)
  CLAUDE.md
  Common/  (32)
  Controller/  (23)
  EVIDENCE_ARCHIVE.md
  Gemfile
  Integration/  (40)
  LICENSE
  Model/  (6)
  NotificationContentExtension/  (5)
  NotificationServiceExtension/  (15)
  Podfile
  Podfile.lock
  README.md
  README.zh.md
  Sounds/  (32)
  Vendor/  (121)
  View/  (44)
  Widget/  (10)
  check_unused_translations.py
  docs/  (35)
  fastlane/  (3)
```

### התפלגות נתיבים (codex/shortcuts-hub-mcp-code-expiry-20261215)

| סוג משוער | כמות | דוגמאות |
|---|---:|---|
| משאבים ונכסים | 223 | `.gitignore` · `Bark.xcodeproj/project.xcworkspace/contents.xcworkspacedata` |
| מסכים וממשק | 108 | `Bark/Assets.xcassets/copyTest.imageset/preview_copy@3x.png` · `Bark/Assets.xcassets/copyTest.imageset/preview_copy_dark@3x.png` |
| מימוש | 81 | `Bark/AppDelegate+Realm.swift` · `Bark/AppDelegate.swift` |
| תיעוד | 37 | `AGENTS.md` · `CLAUDE.md` |
| בנייה וכלים | 32 | `.github/FUNDING.yml` · `.github/workflows/deploy-docs.yaml` |
| מודלים וחוזים | 27 | `Common/WidgetHistoryModels.swift` · `Integration/Packages/iTorahShortcutsKit/Sources/iTorahShortcutsKit/Models.swift` |
| שירותים וליבה | 25 | `Bark/Intents/OptionsProvider.swift` · `Common/ArchiveSettingManager.swift` |
| בדיקות | 3 | `BarkTests/BarkTests.swift` · `BarkTests/Info.plist` |
<!-- /code-atlas-live-sync-20261221 -->

## לפני כתיבה ובדיקות

1. בדקו את הענף ואת השינויים המקומיים (`git status --short --branch` ו־`git rev-parse HEAD`).
2. קראו את `AGENTS.md` / `CLAUDE.md` ואת `EVIDENCE_ARCHIVE.md` לפני הוספת קבצים.
3. שמרו על הפרדת Upstream/Downstream; אל תשמרו ראיות, לוגים או `.xcresult` בתוך המאגר (שמרו תחת `/mnt/development/projects/agent-evidence/Bark/` או `.reports/`).
4. ודאו שכל קובץ קוד חדש רשום ב־`Package.swift` / `.xcodeproj` / מניפסט הבנייה המתאים.
