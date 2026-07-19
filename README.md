# Proxy Rules

跨客户端代理规则的公开事实源。规则本身不绑定策略，客户端适配器负责把它们映射到 `DIRECT`、固定 AI 出口等策略。

当前仓库只建立规则源、外部规则声明与静态校验；尚未接入任何正在运行的 Clash Verge 或 Stash 客户端。

## 规则集

- `rules/ai.list`：Claude、ChatGPT、Codex 的跨客户端核心域名规则。
- `manifest.json`：规则集格式、上游来源和客户端用途。Spotify 暂时直接引用 Blackmatrix7 上游，不复制其内容。

所有自有规则必须保持 policy-free。允许的公共子集是 `DOMAIN`、`DOMAIN-SUFFIX`、`DOMAIN-KEYWORD`、`IP-CIDR` 和 `IP-CIDR6`；桌面专属的 `PROCESS-*` 留在客户端适配器中。

## 校验

```bash
python3 scripts/validate.py
```

CI 会检查格式、重复项、CIDR、必需的 AI 核心域名、manifest 引用以及规则文件哈希。后续客户端生成器也应只消费这里的规则源。

## 分发

GitHub 是权威源；正式接入客户端后，通过带版本的 jsDelivr URL 分发，例如：

```text
https://cdn.jsdelivr.net/gh/kanlac/proxy-rules@v1.0.0/rules/ai.list
```

不要在规则仓库中提交代理节点、订阅 URL、token、UUID、私有域名或个人信息。
