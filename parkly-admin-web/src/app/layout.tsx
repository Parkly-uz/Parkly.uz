import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Parkly.uz — Smart Parking Admin",
  description: "Offline-ready Smart Parking Management System",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className="h-full antialiased">
      <body className="min-h-full flex flex-col font-sans bg-slate-950 text-slate-100">{children}</body>
    </html>
  );
}
