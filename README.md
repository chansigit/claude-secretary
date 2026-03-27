<p align="center">
  <img src="https://img.shields.io/badge/platform-macOS-000000?style=for-the-badge&logo=apple&logoColor=white" alt="macOS"/>
  <img src="https://img.shields.io/badge/python-3.10+-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python"/>
  <img src="https://img.shields.io/badge/Claude_Code-Skills-7C3AED?style=for-the-badge&logo=data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHdpZHRoPSIyNCIgaGVpZ2h0PSIyNCIgdmlld0JveD0iMCAwIDI0IDI0IiBmaWxsPSJ3aGl0ZSI+PHBhdGggZD0iTTEyIDJMMiA3bDEwIDUgMTAtNS0xMC01ek0yIDE3bDEwIDUgMTAtNS0xMC01LTEwIDV6TTIgMTJsMTAgNSAxMC01Ii8+PC9zdmc+&logoColor=white" alt="Claude Code"/>
  <img src="https://img.shields.io/badge/license-MIT-green?style=for-the-badge" alt="MIT License"/>
</p>

<h1 align="center">claude-secretary</h1>

<p align="center">
  <strong>A privacy-first, AI-powered personal email, calendar & task management system</strong><br/>
  Built entirely on Mac native apps + <a href="https://claude.ai/claude-code">Claude Code</a> Skills
</p>

<p align="center">
  <a href="#-architecture">Architecture</a> &bull;
  <a href="#-features">Features</a> &bull;
  <a href="#-quick-start">Quick Start</a> &bull;
  <a href="#-design-decisions">Design Decisions</a> &bull;
  <a href="#-languages">Languages</a>
</p>

---

## Highlights

| | |
|---|---|
| **Privacy First** | All data stays on your Mac. Zero network calls for reading. |
| **AI-Powered** | Claude summarizes, categorizes, and prioritizes your inbox. |
| **Multi-Account** | Stanford, Gmail, Outlook, and more in one unified view. |
| **Fast Search** | Local SQLite cache with FTS5 trigram index (CJK supported). |
| **Scriptable** | Every feature is a CLI command, composable with other tools. |

---

## Architecture

```mermaid
graph TB
    subgraph Claude_Code["Claude Code"]
        Skills["Skills<br/><i>email / calendar / digest / tasks</i>"]
    end

    subgraph Scripts["Python CLI Scripts"]
        mail["mac_mail.py"]
        cal["mac_calendar.py"]
        tui["mail_tui.py<br/><i>curses TUI</i>"]
        tasks["tasks.py"]
    end

    subgraph Mac_Native["Mac Native Apps"]
        MailApp["Mail.app"]
        CalApp["Calendar.app"]
    end

    subgraph Storage["Local Storage"]
        db["SQLite + FTS5<br/><i>email cache + search</i>"]
        json["tasks.json"]
        cache["tui_cache/"]
    end

    Skills -->|"orchestrates"| mail
    Skills -->|"orchestrates"| cal
    Skills -->|"orchestrates"| tasks

    mail <-->|"JXA / osascript"| MailApp
    cal <-->|"JXA / osascript"| CalApp

    mail -->|"cache + search"| db
    tui -->|"calls"| mail
    tui -->|"instant startup"| cache
    tasks -->|"read/write"| json

    style Claude_Code fill:#7C3AED,color:#fff,stroke:none
    style Skills fill:#8B5CF6,color:#fff,stroke:none
    style Mac_Native fill:#1a1a1a,color:#fff,stroke:none
    style MailApp fill:#333,color:#fff,stroke:none
    style CalApp fill:#333,color:#fff,stroke:none
    style Storage fill:#065F46,color:#fff,stroke:none
    style db fill:#047857,color:#fff,stroke:none
    style json fill:#047857,color:#fff,stroke:none
    style cache fill:#047857,color:#fff,stroke:none
    style Scripts fill:#1E40AF,color:#fff,stroke:none
    style mail fill:#2563EB,color:#fff,stroke:none
    style cal fill:#2563EB,color:#fff,stroke:none
    style tui fill:#2563EB,color:#fff,stroke:none
    style tasks fill:#2563EB,color:#fff,stroke:none
```

