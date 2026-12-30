import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Spend It Right v4 — Quant Influencer Decision Engine",
  description:
    "Privacy-first creator campaign planner with causal LightGBM + CQR quantile forecasts, zero-title Trend Scout & Campaign Auditor agents, exact MILP optimization, and verified English/Hinglish pushback.",
};

const THEME_INIT_SCRIPT = `(function(){try{var t=localStorage.getItem('sir-theme');if(t==='dark'){document.documentElement.classList.add('dark');}else{document.documentElement.classList.remove('dark');}}catch(e){}})();`;

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: THEME_INIT_SCRIPT }} />
      </head>
      <body className="min-h-screen bg-[#f1f1f1] text-[#1a1a1a] antialiased selection:bg-[#1f1f1f]/15 dark:bg-[#141417] dark:text-[#f4f4f5] dark:selection:bg-[#f4f4f5]/20">
        {children}
      </body>
    </html>
  );
}
