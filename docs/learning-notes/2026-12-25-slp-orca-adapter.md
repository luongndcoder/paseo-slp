# Nhiệm vụ

Chạy mô hình SLP (Supervisor/Lead/Peer) đang có trên Paseo sang Orca 1.4.322. Supervisor và Lead là bot Orca, Peer là worker. Paseo vẫn chạy song song để rollback.

# Đã sửa gì

- `bin/slp-orca`: `dispatch` (tạo terminal, chờ `tui-idle`, `worker-start --terminal`), `soul` (render SOUL.md cho bot), `profiles`.
- `bin/slp-orca-agent`: exec CLI của Peer kèm harness: role prompt, role settings, policy env, shared rules. Thiếu mảnh nào thì fail closed (exit 2).
- `orca/profiles.yaml`: map profile sang role + model.
- `orca/shared-rules.md`: rule trước đây đi qua `daemon.appendSystemPrompt`.
- `orca/bots/lead.md`, `orca/bots/supervisor.md`: SOUL của hai bot.
- `tests/test_slp_orca.py`: test với `orca` giả. Toàn bộ test suite pass.
- `README.md`: mục "Running SLP on Orca".

Đã chạy thật trên repo nháp: builder Claude (model Haiku để thử), builder DeepSeek, fix round qua `orca orchestration send --to dispatch:<id>`, checker Claude (Haiku), checker DeepSeek, `slp-verify`, `slp-evidence`. `slp-verify` bắt được `__pycache__` bị sót vì repo nháp không có `.gitignore`.

CHƯA thử: hai bot thật, handoff Supervisor -> Lead, `slp-merge` qua Orca, final reviewer, repo Mobio thật.

Không mang sang: zerosub account rotation, key rotation của opencode-go-pool, fallback builder Pi và Antigravity.

# Vấn đề thực sự

Paseo gắn role qua custom provider. Orca `worker-start --agent` chỉ nhận agent id có sẵn, nên port theo kiểu "đổi tên lệnh" sẽ làm mất role harness âm thầm: worker vẫn chạy, chỉ là không còn settings, hook, deny tools. `daemon.appendSystemPrompt` và policy env cũng do Paseo inject nên mất theo.

# Tại sao chọn cách này

Tách làm hai bước: mở terminal chạy launcher có harness, chờ `tui-idle`, rồi `worker-start --terminal`.

- Harness gắn theo từng role, không đụng config toàn cục của Orca.
- Worker vẫn được supervise: có `dispatchId`, `worker_done`, fix round.
- Contract, `slp-verify`, `slp-evidence`, `slp-merge` giữ nguyên như trên Paseo.

# Hình dạng production

```
SLP Supervisor (bot) --orchestration send--> SLP Lead (bot)
SLP Lead --slp-orca dispatch--> terminal (slp-orca-agent) --worker-start --terminal--> Peer
Lead --> slp-verify --> Checker (khác model family) --> slp-evidence --> final review --> slp-merge
```

- Preflight `--print` chạy trước khi mở terminal; nếu không, lỗi harness chỉ hiện ra dưới dạng timeout.
- Terminal chưa sẵn sàng hoặc `worker-start` bị từ chối: giữ terminal để soi, báo handle, không tự start Peer thứ hai.
- Cài đặt: `bin/slp-build` (dry run) sinh `build/claude/*.settings.json`; tạo hai bot; dán output `slp-orca soul` vào SOUL.md; trust repo một lần trong Claude Code. Chuyển checkout thì render SOUL lại.

# Các cách khác khả thi

1. Đổi `agentCmdOverrides` toàn cục trong Settings của Orca. Phù hợp khi mọi phiên của một agent id cần cùng một harness.
2. Đưa toàn bộ role vào task spec, dùng `worker-start --agent claude`. Phù hợp khi role chỉ là hướng dẫn bằng prompt, không cần chặn tool hay hook.

# Tại sao không chọn các cách đó

1. Mỗi agent id chỉ có một command, nên override áp cho mọi phiên Claude, không theo role.
2. Đơn giản hơn nhưng mất settings/hook/deny tools theo role. Rule chỉ còn là lời nhắc.

# Khái niệm cốt lõi cần nắm

- **Role harness**: role prompt + role settings + policy env + shared rules. Phải đi cùng process của agent.
- **Fail closed**: thiếu settings hoặc OpenCode agent thì không chạy, vì `opencode` sẽ âm thầm dùng default agent.
- **`tui-idle`**: tín hiệu TUI đã sẵn sàng nhận task.
- **Terminal ngoài**: terminal tự tạo có trạng thái `external_terminal`, vòng đời do mình quản.
- **Evidence gắn với SHA**: review stale thì verify và review lại.

# Lỗi thường gặp

- Skill global có `disable-model-invocation: true` thì `skillOverrides: on` cũng không giúp agent tự gọi được. Harness phải cấp bản copy đã bỏ cờ, tên có tiền tố `slp-` vì skill cá nhân thắng skill cùng tên của bot.
- Check `tenant-filter` của mobio-kit báo cả `find(query)` và `str.find()`. Để `warn` cho Builder, còn chặn thật thì dành cho check ít báo nhầm.

- Bot Orca chạy trong `~/.orca/bots/<name>/`, nên `CLAUDE.md` của repo và rule theo thư mục không tự nạp. Harness riêng phải nằm trong nhà của bot (`slp-orca harness`).
- Symlink trong `.claude/rules/` trỏ ra ngoài nhà của bot không được Claude Code nạp, và không báo lỗi. Phải ghi file thật, rồi kiểm tra danh sách rule trong transcript.
- Hook dò lệnh bằng regex trên cả chuỗi sẽ chặn nhầm khi tin nhắn chỉ nhắc tên lệnh. Tách token bằng `shlex` trước khi xét.

- OpenCode v2 bỏ `--agent/--model` ở TUI đầy đủ. Dùng `opencode mini`, vẫn nhận hai flag.
- Claude Code hỏi trust folder làm terminal không idle. Trust repo gốc một lần; worktree con thừa hưởng.
- `worker-read` với OpenCode trả raw screen text. Lấy JSON từ body của `worker_done`.
- `worker-release` không đóng terminal `external_terminal`. Phải `orca terminal close`.
- Chạy `slp-build --apply` từ checkout thứ hai sẽ trỏ lại config Paseo và skill symlink đang chạy. Chỉ dry run.

# Ví dụ nhỏ

```bash
# Xem command và env của một Peer, không chạy
bin/slp-orca-agent slp-builder-sonnet --print

# Dispatch
bin/slp-orca dispatch slp-builder-deepseek --worktree <path> --title '<t>' --spec-file <file>

# Fix round cho cùng worker
orca orchestration send --to dispatch:<id> --subject '<t>' --body-file <file>

# Đóng Peer
orca terminal close --terminal <handle>
```

# Lần sau nên nghĩ thế nào

- Khi đổi orchestrator, liệt kê trước mọi thứ orchestrator cũ inject ngầm (prompt, settings, env, rotation), rồi quyết từng mục: mang sang hay bỏ. Ghi rõ mục bỏ.
- Ưu tiên cách fail to tiếng hơn là chạy được mà thiếu harness.
- Probe CLI thật trên repo nháp; flag của CLI có thể đã đổi giữa các version.
- Tách rõ phần đã chạy thật và phần chưa thử. Việc tiếp theo: hai bot thật, handoff, final reviewer, `slp-merge`, rồi mới tới repo Mobio.
