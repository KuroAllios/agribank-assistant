"use client";

import { BookOpen, Code2, FileText, Plus } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { Button, ErrorNote, PageHeader } from "@/components/ui";
import { api, type Collection, json, KIND_LABELS } from "@/lib/api";
import { useResource } from "@/lib/use-resource";

const KINDS = {
  manuals: {
    label: KIND_LABELS.manuals,
    hint: "Hướng dẫn thao tác có ảnh chụp màn hình",
    icon: BookOpen,
  },
  docs: {
    label: KIND_LABELS.docs,
    hint: "Quy trình, quy định, đặc tả",
    icon: FileText,
  },
  code: { label: KIND_LABELS.code, hint: "Kho mã nguồn", icon: Code2 },
} as const;

export function CollectionsView() {
  const {
    data: items,
    error,
    reload,
  } = useResource<Collection[]>("/collections");
  const [creating, setCreating] = useState(false);

  return (
    <div className="flex h-full flex-col overflow-auto">
      <PageHeader
        title="Tài liệu"
        actions={
          <Button variant="primary" onClick={() => setCreating(true)}>
            <Plus className="h-4 w-4" /> Thêm bộ tài liệu
          </Button>
        }
      />
      <div className="space-y-4 p-6">
        <ErrorNote error={error} />
        {creating && (
          <CreateForm
            onDone={() => {
              setCreating(false);
              reload();
            }}
          />
        )}
        {items && items.length === 0 && !creating && (
          <div className="rounded-lg border border-dashed border-line-strong bg-surface p-10 text-center text-sm text-ink-3">
            Chưa có bộ tài liệu nào.
          </div>
        )}
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
          {items?.map((c) => {
            const Icon = KINDS[c.kind]?.icon ?? FileText;
            return (
              <Link
                key={c.id}
                href={`/collection/?id=${c.id}`}
                className="rounded-lg border border-line bg-surface p-4 transition hover:border-brand-500 hover:shadow-sm"
              >
                <div className="flex items-center gap-2">
                  <Icon className="h-4 w-4 text-brand-600" />
                  <span className="font-medium">{c.name}</span>
                </div>
                {c.description && (
                  <p className="mt-1 line-clamp-2 text-sm text-ink-3">
                    {c.description}
                  </p>
                )}
                <div className="mt-3 flex flex-wrap gap-2 text-xs text-ink-3">
                  <span>{KINDS[c.kind]?.label}</span>
                  <span>·</span>
                  <span>{c.document_count} tài liệu</span>
                  {c.require_review && (
                    <>
                      <span>·</span>
                      <span>cần rà soát</span>
                    </>
                  )}
                  {c.allowed_groups.length > 0 && (
                    <>
                      <span>·</span>
                      <span>nhóm: {c.allowed_groups.join(", ")}</span>
                    </>
                  )}
                </div>
              </Link>
            );
          })}
        </div>
      </div>
    </div>
  );
}

function CreateForm({ onDone }: { onDone: () => void }) {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [kind, setKind] = useState<keyof typeof KINDS>("manuals");
  const [groups, setGroups] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api(
        "/collections",
        json("POST", {
          name,
          description,
          kind,
          allowed_groups: groups
            .split(",")
            .map((g) => g.trim())
            .filter(Boolean),
        }),
      );
      onDone();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form
      onSubmit={submit}
      className="space-y-3 rounded-lg border border-line bg-surface p-4"
    >
      <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
        <label className="block text-sm">
          <span className="font-medium">Tên</span>
          <input
            required
            value={name}
            onChange={(e) => setName(e.target.value)}
            className="mt-1 w-full rounded-md border border-line-strong px-3 py-1.5"
            placeholder="VD: Hướng dẫn vận hành IPCAS"
          />
        </label>
        <label className="block text-sm">
          <span className="font-medium">Nhóm được xem</span>
          <input
            value={groups}
            onChange={(e) => setGroups(e.target.value)}
            className="mt-1 w-full rounded-md border border-line-strong px-3 py-1.5"
            placeholder="Để trống: mọi người. Phân cách bằng dấu phẩy"
          />
        </label>
      </div>
      <label className="block text-sm">
        <span className="font-medium">Mô tả</span>
        <input
          value={description}
          onChange={(e) => setDescription(e.target.value)}
          className="mt-1 w-full rounded-md border border-line-strong px-3 py-1.5"
        />
      </label>
      <div className="flex gap-2">
        {(Object.keys(KINDS) as (keyof typeof KINDS)[]).map((k) => (
          <button
            type="button"
            key={k}
            onClick={() => setKind(k)}
            className={`flex-1 rounded-md border px-3 py-2 text-left text-sm ${kind === k ? "border-brand-500 bg-brand-50" : "border-line-strong"}`}
          >
            <div className="font-medium">{KINDS[k].label}</div>
            <div className="text-xs text-ink-3">{KINDS[k].hint}</div>
          </button>
        ))}
      </div>
      <ErrorNote error={error} />
      <div className="flex justify-end gap-2">
        <Button type="button" variant="ghost" onClick={onDone}>
          Hủy
        </Button>
        <Button type="submit" variant="primary" busy={busy}>
          Tạo
        </Button>
      </div>
    </form>
  );
}
