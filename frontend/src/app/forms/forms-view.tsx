"use client";

import clsx from "clsx";
import { FileDown, Pencil, Search, Upload } from "lucide-react";
import { useMemo, useState } from "react";
import { formUrl } from "@/components/chat/message";
import { Dialog } from "@/components/dialog";
import { Field, TextInput, Toggle, inputClass } from "@/components/form";
import { Button, ErrorNote, PageHeader, formatBytes } from "@/components/ui";
import { api, json } from "@/lib/api";
import { useResource } from "@/lib/use-resource";

export type FormItem = {
  id: string;
  code: string;
  title: string;
  description: string;
  when_to_use: string;
  topic: string;
  filename: string;
  size_bytes: number;
  enabled: boolean;
  shared_file: boolean;
  updated_by: string;
  updated_at: string;
};

const fold = (s: string) =>
  s
    .normalize("NFD")
    .replace(/\p{Diacritic}/gu, "")
    .replace(/đ/gi, "d")
    .toLowerCase();

export function FormsView() {
  const { data: me } = useResource<{ is_admin: boolean }>("/me");
  const { data: forms, error, reload } = useResource<FormItem[]>("/forms");
  const [query, setQuery] = useState("");
  const [editing, setEditing] = useState<FormItem | null>(null);
  const [uploading, setUploading] = useState(false);
  const admin = !!me?.is_admin;

  const groups = useMemo(() => {
    const q = fold(query.trim());
    const hit = (f: FormItem) =>
      !q ||
      fold(
        `${f.code} ${f.title} ${f.description} ${f.topic} ${f.filename}`,
      ).includes(q);
    const by = new Map<string, FormItem[]>();
    for (const f of forms ?? []) {
      if (!hit(f)) continue;
      by.set(f.topic || "Khác", [...(by.get(f.topic || "Khác") ?? []), f]);
    }
    return [...by.entries()];
  }, [forms, query]);
  const topics = useMemo(
    () => [...new Set((forms ?? []).map((f) => f.topic).filter(Boolean))],
    [forms],
  );

  return (
    <div className="flex h-full flex-col">
      <PageHeader
        title="Biểu mẫu"
        actions={
          admin && (
            <Button variant="primary" onClick={() => setUploading(true)}>
              <Upload className="h-4 w-4" /> Thêm biểu mẫu
            </Button>
          )
        }
      />
      <div className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto flex max-w-5xl flex-col gap-5 px-6 py-6">
          <ErrorNote error={error} />
          <div className="relative max-w-md">
            <Search className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-ink-3" />
            <label htmlFor="form-search" className="sr-only">
              Tìm biểu mẫu
            </label>
            <input
              id="form-search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Tìm theo mã, tên hoặc hệ thống (VD: CSUS/03, đổi mật khẩu)"
              className="w-full rounded-xl border border-line bg-surface py-2 pr-3 pl-9 text-[13.5px] shadow-soft placeholder:text-ink-3/70 focus:border-brand-300 focus:ring-4 focus:ring-brand-100/70 focus:outline-none"
            />
          </div>

          {!forms && !error && (
            <div
              className="h-40 animate-pulse rounded-2xl bg-canvas"
              aria-busy="true"
            />
          )}
          {forms && groups.length === 0 && (
            <p className="py-10 text-center text-[13px] text-ink-3">
              {forms.length
                ? "Không tìm thấy biểu mẫu phù hợp."
                : "Chưa có biểu mẫu."}
            </p>
          )}

          {groups.map(([topic, items]) => (
            <section
              key={topic}
              className="overflow-hidden rounded-2xl border border-line bg-surface shadow-soft"
            >
              <h2 className="border-b border-line bg-canvas/60 px-5 py-2.5 text-[12px] font-semibold tracking-wider text-ink-3 uppercase">
                {topic} <span className="font-normal">· {items.length}</span>
              </h2>
              <ul className="divide-y divide-line">
                {items.map((f) => (
                  <li
                    key={f.id}
                    className={clsx(
                      "flex items-start gap-4 px-5 py-3",
                      !f.enabled && "opacity-55",
                    )}
                  >
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        {f.code && (
                          <span className="rounded-md bg-brand-50 px-1.5 py-0.5 font-mono text-[11.5px] font-semibold text-brand-700 ring-1 ring-brand-200 ring-inset">
                            {f.code}
                          </span>
                        )}
                        <span className="text-[14px] font-medium text-ink">
                          {f.title}
                        </span>
                        {!f.enabled && (
                          <span className="text-[11.5px] text-ink-3">
                            (đang ẩn)
                          </span>
                        )}
                      </div>
                      {f.description && (
                        <p className="mt-0.5 text-[12.5px] leading-snug text-ink-3">
                          {f.description}
                        </p>
                      )}
                      <p className="mt-1 text-[11.5px] text-ink-3">
                        {f.filename} · {formatBytes(f.size_bytes)}
                        {f.shared_file && " · tệp gồm nhiều mẫu"}
                      </p>
                    </div>
                    <div className="flex shrink-0 items-center gap-1">
                      {admin && (
                        <Button
                          variant="ghost"
                          onClick={() => setEditing(f)}
                          aria-label={`Sửa ${f.code || f.title}`}
                        >
                          <Pencil className="h-4 w-4" />
                        </Button>
                      )}
                      <a
                        href={formUrl(f.id)}
                        download
                        className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-surface px-3 py-1.5 text-[13px] font-medium text-ink-2 shadow-soft transition hover:border-brand-200 hover:text-brand-700"
                      >
                        <FileDown className="h-4 w-4" /> Tải về
                      </a>
                    </div>
                  </li>
                ))}
              </ul>
            </section>
          ))}
        </div>
      </div>

      {editing && (
        <EditDialog
          form={editing}
          topics={topics}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null);
            reload();
          }}
        />
      )}
      {uploading && (
        <UploadDialog
          topics={topics}
          onClose={() => setUploading(false)}
          onSaved={() => {
            setUploading(false);
            reload();
          }}
        />
      )}
    </div>
  );
}

