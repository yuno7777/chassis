import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Chassis | Multi-Tenant FDE Operations & Sign-Off",
  description: "Enterprise multi-tenant AI workflow operations, human-in-the-loop sign-off, and immutable audit console.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className="dark">
      <body className="min-h-screen bg-[#0b0f17] text-slate-200 antialiased">
        {children}
      </body>
    </html>
  );
}
