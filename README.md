# Proxy Rules

跨客户端代理规则的公开事实源。规则本身不绑定策略，客户端适配器负责把它们映射到 `DIRECT`、固定 AI 出口等策略。

Phase 1 只固定公开规则契约和生成链路，尚未接入正在运行的 Clash Verge 或 Stash 客户端。

## 目录与契约

- `rules/ai/*.list`：跨客户端规则源，按 Anthropic/Claude、OpenAI 和其他 AI 服务分类；第三方依赖归入实际使用它的服务。
- `rules/desktop/ai-process.list`：仅供 Mihomo 桌面适配器使用的进程兜底规则。
- `rules/ai.list`：由上述跨客户端源生成的公开分发制品，不应手工修改。
- `manifest.json`：能力矩阵、固定名称、失败关闭约定、源文件顺序和可信上游规则。

跨客户端源只允许 `DOMAIN`、`DOMAIN-SUFFIX`、`DOMAIN-KEYWORD`、`IP-CIDR` 和 `IP-CIDR6`。`PROCESS-*` 必须留在桌面源中。所有规则都保持 policy-free。

Phase 1 固定的关键名称是：

- Anthropic rule-provider：`kanlac-anthropic`
- OpenAI rule-provider：`kanlac-openai`
- Spotify rule-provider：`kanlac-spotify`
- Proxy providers：`yfho`、`legal`
- 策略组：`🤖 ANTHROPIC`、`🤖 OPENAI`
- 节点来源前缀：`YFHO-`、`LEGAL-`
- 失败关闭成员：`REJECT-DROP`

## 生成与校验

```bash
python3 scripts/generate.py
python3 scripts/validate.py
```

检查已提交制品是否最新而不写文件：

```bash
python3 scripts/generate.py --check
```

生成器按 manifest 中的源文件顺序组装 `rules/ai.list`，并写入覆盖路径和内容的 source hash。校验器检查能力边界、policy 泄漏、重复项、前序宽规则遮蔽、CIDR、核心域名与认证依赖、固定契约及迁移计数。

CI 在规则、manifest、生成/校验脚本或 workflow 变化的 push 和 pull request 上运行，也可手动触发。CI 会重新生成、校验并要求工作树中的生成制品无差异。

## 分发

GitHub 是权威源；正式接入客户端后，通过不可变 tag 的 jsDelivr URL 分发，例如：

```text
https://cdn.jsdelivr.net/gh/kanlac/proxy-rules@v0.1.0/rules/ai.list
```

不要使用 `master`/`latest` 作为即时更新保证。正式发布时还需比较 GitHub 与 jsDelivr 制品 hash。

不要在规则仓库中提交代理节点、订阅 URL、token、UUID、私有域名或个人信息。
