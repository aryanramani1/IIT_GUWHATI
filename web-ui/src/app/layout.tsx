import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Spend It Right — Quant Influencer Decision Engine",
  description:
    "Executive quant portfolio optimizer featuring LightGBM + CQR forecasting, exact MILP optimization, 7-point Pareto frontier, 2,000-run Monte Carlo risk testing, CFO counterfactual negotiation, and unseen holdout verification.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className="dark">
      <body className="antialiased selection:bg-cyan-400/25 selection:text-cyan-100">
        <div
          aria-hidden="true"
          className="quant-grid-backdrop pointer-events-none fixed inset-0 z-0"
        />
        <div className="relative z-10">{children}</div>
      </body>
    </html>
  );
}
