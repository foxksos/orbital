import "@fontsource/ibm-plex-sans/400.css";
import "@fontsource/ibm-plex-sans/500.css";
import "@fontsource/ibm-plex-sans/600.css";
import "@fontsource/ibm-plex-mono/400.css";
import "@fontsource/ibm-plex-mono/500.css";
import "./globals.css";

import type { Metadata, Viewport } from "next";
import type { ReactNode } from "react";
import { tokenStylesheet } from "@/styles/tokens";
import { Providers } from "./providers";

export const metadata: Metadata = {
  title: "ORBITAL · Mission design environment",
  description:
    "An educational space-mission design environment: orbital mechanics, 3D visualization and an AI assistant.",
  icons: { icon: "/favicon.svg" },
};

export const viewport: Viewport = {
  themeColor: "#0b0f14",
  colorScheme: "dark",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <head>
        {/* Design tokens as CSS custom properties; source: src/styles/tokens.ts */}
        <style id="orbital-tokens">{tokenStylesheet()}</style>
      </head>
      <body>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
