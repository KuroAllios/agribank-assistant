"use client";

import clsx from "clsx";
import { Check, Copy, Maximize2, X } from "lucide-react";
import {
  type ComponentProps,
  type ReactNode,
  useEffect,
  useRef,
  useState,
} from "react";
import { createPortal } from "react-dom";
import ReactMarkdown from "react-markdown";
import rehypeHighlight from "rehype-highlight";
import rehypeRaw from "rehype-raw";
import rehypeSanitize, { defaultSchema } from "rehype-sanitize";
import remarkGfm from "remark-gfm";
import { assetUrl } from "@/lib/api";

type MdNode = {
  type: string;
  url?: string;
  value?: string;
  children?: MdNode[];
};

/** Rewrite `asset:<uuid>` image URLs before sanitizing (which only allows http/https/relative). */
function remarkAssetUrls() {
  return (tree: MdNode) => {
    const walk = (node: MdNode) => {
      if (node.type === "image" && node.url) node.url = assetUrl(node.url);
      node.children?.forEach(walk);
    };
    walk(tree);
  };
}

const CITE = /\[S(\d{1,2})\]/g;

/** `[S3]` in answer text -> a link to `#cite-3`, rendered as a citation chip. */
function remarkCitations() {
  return (tree: MdNode) => {
    const walk = (node: MdNode) => {
      if (!node.children) return;
      const out: MdNode[] = [];
      for (const child of node.children) {
        if (child.type === "text" && child.value && CITE.test(child.value)) {
          CITE.lastIndex = 0;
          let last = 0;
          for (const m of child.value.matchAll(CITE)) {
            if (m.index > last)
              out.push({
                type: "text",
                value: child.value.slice(last, m.index),
              });
            out.push({
              type: "link",
              url: `#cite-${m[1]}`,
              children: [{ type: "text", value: m[1] }],
            });
            last = m.index + m[0].length;
          }
          if (last < child.value.length)
            out.push({ type: "text", value: child.value.slice(last) });
        } else {
          if (
            child.type !== "link" &&
            child.type !== "code" &&
            child.type !== "inlineCode"
          )
            walk(child);
          out.push(child);
        }
      }
      node.children = out;
    };
    walk(tree);
  };
}

// Tables with merged cells arrive as HTML: allow the span attributes, nothing else.
// highlight.js adds classes to <code>/<span>; allow those.
const schema = {
  ...defaultSchema,
  attributes: {
    ...defaultSchema.attributes,
    td: [
      ...(defaultSchema.attributes?.td ?? []),
      "rowSpan",
      "colSpan",
      "rowspan",
      "colspan",
    ],
    th: [
      ...(defaultSchema.attributes?.th ?? []),
      "rowSpan",
      "colSpan",
      "rowspan",
      "colspan",
    ],
    code: [
      ...(defaultSchema.attributes?.code ?? []),
      ["className", /^language-./],
    ],
  },
};

function CodeBlock({ children, ...props }: ComponentProps<"pre">) {
  const ref = useRef<HTMLPreElement>(null);
  const [copied, setCopied] = useState(false);
  const child = Array.isArray(children) ? children[0] : children;
  const cls: string =
    (child as { props?: { className?: string } })?.props?.className ?? "";
  const lang = /language-([\w+-]+)/.exec(cls)?.[1];

  const copy = async () => {
    await navigator.clipboard.writeText(ref.current?.textContent ?? "");
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };

  return (
    <div className="group/code my-3.5 overflow-hidden rounded-xl border border-brand-950/20 bg-[#1d1418] shadow-soft">
      <div className="flex items-center justify-between border-b border-white/[0.07] bg-white/[0.03] px-3.5 py-1.5">
        <span className="font-mono text-[11px] tracking-wide text-white/55 uppercase">
          {lang ?? "code"}
        </span>
        <button
          type="button"
          onClick={copy}
          className="flex cursor-pointer items-center gap-1 rounded-md px-1.5 py-0.5 text-[11.5px] text-white/60 transition hover:bg-white/10 hover:text-white"
          aria-label="Sao chép mã"
        >
          {copied ? (
            <Check className="h-3.5 w-3.5 text-emerald-300" />
          ) : (
            <Copy className="h-3.5 w-3.5" />
          )}
          {copied ? "Đã sao chép" : "Sao chép"}
        </button>
      </div>
      <pre
        ref={ref}
        {...props}
        className="overflow-x-auto px-4 py-3 font-mono text-[12.75px] leading-[1.6] text-[#e8e1e3] [&_code]:bg-transparent [&_code]:p-0 [&_code]:font-mono"
      >
        {children}
      </pre>
    </div>
  );
}

/** Full-screen image viewer. Rendered into <body>: answers sit inside animated (transformed)
 * containers, which would otherwise trap a fixed overlay inside the message. Click the image to
 * switch between fit-to-screen and actual size (scrollable). */