### Data Flow

```mermaid
flowchart LR
    A["Mail.app / Calendar.app<br/><i>locally synced</i>"] -->|"JXA query<br/>(zero network)"| B["Python Scripts"]
    B -->|"cache on read"| C["SQLite + FTS5"]
    B -->|"send via"| A
    D["Claude Code Skills"] -->|"invoke scripts<br/>+ AI reasoning"| B
    C -->|"instant search<br/>(trigram index)"| B
    E["curses TUI"] -->|"calls"| B
    E -->|"cache for<br/>instant startup"| F["tui_cache/"]
```

---

## Features

### Email (`mac_mail.py`)

```bash
mac_mail.py inbox                                    # unified inbox (all accounts)
mac_mail.py list --account Stanford --top 10         # recent emails
mac_mail.py list --account Stanford --unread         # unread only
mac_mail.py list --account Stanford --date 2025-12-31  # specific date (~6mo range)
mac_mail.py list --account Stanford --preview        # with body snippet
mac_mail.py read MAIL_ID --account Stanford          # full content
mac_mail.py search "keyword" --account Stanford      # search (CJK supported)
mac_mail.py send --to x@y.com -s "Hi" -b "Body" --account Stanford
mac_mail.py reply MAIL_ID -b "Thanks" --account Stanford [--all]
mac_mail.py mark read 12345 --account Stanford       # mark read/unread
```

### Calendar (`mac_calendar.py`)

```bash
mac_calendar.py today                   # today's events (with attendees)
mac_calendar.py week                    # next 7 days
mac_calendar.py agenda --days 14        # agenda view grouped by date
mac_calendar.py date 2026-03-30         # specific date
mac_calendar.py range 2026-03-27 2026-04-10
mac_calendar.py search "seminar"        # keyword search
# conflict detection is automatic in all queries
```

### Tasks (`tasks.py`)

```bash
tasks.py add "Submit NSF NOI" --due 2026-04-08 --priority high --from-email 54443
tasks.py list --status todo
tasks.py done 1
tasks.py edit 1 --priority medium --due 2026-04-15
tasks.py delete 2
```

### Interactive TUI (`./mail`)

A full terminal email client with keyboard navigation and instant cache startup:

```
 [Stanford] All ---- 13 emails
    Sender                    Date         Subject
 *  rmg_communications        03-27 17:00  (Apr. 8) NSF FINDERS..
    Christina Gutierrez       03-27 16:57  [rad_onc] Research Tal
    Igor Filippov             03-27 12:29  Re: RNA velocity inter
 ---------------------------------------------------------------
 Up/Down Navigate  Enter Read  r Read  u Unread  / Search  q Quit
 1-4 Switch: Stanford | Gmail | Tsinghua | Outlook  n/a filter
 Loaded 13 emails  [1/13]
```

| Key | Action | Key | Action |
|:---:|--------|:---:|--------|
| `j` `k` | Navigate | `Enter` | Read email |
| `r` | Mark read | `u` | Mark unread |
| `1`-`4` | Switch account | `n` / `a` | Unread / All |
| `/` | Search | `R` | Refresh |
| `PgUp` `PgDn` | Page scroll | `q` | Quit / Back |

### Claude Code Skills

| Skill | Description |
|-------|-------------|
| `/email-microsoft` | Full email operations (read, send, reply, manage) |
| `/calendar-microsoft` | Calendar queries, agenda, and schedule management |
| `/email-digest` | AI-powered inbox summary with categorization and priority |
| `/task-from-email` | Extract action items from emails into local tasks |

---

## Quick Start

```bash
git clone https://github.com/chansigit/claude-secretary.git
cd claude-secretary

python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# Interactive TUI (run in Terminal.app)
./mail

# Or use via Claude Code — open this directory in Claude Code
```

### Requirements

