# Proxy Rules 协作规则

本仓库只保存公开、无敏感信息的跨客户端代理规则与生成/校验工具。

## 事实源与生成制品

- `rules/ai/*.list` 是跨端 AI 业务规则的唯一事实源，条目不带客户端 policy。
- `rules/desktop/*.list` 只保存客户端能力矩阵明确允许的桌面专属规则。
- `rules/ai.list` 是生成的公开分发制品，不得手工维护。
- `manifest.json` 声明本地规则和可信上游规则，不复制第三方规则内容。
- `migration/legacy-rules.txt` 是冻结基线，只在明确决定删除旧规则时随 `legacySetSha256` 一起修改。
- 客户端适配器与生成制品只能从上述输入生成，不得另存一份手工维护的域名列表。

## 安全与兼容

- 禁止提交节点、订阅地址、token、UUID、密码、私有域名和个人信息。
- 公共规则只使用 manifest 声明的跨客户端共同子集；`PROCESS-*` 等平台专属规则留给适配器。
- provider 名必须使用仓库命名空间；适配器以 upsert + 规则去重保证重复应用后结果不变。
- 修改规则后必须依次运行 `python3 scripts/generate.py` 和 `python3 scripts/validate.py`，并验证连续生成两次的输出一致。

## 发布

- GitHub tag 是不可变发布版本；客户端使用带 tag 的 jsDelivr URL。
- 不把 `master`/`latest` 当作即时更新保证，不覆盖已发布 tag。
- 正式发布前应验证 GitHub 与 jsDelivr 文件哈希一致。