export function Lightbox({
  src,
  alt,
  onClose,
}: {
  src: string;
  alt: string;
  onClose: () => void;
}) {
  const [actual, setActual] = useState(false);
  const closeRef = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.stopPropagation();
      onClose();
    };
    window.addEventListener("keydown", onKey, true);
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const opener = document.activeElement as HTMLElement | null;
    closeRef.current?.focus();
    return () => {
      window.removeEventListener("keydown", onKey, true);
      document.body.style.overflow = prev;
      opener?.focus();
    };
  }, [onClose]);
  return createPortal(
    <div
      role="dialog"
      aria-modal="true"
      aria-label={alt || "Hình"}
      className="fixed inset-0 z-[100] flex animate-fade-in flex-col bg-brand-950/85 backdrop-blur-sm"
      onClick={onClose}
    >
      <div className="flex shrink-0 items-center justify-between gap-4 px-4 py-3 text-white">
        <span className="truncate text-[13px] text-white/75">{alt}</span>
        <button
          ref={closeRef}
          type="button"
          onClick={onClose}
          className="cursor-pointer rounded-full bg-white/10 p-2 transition hover:bg-white/20 focus-visible:ring-2 focus-visible:ring-white/60 focus-visible:outline-none"
          aria-label="Đóng"
        >
          <X className="h-5 w-5" />
        </button>
      </div>
      <div
        className={clsx(
          "min-h-0 flex-1 px-6 pb-6",
          actual ? "overflow-auto" : "flex items-center justify-center",
        )}
      >
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img
          src={src}
          alt={alt}
          title={actual ? "Thu nhỏ vừa màn hình" : "Xem kích thước thật"}
          className={clsx(
            "rounded-lg bg-white shadow-lift",
            actual
              ? "m-auto block max-w-none cursor-zoom-out"
              : "max-h-full max-w-full cursor-zoom-in object-contain",
          )}
          onClick={(e) => {
            e.stopPropagation();
            setActual((a) => !a);
          }}
        />
      </div>
    </div>,
    document.body,
  );
}

function ZoomableImage({ src, alt }: { src?: string; alt: string }) {
  const [open, setOpen] = useState(false);
  if (!src) return null;
  if (alt === "icon") {
    // eslint-disable-next-line @next/next/no-img-element
    return <img src={src} alt="" className="icon" />;
  }
  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="group/img relative my-2 block max-w-full cursor-zoom-in overflow-hidden rounded-lg border border-line bg-white shadow-soft transition hover:shadow-lift"
        aria-label={`Phóng to hình${alt ? `: ${alt}` : ""}`}
      >
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img
          src={src}
          alt={alt}
          loading="lazy"
          className="!m-0 block max-h-[420px] w-auto max-w-full !rounded-none !border-0"
        />
        <span className="absolute top-2 right-2 rounded-md bg-brand-950/70 p-1 text-white opacity-0 transition group-hover/img:opacity-100">
          <Maximize2 className="h-3.5 w-3.5" />
        </span>
      </button>
      {open && <Lightbox src={src} alt={alt} onClose={() => setOpen(false)} />}
    </>
  );
}

// Models sometimes write arrows as LaTeX; there is no math renderer, so map the common ones.
const LATEX_ARROWS: [RegExp, string][] = [
  [/\$\\(?:rightarrow|to|longrightarrow)\$/g, "→"],
  [/\$\\(?:Rightarrow|implies)\$/g, "⇒"],
  [/\$\\leftarrow\$/g, "←"],
];
const cleanLatex = (s: string) =>
  LATEX_ARROWS.reduce((acc, [re, to]) => acc.replace(re, to), s);

export function MarkdownView({
  source,
  className,
  onCite,
  activeCite,
  zoomable,
}: {
  source: string;
  className?: string;
  /** Render `[S1]` as citation chips; called with the source number when one is clicked. */
  onCite?: (n: number) => void;
  activeCite?: number | null;
  /** Images open in a lightbox (chat answers). */
  zoomable?: boolean;
}) {
  return (
    <div className={`md ${className ?? ""}`}>
      <ReactMarkdown
        remarkPlugins={
          onCite
            ? [remarkGfm, remarkAssetUrls, remarkCitations]
            : [remarkGfm, remarkAssetUrls]
        }
        rehypePlugins={[
          rehypeRaw,
          [rehypeSanitize, schema],
          [rehypeHighlight, { detect: false }],
        ]}
        components={{
          pre: CodeBlock,
          img: ({ src, alt }) => {
            const url = typeof src === "string" ? src : undefined;
            if (zoomable) return <ZoomableImage src={url} alt={alt ?? ""} />;
            return (
              // eslint-disable-next-line @next/next/no-img-element
              <img
                src={url}
                alt={alt ?? ""}
                loading="lazy"
                className={alt === "icon" ? "icon" : undefined}
              />
            );
          },
          a: ({ href, children }) => {
            const cite = href?.startsWith("#cite-")
              ? Number(href.slice(6))
              : null;
            if (cite && onCite)
              return (
                <CiteChip
                  n={cite}
                  active={activeCite === cite}
                  onClick={() => onCite(cite)}
                />
              );
            // The app's own links (form downloads) open in place: a download, not a new window.
            if (href?.startsWith("/"))
              return (
                <a
                  href={href}
                  download={href.includes("/download") || undefined}
                >
                  {children as ReactNode}
                </a>
              );
            return (
              <a href={href} target="_blank" rel="noreferrer">
                {children as ReactNode}
              </a>
            );
          },
        }}
      >
        {cleanLatex(source)}
      </ReactMarkdown>
    </div>
  );
}

export function CiteChip({
  n,
  active,
  onClick,
}: {
  n: number;
  active?: boolean;
  onClick?: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={`Nguồn ${n}`}
      className={
        "mx-0.5 inline-flex h-[18px] min-w-[18px] cursor-pointer items-center justify-center rounded-md px-1 align-[1px] font-sans text-[10.5px] leading-none font-semibold no-underline transition " +
        (active
          ? "bg-brand-600 text-white"
          : "bg-gold-100 text-gold-700 ring-1 ring-gold-300/60 ring-inset hover:bg-brand-600 hover:text-white hover:ring-brand-600")
      }
    >
      {n}
    </button>
  );
}
