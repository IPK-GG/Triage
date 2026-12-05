interface JsonBlockProps {
  value: unknown;
  maxHeight?: number;
}

export function JsonBlock({ value, maxHeight }: JsonBlockProps) {
  const text =
    typeof value === "string" ? value : JSON.stringify(value, null, 2) ?? String(value);
  return (
    <pre className="json-block" style={maxHeight ? { maxHeight } : undefined}>
      {text}
    </pre>
  );
}
