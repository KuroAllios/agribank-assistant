"use client";

import clsx from "clsx";
import { Check, Eye, EyeOff, RefreshCw } from "lucide-react";
import {
  type InputHTMLAttributes,
  type ReactNode,
  useEffect,
  useState,
} from "react";

export function Field({
  label,
  hint,
  error,
  children,
  htmlFor,
}: {
  label: string;
  hint?: ReactNode;
  error?: string | null;
  children: ReactNode;
  htmlFor: string;
}) {
  return (
    <div>
      <label
        htmlFor={htmlFor}
        className="block text-[13px] font-medium text-ink"
      >
        {label}
      </label>
      <div className="mt-1.5">{children}</div>
      {error ? (
        <p className="mt-1 text-[12px] text-red-700">{error}</p>
      ) : (
        hint && <p className="mt-1 text-[12px] text-ink-3">{hint}</p>
      )}
    </div>
  );
}

export const inputClass =
  "w-full rounded-xl border border-line bg-surface px-3 py-2 text-[14px] text-ink transition placeholder:text-ink-3/70 focus:border-brand-300 focus:ring-4 focus:ring-brand-100/70 focus:outline-none disabled:bg-canvas disabled:text-ink-3";

export function TextInput(props: InputHTMLAttributes<HTMLInputElement>) {
  return <input {...props} className={clsx(inputClass, props.className)} />;
}

/** A strong random password from an unambiguous alphabet. */
export function generatePassword(length = 16): string {
  const alphabet =
    "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789!@#%*-_";
  const bytes = crypto.getRandomValues(new Uint8Array(length));
  let out = Array.from(bytes, (b) => alphabet[b % alphabet.length]).join("");
  if (!/\d/.test(out)) out = out.slice(0, -1) + "7";
  return out;
}

export function PasswordInput({
  id,
  value,
  onChange,
  autoComplete = "new-password",
  canGenerate,
}: {
  id: string;
  value: string;
  onChange: (v: string) => void;
  autoComplete?: string;
  canGenerate?: boolean;
}) {
  const [show, setShow] = useState(false);
  const [copied, setCopied] = useState(false);
  useEffect(() => {
    if (!copied) return;
    const t = setTimeout(() => setCopied(false), 1500);
    return () => clearTimeout(t);
  }, [copied]);
  return (
    <div className="flex gap-1.5">
      <div className="relative flex-1">
        <input
          id={id}
          type={show ? "text" : "password"}
          autoComplete={autoComplete}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          className={clsx(inputClass, "pr-10 font-mono")}
        />
        <button
          type="button"
          onClick={() => setShow((s) => !s)}
          aria-label={show ? "Ẩn mật khẩu" : "Hiện mật khẩu"}
          className="absolute top-1/2 right-1 -translate-y-1/2 cursor-pointer rounded-lg p-1.5 text-ink-3 transition hover:bg-canvas hover:text-ink-2"
        >
          {show ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
        </button>
      </div>
      {canGenerate && (
        <button
          type="button"
          onClick={async () => {
            const pw = generatePassword();
            onChange(pw);
            setShow(true);
            await navigator.clipboard.writeText(pw).catch(() => undefined);
            setCopied(true);
          }}
          title="Tạo mật khẩu mạnh (tự sao chép)"
          className="flex shrink-0 cursor-pointer items-center gap-1.5 rounded-xl border border-line px-3 text-[12.5px] text-ink-2 transition hover:border-line-strong hover:bg-canvas"
        >
          {copied ? (
            <Check className="h-3.5 w-3.5 text-emerald-600" />
          ) : (
            <RefreshCw className="h-3.5 w-3.5" />
          )}
          {copied ? "Đã sao chép" : "Tạo"}
        </button>
      )}
    </div>
  );
}

export const PASSWORD_HINT = "Tối thiểu 10 ký tự, gồm chữ và số hoặc ký hiệu.";

export function Toggle({
  checked,
  onChange,
  label,
  description,
  disabled,
}: {
  checked: boolean;
  onChange: (v: boolean) => void;
  label: string;
  description?: string;
  disabled?: boolean;
}) {
  return (
    <label
      className={clsx(
        "flex items-start gap-3",
        disabled ? "cursor-not-allowed opacity-60" : "cursor-pointer",
      )}
    >
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        disabled={disabled}
        onClick={() => onChange(!checked)}
        className={clsx(
          "relative mt-0.5 h-5 w-9 shrink-0 rounded-full transition disabled:cursor-not-allowed",
          checked ? "bg-brand-600" : "bg-line-strong",
        )}
      >
        <span
          className={clsx(
            "absolute top-0.5 left-0.5 h-4 w-4 rounded-full bg-white shadow transition-transform",
            checked && "translate-x-4",
          )}
        />
      </button>
      <span>
        <span className="block text-[13.5px] font-medium text-ink">
          {label}
        </span>
        {description && (
          <span className="block text-[12.5px] text-ink-3">{description}</span>
        )}
      </span>
    </label>
  );
}
