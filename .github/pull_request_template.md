## 变更内容

<!-- 一句话说明这个 PR 做了什么、为什么 -->

## 类型

- [ ] feat：新功能
- [ ] fix：缺陷修复
- [ ] refactor：重构（无行为变化）
- [ ] test：测试
- [ ] docs：文档
- [ ] build / ci：构建或流水线
- [ ] chore：杂项

## 测试计划

<!-- 贴命令与结果；UI 变更附截图 -->

```bash
python -m unittest discover -s tests -t .
python -m unittest qa.test_api -v
cd web && npm run build && npm run e2e
python scripts/ci_check.py
```

## 风险与回滚

- 影响面：
- 是否改动评测协议 / 数据格式：
- 回滚方式：

## Checklist

- [ ] 只做了一件事，diff 可审
- [ ] 新增/修改行为已同步契约（`docs/web/CONTRACT.md`）与 UI 规范（如涉及）
- [ ] 无密钥、无 `.env`、无真实用户数据
- [ ] 评测数字未被无意改变（`ci_check.py` 通过）
- [ ] UI 变更已更新 `docs/ui/screenshots/`
