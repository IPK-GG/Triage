import type { CountMap } from "../api/types";

export const CATEGORY_ORDER = [
  "tool_arg_error",
  "loop",
  "context_overflow",
  "premature_stop",
  "wrong_tool",
  "ignored_result",
  "format_error",
  "error",
  "llm_fallback",
];

const CATEGORY_LABEL: Record<string, string> = {
  tool_arg_error: "参数 / 政策错误",
  loop: "循环调用",
  context_overflow: "上下文溢出",
  premature_stop: "提前结束",
  wrong_tool: "工具选错",
  ignored_result: "忽略工具结果",
  format_error: "格式错误",
  error: "执行异常",
  llm_fallback: "规则未覆盖",
};

export function categoryLabel(category: string): string {
  return CATEGORY_LABEL[category] ?? category;
}

export function AttributionBars({
  counts,
  total,
  compact = false,
}: {
  counts: CountMap;
  total?: number;
  compact?: boolean;
}) {
  const keys = [
    ...CATEGORY_ORDER.filter((key) => key in counts),
    ...Object.keys(counts).filter((key) => !CATEGORY_ORDER.includes(key)),
  ];
  const sum = total ?? keys.reduce((acc, key) => acc + (counts[key] ?? 0), 0);
  const max = Math.max(1, ...keys.map((key) => counts[key] ?? 0));

  if (keys.length === 0) {
    return <p className="muted">没有失败样本。</p>;
  }

  return (
    <ul className={`attr-list ${compact ? "attr-compact" : ""}`}>
      {keys.map((key) => {
        const value = counts[key] ?? 0;
        const width = value === 0 ? 0 : Math.max(2, Math.round((value / max) * 100));
        return (
          <li key={key} className={`attr-row attr-${key}`}>
            <span className="attr-name">{categoryLabel(key)}</span>
            <span className="attr-track">
              <span className="attr-bar" style={{ width: `${width}%` }} />
            </span>
            <span className="attr-value">
              {value}
              <span className="attr-pct">
                {sum > 0 ? `${((value / sum) * 100).toFixed(1)}%` : "—"}
              </span>
            </span>
          </li>
        );
      })}
    </ul>
  );
}
