"use client";

type Props = {
  yaml: string;
  onChange: (next: string) => void;
  rows?: number;
};

export function YamlEditor({ yaml, onChange, rows = 24 }: Props) {
  return (
    <textarea
      className="input min-h-[420px] font-mono text-xs leading-snug"
      style={{ minHeight: `${rows * 1.4}rem` }}
      value={yaml}
      spellCheck={false}
      onChange={(e) => onChange(e.target.value)}
    />
  );
}
