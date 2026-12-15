import type { Metadata } from "next";
import { TooltipProvider } from "@/components/ui/tooltip";
import { absoluteUrl, siteConfig } from "@/lib/site";
import "./globals.css";

// A new name for a new picture: the platforms that unfurl links cache a preview by its URL.
const socialPreview = {
  url: "/social-preview-products.png",
  width: 1200,
  height: 630,
  alt: "text-to-cad: Design physical products with AI. Colorful planetary gears rendered from editable CAD geometry.",
};

// The site follows the system's light or dark theme, on load and whenever it changes; it has no
// toggle. The choice an earlier toggle stored is removed once. It is a script of the page's own HTML, in its head,
// so it runs before the page is painted and the page's content security policy allows it by its hash (the hosted
// service's site build writes that policy from the scripts each page carries, apps/hosted/site.mjs): one added
// through next/script is put in the page by a chunk after it loads, which no hash of the page covers.
const themeScript = `
(() => {
  const media = window.matchMedia("(prefers-color-scheme: dark)");
  const storageKey = "cad-skills-theme-v2";
  const applyTheme = () => {
    const theme = media.matches ? "dark" : "light";
    document.documentElement.classList.toggle("dark", theme === "dark");
    document.documentElement.style.colorScheme = theme;
  };

  try {
    window.localStorage.removeItem(storageKey);
  } catch {}

  applyTheme();

  try {
    media.addEventListener("change", applyTheme);
  } catch {
    media.addListener(applyTheme);
  }
})();
`;

const IMPACT_SITE_VERIFICATION = "cfb312e3-de63-4bbf-ae4a-5e5b3ed5db85";

export const metadata: Metadata = {
  metadataBase: new URL(siteConfig.origin),
  applicationName: siteConfig.name,
  title: {
    default: siteConfig.title,
    template: `%s | ${siteConfig.name}`,
  },
  description: siteConfig.description,
  keywords: siteConfig.keywords,
  authors: [{ name: siteConfig.author.name, url: siteConfig.author.url }],
  creator: siteConfig.author.name,
  alternates: {
    canonical: "/",
  },
  openGraph: {
    title: siteConfig.title,
    description: siteConfig.description,
    url: "/",
    siteName: siteConfig.name,
    images: [socialPreview],
    videos: [{
      url: absoluteUrl("/social-preview-products.mp4"),
      type: "video/mp4",
      width: 1200,
      height: 630,
    }],
    type: "website",
    locale: "en_US",
  },
  twitter: {
    card: "summary_large_image",
    title: siteConfig.title,
    description: siteConfig.description,
    creator: siteConfig.author.handle,
    images: [socialPreview],
  },
  icons: {
    icon: [
      { url: "/favicon.ico?v=soft-relief-c", type: "image/x-icon" },
    ],
    shortcut: [
      { url: "/favicon.ico?v=soft-relief-c", type: "image/x-icon" },
    ],
    apple: [
      { url: "/favicon.png?v=soft-relief-c", type: "image/png" },
    ],
  },
  robots: {
    index: true,
    follow: true,
    googleBot: {
      index: true,
      follow: true,
      "max-image-preview": "large",
      "max-snippet": -1,
      "max-video-preview": -1,
    },
  },
  category: "engineering",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" suppressHydrationWarning>
      <head>
        {/* Site verification for impact.com, in the form it asks for (`value`), with `content` as well. */}
        <meta name="impact-site-verification" content={IMPACT_SITE_VERIFICATION} {...{ value: IMPACT_SITE_VERIFICATION }} />
        <script id="theme-script" dangerouslySetInnerHTML={{ __html: themeScript }} />
      </head>
      <body>
        <TooltipProvider>{children}</TooltipProvider>
      </body>
    </html>
  );
}