function TopicInput({
  id,
  value,
  onChange,
  topics,
}: {
  id: string;
  value: string;
  onChange: (v: string) => void;
  topics: string[];
}) {
  return (
    <>
      <TextInput
        id={id}
        required
        list={`${id}-list`}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder="VD: IPCAS"
      />
      <datalist id={`${id}-list`}>
        {topics.map((t) => (
          <option key={t} value={t} />
        ))}
      </datalist>
    </>
  );
}

function EditDialog({
  form,
  topics,
  onClose,
  onSaved,
}: {
  form: FormItem;
  topics: string[];
  onClose: () => void;
  onSaved: () => void;
}) {
  const [v, setV] = useState(form);
  const [busy, setBusy] = useState<"save" | "delete" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const set = (k: keyof FormItem) => (val: string | boolean) =>
    setV({ ...v, [k]: val });

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy("save");
    setError(null);
    try {
      await api(
        `/admin/forms/${form.id}`,
        json("PATCH", {
          code: v.code,
          title: v.title,
          topic: v.topic,
          description: v.description,
          when_to_use: v.when_to_use,
          enabled: v.enabled,
        }),
      );
      onSaved();
    } catch (err) {
      setError((err as Error).message);
      setBusy(null);
    }
  };
  const remove = async () => {
    const more = form.shared_file
      ? " Tệp vẫn được giữ cho các mẫu khác trong cùng tệp."
      : "";
    if (!confirm(`Xóa biểu mẫu “${form.title}”?${more}`)) return;
    setBusy("delete");
    try {
      await api(`/admin/forms/${form.id}`, { method: "DELETE" });
      onSaved();
    } catch (err) {
      setError((err as Error).message);
      setBusy(null);
    }
  };

  return (
    <Dialog
      wide
      title={`Sửa biểu mẫu${form.code ? ` ${form.code}` : ""}`}
      onClose={onClose}
    >
      <form onSubmit={save} className="flex flex-col gap-4 px-6 py-5">
        <div className="grid grid-cols-[140px_1fr_200px] gap-3">
          <Field label="Mã" htmlFor="f-code">
            <TextInput
              id="f-code"
              value={v.code}
              onChange={(e) => set("code")(e.target.value)}
            />
          </Field>
          <Field label="Tên" htmlFor="f-title">
            <TextInput
              id="f-title"
              required
              value={v.title}
              onChange={(e) => set("title")(e.target.value)}
            />
          </Field>
          <Field label="Chủ đề" htmlFor="f-topic">
            <TopicInput
              id="f-topic"
              value={v.topic}
              onChange={set("topic")}
              topics={topics}
            />
          </Field>
        </div>
        <Field
          label="Mô tả"
          htmlFor="f-desc"
          hint="Dùng để tìm biểu mẫu và để trợ lý biết khi nào nên gợi ý."
        >
          <textarea
            id="f-desc"
            rows={3}
            value={v.description}
            onChange={(e) => set("description")(e.target.value)}
            className={inputClass}
          />
        </Field>
        <Field
          label="Khi nào dùng"
          htmlFor="f-when"
          hint="Tình huống cụ thể, cách người dùng hay hỏi. VD: nhân viên mới cần tài khoản; quên mật khẩu."
        >
          <textarea
            id="f-when"
            rows={3}
            value={v.when_to_use}
            onChange={(e) => set("when_to_use")(e.target.value)}
            className={inputClass}
          />
        </Field>
        <div className="rounded-xl border border-line bg-canvas/60 px-4 py-3">
          <Toggle
            checked={v.enabled}
            onChange={set("enabled")}
            label="Hiển thị"
            description="Tắt để ẩn khỏi danh sách và không gợi ý trong hỏi đáp."
          />
        </div>
        <p className="text-[12px] text-ink-3">
          Tệp: {form.filename}
          {form.shared_file && " (gồm nhiều mẫu: tải về sẽ nhận cả tệp)"}
          {form.updated_by && ` · cập nhật bởi ${form.updated_by}`}
        </p>
        <ErrorNote error={error} />
        <div className="flex items-center gap-2">
          <Button
            type="button"
            variant="danger"
            onClick={remove}
            busy={busy === "delete"}
          >
            Xóa
          </Button>
          <div className="ml-auto flex gap-2">
            <Button type="button" variant="ghost" onClick={onClose}>
              Hủy
            </Button>
            <Button type="submit" variant="primary" busy={busy === "save"}>
              Lưu
            </Button>
          </div>
        </div>
      </form>
    </Dialog>
  );
}

