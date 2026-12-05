import { useState } from "react";
import type { SpanNode } from "../api/types";
import { JsonBlock } from "./JsonBlock";

const KIND_LABEL: Record<string, string> = {
  llm: "LLM",
  tool: "TOOL",
  guard: "GUARD",
  parse: "PARSE",
  final: "FINAL",
};

function SpanItem({ node, depth }: { node: SpanNode; depth: number }) {
  const [open, setOpen] = useState(depth < 2);
  const hasChildren = node.children.length > 0;
  const attrKeys = Object.keys(node.attributes ?? {});

  return (
    <li className="span-item">
      <div
        className={`span-row ${node.status === "error" ? "span-error" : ""}`}
        style={{ paddingLeft: `${depth * 18 + 8}px` }}
      >
        <button
          type="button"
          className="span-toggle"
          aria-expanded={open}
          aria-label={open ? "收起" : "展开"}
          onClick={() => setOpen((value) => !value)}
          disabled={!hasChildren && attrKeys.length === 0}
        >
          {hasChildren || attrKeys.length > 0 ? (open ? "▾" : "▸") : "·"}
        </button>
        <span className={`kind kind-${node.kind}`}>{KIND_LABEL[node.kind] ?? node.kind}</span>
        <span className="span-name">{node.name}</span>
        {node.duration_ms !== null ? (
          <span className="span-duration">{node.duration_ms} ms</span>
        ) : null}
        {node.status === "error" ? <span className="span-flag">error</span> : null}
        {node.error ? <span className="span-err-text">{node.error}</span> : null}
      </div>
      {open && attrKeys.length > 0 ? (
        <div className="span-attrs" style={{ marginLeft: `${depth * 18 + 34}px` }}>
          <JsonBlock value={node.attributes} maxHeight={220} />
        </div>
      ) : null}
      {open && hasChildren ? (
        <ul className="span-children">
          {node.children.map((child) => (
            <SpanItem key={child.id} node={child} depth={depth + 1} />
          ))}
        </ul>
      ) : null}
    </li>
  );
}

export function SpanTree({ spans }: { spans: SpanNode[] }) {
  if (spans.length === 0) {
    return <p className="muted">没有记录到 span。</p>;
  }
  return (
    <ul className="span-tree">
      {spans.map((node) => (
        <SpanItem key={node.id} node={node} depth={0} />
      ))}
    </ul>
  );
}
