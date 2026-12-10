# Privacy & Redaction Rules (`ai-review`)

`ai-review` runs 100% locally and read-only. When operating in `--mode public` (external / shareable profile), it enforces a strict release gate so private enterprise details, credentials, and raw prompts never leave your machine.

## 1. Mandatory Secret & PII Scrubbing (Always Active in Both Modes)

All extracted strings (summaries, keywords, project labels, infrastructure names, and narratives) are scanned against these regex patterns and replaced with `<REDACTED:type>`:

| Pattern | Replacement |
| --- | --- |
| `sk-[A-Za-z0-9_-]{20,}` | `<REDACTED:openai-key>` |
| `sk-ant-[A-Za-z0-9_-]{20,}` | `<REDACTED:anthropic-key>` |
| `gh[oprs]_[A-Za-z0-9]{20,}` | `<REDACTED:github-token>` |
| `github_pat_[A-Za-z0-9_]{20,}` | `<REDACTED:github-pat>` |
| `AKIA[0-9A-Z]{16}` | `<REDACTED:aws-key>` |
| `xox[baprs]-[A-Za-z0-9-]{10,}` | `<REDACTED:slack-token>` |
| `https://open\.feishu\.cn/open-apis/bot/v2/hook/[A-Za-z0-9-]+` | `<REDACTED:feishu-webhook>` |
| `Bearer\s+[A-Za-z0-9._\-]{20,}` | `Bearer <REDACTED:token>` |
| `eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}` | `<REDACTED:jwt>` |
| `\b[\w.+-]+@[\w-]+\.[\w.-]+\b` | `<REDACTED:email>` |
| `\b[1-9]\d{5}(19\|20)\d{2}(0[1-9]\|1[0-2])(0[1-9]\|[12]\d\|3[01])\d{3}[\dXx]\b` | `<REDACTED:national-id>` |

## 2. Public Mode Release Gate (`--mode public`)

When generating shareable outputs (`public`), the collector and report author MUST apply all of the following:

1. **Project Anonymization**: Sort projects by activity score descending and map every real path to `Project A`, `Project B`, `Project C`, ... (`项目 A/B/C` in Chinese reports).
2. **Private GitHub Repo Masking**: Replace any `isPrivate == true` repo name with `Private Repo 1`, `Private Repo 2`, etc.
3. **Path Hygiene**: Never include absolute filesystem paths, OS usernames, or internal hostnames. At most refer to generic category or anonymized label.
4. **Custom Enterprise Blocklist (`config.json -> privacy.blocked_terms` & `blocked_path_patterns`)**:
   - Any keyword matching `blocked_terms` (case-insensitive substring or exact token) is dropped from the keyword cloud and scrubbed from text fields.
   - Any project whose path matches `blocked_path_patterns` is either excluded (when `--track personal` is set) or strictly anonymized with its domain generalized to `Enterprise System` and zero business-domain keywords leaked.
5. **No Verbatim Prompts or Commit Subjects**: Prompts, transcript snippets, and git commit subjects are aggregated into counts and filtered keywords only—never quoted verbatim in public deliverables.
6. **Pre-Delivery Audit**: Before declaring a `public` report done, run a case-insensitive check across both the Markdown and HTML outputs for:
   - Every item in `config.privacy.blocked_terms`
   - The current OS username (`$USER` / `$USERNAME`)
   - Drive-letter or home paths (`C:\`, `D:\`, `/Users/`, `/home/`)
   - Unredacted emails or token prefixes (`sk-`, `ghp_`, `gho_`, `AKIA`)
   If any hit appears, redact or rewrite before finishing.
