import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Andaaz Se — Vernacular Kitchen Intelligence",
  description:
    "Turns 'thoda sa' and 'konchem' cooking intuition into grounded measurements, audio-synced clips, and visual color checkpoints.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body className="min-h-screen antialiased">{children}</body>
    </html>
  );
}
