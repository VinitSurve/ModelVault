import React from "react";

interface Props {
  content: string;
}

/** Lightweight safe markdown renderer (paragraphs, fenced code blocks, inline code). */
export const Markdown: React.FC<Props> = ({ content }) => {
  const parts = content.split(/(```[\s\S]*?```)/g);
  return (
    <div>
      {parts.map((part, idx) => {
        if (part.startsWith("```") && part.endsWith("```")) {
          const inner = part.slice(3, -3);
          const nl = inner.indexOf("\n");
          const lang = nl >= 0 ? inner.slice(0, nl).trim() : "";
          const code = nl >= 0 ? inner.slice(nl + 1) : inner;
          return (
            <div className="code-block" key={idx}>
              <div className="code-head">
                <span>{lang || "code"}</span>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => navigator.clipboard.writeText(code)}
                >
                  Copy
                </button>
              </div>
              <pre>
                <code>{code}</code>
              </pre>
            </div>
          );
        }
        return part.split("\n").map((line, li) => (
          <p key={`${idx}-${li}`} style={{ margin: "4px 0" }}>
            {line.split(/(`[^`]+`)/g).map((seg, si) =>
              seg.startsWith("`") && seg.endsWith("`") ? (
                <code className="inline-code" key={si}>
                  {seg.slice(1, -1)}
                </code>
              ) : (
                <React.Fragment key={si}>{seg}</React.Fragment>
              ),
            )}
          </p>
        ));
      })}
    </div>
  );
};
