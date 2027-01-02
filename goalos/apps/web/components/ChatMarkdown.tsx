"use client";

import { useState } from "react";
import { parseChatMarkdown, type Block, type Inline, type ListItem } from "@/lib/chatMarkdown";

export function ChatMarkdown({ text }: { text: string }) {
  const blocks = parseChatMarkdown(text);
  if (!blocks.length) return null;
  return <div className="chat-md">{blocks.map((block, index) => renderBlock(block, index))}</div>;
}

function renderBlock(block: Block, key: number) {
  if (block.k === "p") {
    return (
      <p key={key}>
        {block.lines.map((line, index) => (
          <span key={index}>
            {index > 0 ? <br /> : null}
            {renderInlines(line)}
          </span>
        ))}
      </p>
    );
  }
  if (block.k === "h") {
    const Tag = (`h${block.n}` as "h1" | "h2" | "h3" | "h4");
    return <Tag key={key}>{renderInlines(block.c)}</Tag>;
  }
  if (block.k === "ul" || block.k === "ol") {
    const Tag = block.k;
    return (
      <Tag key={key}>
        {block.items.map((item, index) => (
          <li key={index}>{renderItem(item)}</li>
        ))}
      </Tag>
    );
  }
  if (block.k === "quote") {
    return <blockquote key={key}>{block.blocks.map((child, index) => renderBlock(child, index))}</blockquote>;
  }
  if (block.k === "hr") return <hr key={key} />;
  if (block.k === "code") return <CodeBlock key={key} lang={block.lang} text={block.text} />;
  return (
    <div key={key} className="chat-table-wrap">
      <table>
        <thead>
          <tr>
            {block.head.map((cell, index) => (
              <th key={index}>{renderInlines(cell)}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {block.rows.map((row, rowIndex) => (
            <tr key={rowIndex}>
              {row.map((cell, index) => (
                <td key={index}>{renderInlines(cell)}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function renderItem(item: ListItem) {
  return (
    <>
      {item.lines.map((line, index) => (
        <span key={index}>
          {index > 0 ? <br /> : null}
          {renderInlines(line)}
        </span>
      ))}
      {item.nested ? renderBlock(item.nested, 0) : null}
    </>
  );
}

function renderInlines(nodes: Inline[]) {
  return nodes.map((node, index) => {
    if (node.k === "t") return <span key={index}>{node.v}</span>;
    if (node.k === "b") return <strong key={index}>{renderInlines(node.c)}</strong>;
    if (node.k === "i") return <em key={index}>{renderInlines(node.c)}</em>;
    if (node.k === "s") return <s key={index}>{renderInlines(node.c)}</s>;
    if (node.k === "c") return <code key={index}>{node.v}</code>;
    return (
      <a key={index} href={node.href} target="_blank" rel="noreferrer">
        {renderInlines(node.c)}
      </a>
    );
  });
}

function CodeBlock({ lang, text }: { lang: string; text: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="chat-code">
      <div className="chat-code-bar">
        <span>{lang || "代码"}</span>
        <button
          type="button"
          onClick={() => {
            void navigator.clipboard.writeText(text).then(() => {
              setCopied(true);
              window.setTimeout(() => setCopied(false), 1600);
            }).catch(() => undefined);
          }}
        >
          {copied ? "已复制" : "复制"}
        </button>
      </div>
      <pre>
        <code>{text}</code>
      </pre>
    </div>
  );
}
