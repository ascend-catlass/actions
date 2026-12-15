# 重置 RDV 标签

[中文](../../zh/actions/atomgit-rdv-reset.md) · [English](../../en/actions/atomgit-rdv-reset.md)

`atomgit-rdv-reset`

## 做什么

从 Pull Request 上移除 `RDV-SUCC`、`RDV-FAIL`、`RDV-RUNNING` 三个标签。

这些标签表示某一次 RDV 运行的结果。PR 改动之后该结果已不适用，清掉标签，
让 PR 重新进入待测试状态。

## 什么时候用

PR 更新事件有新 diff（`changes.latest_merge_request_diff_id`）或代码 commit 变更证据、且带上述任一标签时，由网关派发。仅 `updated_at` 或标签变化不会触发，即使顶层 `labels` 非空。

## 执行过程

1. 读取 PR 当前状态与标签。
2. PR 已关闭或已合并则直接结束。
3. 核对当前 head 与事件目标 commit；不同或无法读取 head 时返回 `stale_event`，不删除。
4. 同时检查传入的事件时间；PR 的 `updated_at` 更晚时返回 `stale_event`，保护排队期间在同一 commit 上补打的标签。
5. 逐个删除存在的 RDV 标签，再读取 PR 确认；仍在则报错。

## 使用前准备

- GitHub-hosted Linux runner；Action 配置 Python 3.12。
- 可写 PR 标签的 ATOMGIT_TOKEN（为空时回退到 GITCODE_TOKEN）。
- 仅针对 cann/catlass。

## 调用示例

```yaml
- uses: ascend-catlass/actions/.github/actions/atomgit-rdv-reset@main
  with:
    pr-number: '123'
    event-sha: '0123456789abcdef0123456789abcdef01234567'
    event-updated-at: '2026-10-28T10:00:00+08:00'
    token: ${{ secrets.ATOMGIT_TOKEN || secrets.GITCODE_TOKEN }}
```

## 输入

| 参数 | 必填 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `pr-number` | 是 | — | cann/catlass 项目内的 PR 编号。 |
| `event-sha` | 否 | `""` | 触发事件的目标 commit，优先用于身份核验。 |
| `event-updated-at` | 否 | `""` | 事件 PR 更新时间，含时区 ISO 8601；缺少 commit 时必须提供，作为保守兜底。 |
| `token` | 是 | — | 可写 PR 标签的 AtomGit Token。 |

## 输出

| 字段 | 说明 |
| --- | --- |
| `result` | `removed:<标签>`、`no_rdv_label`、`pr_not_open` 或 `stale_event`。 |

## 说明

代码更新依赖 commit 身份，时间变化本身不构成更新证据。缺少 commit 时才以事件时间兜底；两者均缺失或时间无效会报错且不删除。网关的 `RDV_RESET_ACTORS` 可选名单用逗号分隔用户名，忽略大小写，默认空表示不限制触发者。

只动这三个 RDV 标签，其他标签不受影响。删除后必定复查，避免把失败当成功。
