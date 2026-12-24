import React from "react";

/**
 * Parse inline markdown (**bold**, *italic*, `code`) into safe React nodes.
 * Never uses dangerouslySetInnerHTML.
 */
export function renderInlineMarkdown(text, keyPrefix = "md") {
  if (typeof text !== "string" || !text) return null;

  const tokenRegex = /(\*\*[^*]+\*\*|\*[^*\n]+\*|`[^`\n]+`)/g;
  const parts = [];
  let lastIndex = 0;
  let match;
  let idx = 0;

  while ((match = tokenRegex.exec(text)) !== null) {
    if (match.index > lastIndex) {
      parts.push(text.slice(lastIndex, match.index));
    }
    const token = match[0];
    if (token.startsWith("**") && token.endsWith("**") && token.length > 4) {
      parts.push(
        <strong key={`${keyPrefix}-b-${idx++}`}>{token.slice(2, -2)}</strong>
      );
    } else if (token.startsWith("*") && token.endsWith("*") && token.length > 2) {
      parts.push(<em key={`${keyPrefix}-i-${idx++}`}>{token.slice(1, -1)}</em>);
    } else if (token.startsWith("`") && token.endsWith("`") && token.length > 2) {
      parts.push(
        <code key={`${keyPrefix}-c-${idx++}`} className="md-inline-code">
          {token.slice(1, -1)}
        </code>
      );
    } else {
      parts.push(token);
    }
    lastIndex = tokenRegex.lastIndex;
  }

  if (lastIndex < text.length) {
    parts.push(text.slice(lastIndex));
  }
  return parts;
}

/**
 * Parse block-level markdown (headings, bullet/numbered lists, paragraphs, line breaks)
 * into safe React elements.
 */
export function parseMarkdownBlocks(rawText) {
  if (typeof rawText !== "string") return [];
  const normalized = rawText.replace(/\r\n/g, "\n").trim();
  if (!normalized) return [];

  const lines = normalized.split("\n");
  const blocks = [];
  let listType = null;
  let listItems = [];
  let paragraphLines = [];

  function flushParagraph() {
    if (paragraphLines.length > 0) {
      blocks.push({ type: "paragraph", lines: paragraphLines });
      paragraphLines = [];
    }
  }

  function flushList() {
    if (listItems.length > 0) {
      blocks.push({ type: listType, items: listItems });
      listItems = [];
      listType = null;
    }
  }

  for (const line of lines) {
    const trimmed = line.trim();
    if (!trimmed) {
      flushParagraph();
      flushList();
      continue;
    }

    const headingMatch = trimmed.match(/^(#{1,3})\s+(.+)$/);
    if (headingMatch) {
      flushParagraph();
      flushList();
      blocks.push({
        type: "heading",
        level: headingMatch[1].length,
        text: headingMatch[2],
      });
      continue;
    }

    const ulMatch = trimmed.match(/^[-*•]\s+(.+)$/);
    if (ulMatch) {
      flushParagraph();
      if (listType && listType !== "ul") flushList();
      listType = "ul";
      listItems.push(ulMatch[1]);
      continue;
    }

    const olMatch = trimmed.match(/^\d+[.)]\s+(.+)$/);
    if (olMatch) {
      flushParagraph();
      if (listType && listType !== "ol") flushList();
      listType = "ol";
      listItems.push(olMatch[1]);
      continue;
    }

    flushList();
    paragraphLines.push(trimmed);
  }

  flushParagraph();
  flushList();
  return blocks;
}

export default function SafeMarkdown({ content, className = "chat-markdown" }) {
  const blocks = parseMarkdownBlocks(content);
  if (blocks.length === 0) return null;

  return (
    <div className={className}>
      {blocks.map((block, bIdx) => {
        if (block.type === "heading") {
          const Tag = block.level === 1 ? "h3" : "h4";
          return (
            <Tag key={`h-${bIdx}`} className="md-heading">
              {renderInlineMarkdown(block.text, `h-${bIdx}`)}
            </Tag>
          );
        }
        if (block.type === "ul") {
          return (
            <ul key={`ul-${bIdx}`} className="md-list">
              {block.items.map((item, iIdx) => (
                <li key={`uli-${bIdx}-${iIdx}`}>
                  {renderInlineMarkdown(item, `uli-${bIdx}-${iIdx}`)}
                </li>
              ))}
            </ul>
          );
        }
        if (block.type === "ol") {
          return (
            <ol key={`ol-${bIdx}`} className="md-list">
              {block.items.map((item, iIdx) => (
                <li key={`oli-${bIdx}-${iIdx}`}>
                  {renderInlineMarkdown(item, `oli-${bIdx}-${iIdx}`)}
                </li>
              ))}
            </ol>
          );
        }
        return (
          <p key={`p-${bIdx}`} className="md-paragraph">
            {block.lines.map((line, lIdx) => (
              <React.Fragment key={`pl-${bIdx}-${lIdx}`}>
                {lIdx > 0 && <br />}
                {renderInlineMarkdown(line, `pl-${bIdx}-${lIdx}`)}
              </React.Fragment>
            ))}
          </p>
        );
      })}
    </div>
  );
}
