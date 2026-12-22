import type { Metadata } from "next";
import { Suspense } from "react";
import { Sidebar } from "@/components/sidebar";
import "./globals.css";

export const metadata: Metadata = {
  title: "Agribank Assistant",
  description: "Trợ lý AI chạy trên máy tại chi nhánh",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="vi" className="h-full">
      <body className="flex h-full">
        <Suspense fallback={<nav className="w-64 shrink-0 bg-brand-950" />}>
          <Sidebar />
        </Suspense>
        <main className="flex min-w-0 flex-1 flex-col overflow-hidden">
          {children}
        </main>
      </body>
    </html>
  );
}