- **macOS** (uses Mail.app and Calendar.app via JXA)
- **Python 3.10+**
- **Mail.app** configured with your email accounts
- **Calendar.app** configured with your calendars
- **[Claude Code](https://claude.ai/claude-code)** (for AI-powered Skills)

---

## Design Decisions

<details>
<summary><b>Why Mac native apps instead of Microsoft Graph API?</b></summary>
<br/>
We initially built a Graph API integration with OAuth2 device code flow and token caching. However, some organization's Azure AD tenants block all third-party app registrations (both public client IDs and user-registered apps). Rather than fighting the auth system, we pivoted to reading from locally synced Mail.app/Calendar.app via JXA — which turned out to be simpler, faster, and more private.
</details>

<details>
<summary><b>Why JXA over AppleScript?</b></summary>
<br/>
JXA (JavaScript for Automation) outputs native JSON, handles arrays/objects cleanly, and avoids AppleScript's string parsing fragility. Both use the same underlying Apple Events bridge.
</details>

<details>
<summary><b>Why SQLite + FTS5 trigram?</b></summary>
<br/>
Emails read through the CLI are cached in SQLite for instant subsequent access. The trigram tokenizer supports substring matching and CJK text (Chinese/Japanese/Korean), which the default <code>unicode61</code> tokenizer handles poorly. Queries under 3 characters automatically fall back to SQL LIKE.
</details>

<details>
<summary><b>Why curses TUI?</b></summary>
<br/>
Built-in Python library, zero dependencies, runs in any terminal. Cached email lists enable instant startup with background refresh via threading.
</details>

---

## Project Structure

```
claude-secretary/
├── CLAUDE.md                          # Claude Code project context
├── README.md
├── mail                               # TUI launcher (chmod +x)
├── requirements.txt
├── .claude/skills/
│   ├── email-microsoft/SKILL.md       # email skill
│   ├── calendar-microsoft/SKILL.md    # calendar skill
│   ├── email-digest/SKILL.md          # AI digest skill
│   └── task-from-email/SKILL.md       # task extraction skill
├── scripts/
│   ├── mac_mail.py                    # email core
│   ├── mac_calendar.py                # calendar core
│   ├── mail_tui.py                    # interactive TUI
│   ├── tasks.py                       # task manager
│   ├── db.py                          # SQLite + FTS5
│   └── deprecated/                    # MS Graph API (backup)
└── data/                              # gitignored
    ├── secretary.db                   # email cache
    ├── tasks.json                     # local tasks
    └── tui_cache/                     # TUI list cache
```

---

## Languages

<details>
<summary><b>:cn: 中文</b></summary>

### claude-secretary

基于 Mac 本地应用（Mail.app + Calendar.app）构建的个人邮件、日历、任务管理系统，通过 Claude Code Skills 实现 AI 驱动的自动化。

**核心特点：**
- **隐私优先** — 所有数据留在本机，读取邮件零网络请求
- **AI 驱动** — Claude 自动摘要、分类、排序邮件优先级
- **多账户统一** — Stanford、Gmail、Outlook、清华校友 一个视图搞定
- **中文搜索** — SQLite FTS5 trigram 分词，完美支持中日韩文本
- **命令行可编程** — 每个功能都是 CLI 命令，可与其他工具组合

**为什么不用 Microsoft Graph API？** Stanford 的 Azure AD 封锁了所有第三方应用注册。我们改为通过 JXA（JavaScript for Automation）直接读取 Mac 本地同步的邮件和日历数据 — 更简单、更快、更隐私。
</details>

<details>
<summary><b>:es: Espanol</b></summary>

### claude-secretary

Sistema personal de gestion de correo, calendario y tareas que se ejecuta completamente en tu Mac. Construido con Claude Code Skills, lee directamente de Mail.app y Calendar.app mediante JXA.

**Caracteristicas:**
- **Privacidad primero** — todos los datos permanecen en tu Mac
- **Impulsado por IA** — Claude resume, categoriza y prioriza tu bandeja de entrada
- **Multi-cuenta** — vista unificada de Stanford, Gmail, Outlook y mas
- **Busqueda rapida** — cache SQLite con indice FTS5 (soporte CJK)
- **TUI interactiva** — cliente de correo en terminal con navegacion por teclado
</details>

<details>
<summary><b>:jp: 日本語</b></summary>

### claude-secretary

Mac ネイティブアプリ（Mail.app + Calendar.app）を活用した、個人向けメール・カレンダー・タスク管理システム。Claude Code Skills による AI 駆動の自動化を実現。

**主な特徴：**
- **プライバシー最優先** — データはすべてローカルに保存、メール読み取り時のネットワーク通信ゼロ
- **AI 駆動** — Claude がメールの要約・分類・優先順位付けを自動実行
- **マルチアカウント統合** — Stanford、Gmail、Outlook などを一つのビューで管理
- **CJK 対応検索** — SQLite FTS5 trigram トークナイザで日本語・中国語・韓国語の全文検索に対応
- **ターミナル TUI** — キーボードで操作するインタラクティブなメールクライアント
</details>

<details>
<summary><b>:kr: 한국어</b></summary>

### claude-secretary

Mac 네이티브 앱(Mail.app + Calendar.app)을 활용한 개인 이메일, 캘린더, 작업 관리 시스템. Claude Code Skills를 통해 AI 기반 자동화를 구현합니다.

**주요 특징:**
- **프라이버시 우선** — 모든 데이터가 Mac에 로컬로 저장, 이메일 읽기 시 네트워크 호출 없음
- **AI 기반** — Claude가 이메일 요약, 분류, 우선순위 지정을 자동으로 수행
- **멀티 계정 통합** — Stanford, Gmail, Outlook 등을 하나의 뷰에서 관리
- **CJK 검색 지원** — SQLite FTS5 trigram 토크나이저로 한국어/중국어/일본어 전문 검색 지원
- **터미널 TUI** — 키보드로 조작하는 인터랙티브 이메일 클라이언트
</details>

<details>
<summary><b>:de: Deutsch</b></summary>

### claude-secretary

Ein persoenliches E-Mail-, Kalender- und Aufgabenverwaltungssystem, das vollstaendig auf deinem Mac laeuft. Erstellt mit Claude Code Skills, liest es direkt aus Mail.app und Calendar.app ueber JXA.

**Eigenschaften:**
- **Datenschutz zuerst** — alle Daten bleiben auf deinem Mac
- **KI-gestuetzt** — Claude fasst zusammen, kategorisiert und priorisiert deinen Posteingang
- **Multi-Konto** — einheitliche Ansicht von Stanford, Gmail, Outlook und mehr
- **Schnelle Suche** — lokaler SQLite-Cache mit FTS5-Index (CJK-Unterstuetzung)
- **Interaktive TUI** — Terminal-E-Mail-Client mit Tastaturnavigation
</details>

<details>
<summary><b>:fr: Francais</b></summary>

### claude-secretary

Systeme personnel de gestion d'emails, de calendrier et de taches fonctionnant entierement sur votre Mac. Construit avec Claude Code Skills, il lit directement depuis Mail.app et Calendar.app via JXA.

**Caracteristiques :**
- **Confidentialite d'abord** — toutes les donnees restent sur votre Mac
- **Propulse par l'IA** — Claude resume, categorise et priorise votre boite de reception
- **Multi-comptes** — vue unifiee de Stanford, Gmail, Outlook et plus
- **Recherche rapide** — cache SQLite local avec index FTS5 (support CJK)
- **TUI interactive** — client mail en terminal avec navigation au clavier
</details>

<details>
<summary><b>:vietnam: Tieng Viet</b></summary>

### claude-secretary

He thong quan ly email, lich va cong viec ca nhan chay hoan toan tren Mac. Duoc xay dung voi Claude Code Skills, doc truc tiep tu Mail.app va Calendar.app thong qua JXA.

**Dac diem:**
- **Bao mat la tren het** — moi du lieu deu luu tren may Mac cua ban
- **Ho tro AI** — Claude tu dong tom tat, phan loai va sap xep thu tu uu tien email
- **Da tai khoan** — giao dien thong nhat cho Stanford, Gmail, Outlook va nhieu hon
- **Tim kiem nhanh** — bo nho cache SQLite voi chi muc FTS5 (ho tro CJK)
- **TUI tuong tac** — ung dung email tren terminal dieu khien bang ban phim
</details>

---

## License

MIT
