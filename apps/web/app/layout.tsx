import type { ReactNode } from "react";
import type { Metadata } from "next";
import { Providers } from "@/components/Providers";
import "./globals.css";

export const metadata: Metadata = {
  title: "ACO — Adaptive Cognitive Orchestration",
  description:
    "One Intelligence. Multiple Orchestrators. Adaptive Execution. An independent AI orchestration framework and developer control plane.",
};

export default function RootLayout({ children }: Readonly<{ children: ReactNode }>) {
  return (
    <html lang="en">
      <body>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
