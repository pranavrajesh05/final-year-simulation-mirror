import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Grid Restoration — Decision Support",
  description: "AI-guided post-disaster power grid restoration prototype",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" style={{ colorScheme: "light" }}>
      <body className="min-h-screen" style={{ background: "var(--bg)", color: "var(--text)" }}>
        {children}
      </body>
    </html>
  );
}
