# human-trace

> 从和 AI 的对话里,捞出你自己说过的话。

几乎所有的对话记录都是 AI 写的。把 AI 的部分拿掉,只剩你那一侧,原本顺滑的长对话会突然变得很滑稽:

> 快点 → 继续 → 不对 → 我不知道 → 你先给我一个能用的

这是一个 Agent Skill:让你的 Agent 在**本机**扫描 Claude Code 与 Codex 的对话记录,只取出你亲口说过的话,统计「你说了多少、AI 说了多少」,再给每一段原话配一句旁批。

## 安装

```
npx skills add starr-evan/human-trace
```

装好后对你的 Agent 说「human trace」或「扫一下我说过的话」即可。

手动安装:把 `skills/human-trace/` 整个目录复制到 Agent 的 skills 目录(例如 `~/.claude/skills/`)。

## 它会输出什么

一份带旁批的原话选集,格式大致如下(示意):

```
## 数字
你说了 3541 句话共 27 万字,AI 回了 205 万字。其中 261 句不超过 4 个字。

## 选集
> 快点 → 继续 → 不对 → 我不知道 → 你先给我一个能用的
旁批:你很清楚自己不要什么。至于要什么,你习惯等第一版出来再决定。

> 别加功能 → 先让我试一下 → 这个按钮我找了半天
旁批:你最有用的产品反馈,是从你真的点了一遍开始的。
```

## 隐私

- 全程在本机运行,只读,不联网,不写文件(除非你用 `--out` 指定)。
- 只取标记为人类手打的消息。工具结果、系统提示、子 Agent 回传、斜杠命令和粘贴内容都会被剔除。
- 输出前对密钥、令牌、邮箱、手机号、Cookie 做脱敏。
- 报告是给你自己看的,发给别人前请先通读一遍。

## 脚本用法

技能内含 `scripts/human_trace.py`(Python 3,仅标准库),也可以单独使用:

```
python3 skills/human-trace/scripts/human_trace.py --days 30 --mode stats
python3 skills/human-trace/scripts/human_trace.py --days 7 --mode turns --limit 100
```

| 参数 | 作用 |
|---|---|
| `--days` / `--since` / `--until` | 时间范围,默认最近 30 天 |
| `--source all\|claude\|codex` | 数据来源 |
| `--project` / `--exclude-project` | 只看或排除某些项目(Claude) |
| `--mode stats\|turns\|both` | 只出统计、只出原话,或两者 |
| `--limit` / `--max-chars` | 限制条数与单条长度 |
| `--out` | 写入指定文件 |

## 支持范围

目前读取 Claude Code(`~/.claude/projects`)与 Codex(`~/.codex/history.jsonl`)的本地记录。其他 Agent 的格式欢迎提 issue 或 PR。

## 许可

[MIT](LICENSE)
