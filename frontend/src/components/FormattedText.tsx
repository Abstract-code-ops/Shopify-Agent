import React from 'react';

// Renders the model's light markdown (paragraphs, "- " lists, **bold** and links to products) as
// React elements. No HTML injection: model output can echo user input and
// product descriptions, so it is never passed to dangerouslySetInnerHTML.

// A product link is [name](#id). The model sometimes writes (id) or (https://id) instead.
const TOKENS = /(\*\*[^*]+\*\*|\[[^\]]+\]\((?:#|https?:\/\/)?\d+\/?\))/g;
const PRODUCT = /^\[([^\]]+)\]\((?:#|https?:\/\/)?(\d+)\/?\)$/;

/** Takes the shopper to a product's card. Undefined when the card isn't in this chat. */
export type CardLink = (nameOrId: string) => (() => void) | undefined;

export function productLink(title: string, id: string): string {
  return `[${title.replace(/[[\]]/g, '')}](#${id})`;
}

export function plain(text: string): string {
  return text.replace(/\[([^\]]+)\]\(#\d+\)/g, '$1');
}

export function inline(text: string, cardLink: CardLink): React.ReactNode[] {
  return text.split(TOKENS).map((part, i) => {
    const product = part.match(PRODUCT);
    if (product) return <Name key={i} text={product[1]} go={cardLink(product[2])} />;
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
      const inner = part.slice(2, -2);
      // Also a link when the model wrote a product's name without one.
      return <strong key={i}>{PRODUCT.test(inner) ? inline(inner, cardLink) : <Name text={inner} go={cardLink(inner)} />}</strong>;
    }
    return <React.Fragment key={i}>{part}</React.Fragment>;
  });
}

function Name({ text, go }: { text: string; go?: () => void }) {
  return go ? (
    // A button can't wrap with the sentence around it, a link can.
    <a
      href="#"
      onClick={(e) => {
        e.preventDefault();
        go();
      }}
    >
      {text}
    </a>
  ) : (
    <>{text}</>
  );
}

export default function FormattedText({ text, cardLink }: { text: string; cardLink: CardLink }) {
  const blocks: React.ReactNode[] = [];
  let list: string[] = [];

  const flush = () => {
    if (list.length) {
      blocks.push(
        <ul key={blocks.length}>
          {list.map((li, i) => (
            <li key={i}>{inline(li, cardLink)}</li>
          ))}
        </ul>,
      );
      list = [];
    }
  };

  // While a link is still arriving, show its name only.
  for (const raw of text.replace(/\[([^\]]*)(\]|\]\([^)]*)?$/, '$1').split('\n')) {
    const line = raw.trim();
    const bullet = line.match(/^(?:[-*•]|\d+[.)])\s+(.*)$/);
    if (bullet) {
      list.push(bullet[1]);
    } else {
      flush();
      if (line) blocks.push(<p key={blocks.length}>{inline(line, cardLink)}</p>);
    }
  }
  flush();
  return <div className="sa-text" dir="auto">{blocks}</div>;
}