function UploadDialog({
  topics,
  onClose,
  onSaved,
}: {
  topics: string[];
  onClose: () => void;
  onSaved: () => void;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [topic, setTopic] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [added, setAdded] = useState<FormItem[] | null>(null);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!file) return;
    setBusy(true);
    setError(null);
    const body = new FormData();
    body.append("file", file);
    body.append("topic", topic);
    try {
      setAdded(await api<FormItem[]>("/admin/forms", { method: "POST", body }));
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  if (added) {
    return (
      <Dialog title={`Đã thêm ${added.length} biểu mẫu`} onClose={onSaved}>
        <div className="flex flex-col gap-3 px-6 py-5">
          <ul className="flex flex-col gap-2 text-[13px]">
            {added.map((f) => (
              <li
                key={f.id}
                className="rounded-lg border border-line px-3 py-2"
              >
                <span className="font-medium text-ink">
                  {f.code && `${f.code}: `}
                  {f.title}
                </span>
                {f.description && (
                  <p className="text-[12px] text-ink-3">{f.description}</p>
                )}
              </li>
            ))}
          </ul>
          <p className="text-[12px] text-ink-3">
            Tên và mô tả do AI soạn nháp: kiểm tra và sửa nếu cần.
          </p>
          <div className="flex justify-end">
            <Button variant="primary" onClick={onSaved}>
              Xong
            </Button>
          </div>
        </div>
      </Dialog>
    );
  }

  return (
    <Dialog title="Thêm biểu mẫu" onClose={onClose}>
      <form onSubmit={submit} className="flex flex-col gap-4 px-6 py-5">
        <Field
          label="Tệp"
          htmlFor="u-file"
          hint="Word, Excel hoặc PDF. Tệp Word gồm nhiều mẫu được tách thành từng mẫu."
        >
          <input
            id="u-file"
            type="file"
            required
            accept=".docx,.doc,.xlsx,.xls,.pdf"
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
            className="block w-full text-[13px] file:mr-3 file:cursor-pointer file:rounded-lg file:border file:border-line file:bg-surface file:px-3 file:py-1.5 file:text-[13px] file:font-medium file:text-ink-2"
          />
        </Field>
        <Field label="Chủ đề" htmlFor="u-topic">
          <TopicInput
            id="u-topic"
            value={topic}
            onChange={setTopic}
            topics={topics}
          />
        </Field>
        <ErrorNote error={error} />
        <div className="flex justify-end gap-2">
          <Button type="button" variant="ghost" onClick={onClose}>
            Hủy
          </Button>
          <Button
            type="submit"
            variant="primary"
            busy={busy}
            disabled={!file || !topic.trim()}
          >
            {busy ? "Đang xử lý…" : "Thêm"}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
